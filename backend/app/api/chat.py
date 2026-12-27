import re
import asyncio
import json
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user
from backend.app.database.session import get_db
from backend.app.models.models import Conversation, Message, User, UserProfile
from backend.app.api.features import compute_learned_preferences
from backend.app.services import commerce
from genie_agent.graph import GenieAgentError, run_genie_turn

router = APIRouter(tags=["chat"])
bearer_scheme = HTTPBearer(auto_error=False)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = None
    budget_override: Optional[int] = Field(default=None, ge=50, le=100000)
    stream: bool = True


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Genie Chat", max_length=200)
    active_budget: Optional[int] = None


def _get_or_create_conversation(
    db: Session, user_id: str, conv_id: Optional[str], default_budget: int, budget_override: Optional[int]
) -> Conversation:
    if conv_id:
        conv = db.query(Conversation).filter(Conversation.id == conv_id, Conversation.user_id == user_id).first()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        if budget_override is not None:
            conv.active_budget = budget_override
            db.commit()
        return conv

    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title="New Genie Chat",
        active_budget=budget_override if budget_override is not None else default_budget,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.get("/api/conversations")
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    return [
        {
            "id": c.id,
            "title": c.title,
            "active_budget": c.active_budget,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
        }
        for c in convs
    ]


@router.post("/api/conversations")
def create_conversation(
    req: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        title=req.title,
        active_budget=req.active_budget or (profile.default_budget if profile else 500),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {"id": conv.id, "title": conv.title, "active_budget": conv.active_budget}


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == current_user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(conv)
    db.commit()
    return {"ok": True}


@router.get("/api/chat/history")
def get_chat_history(
    conversation_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == current_user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    return {
        "conversation_id": conv.id,
        "title": conv.title,
        "active_budget": conv.active_budget,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_calls": m.tool_calls or [],
                "created_at": m.created_at,
            }
            for m in msgs
        ],
    }


@router.post("/api/chat")
async def chat_with_genie(
    req: ChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token = credentials.credentials
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")

    conv = _get_or_create_conversation(
        db, current_user.id, req.conversation_id, profile.default_budget, req.budget_override
    )
    # Only an explicit amount in this authenticated turn can change a cart cap.
    # Tool arguments are still constrained by effective_limit().
    amounts = re.finditer(
        r"\b(?:under|below|max(?:imum)?|budget(?:\s+(?:of|is|to))?|within|up to|less than)"
        r"\s*[:=]?\s*(?:rs\.?|₹|inr)?\s*(\d[\d,]*)(?![\d,]|\s*(?:min|hour|km|sec))"
        r"|₹\s*([\d,]+)\s*(?:kulla|ke andar)", req.message, re.I)
    limits = [req.budget_override] if req.budget_override is not None else []
    for match in amounts:
        digits = (match.group(1) or match.group(2)).replace(",", "")
        if len(digits) > 6 or not 1 <= int(digits) <= 100000:
            raise HTTPException(422, "Invalid budget")
        limits.append(int(digits))
    requested = min(limits) if limits else None
    conv.active_budget = min(profile.default_budget, requested or conv.active_budget or profile.default_budget)
    pending = conv.pending if requested is None else None
    if requested is not None:
        conv.pending = None
    from backend.app.guardrails.normalizers import mentioned_allergens
    text = req.message.casefold()
    avoid = mentioned_allergens(text)
    diet = "jain" if re.search(r"\bjain\b",text) else (
        "veg" if re.search(r"(?<!non )(?<!non-)\bveg(?:etarian)?\b",text) else None)
    minutes = re.search(r"\b(\d{1,3})\s*min(?:ute)?s?\b",text)
    if requested or req.budget_override or avoid or diet or minutes:
        cart = commerce.get_or_create_cart(db,current_user.id)
        if requested is not None:
            cart.spending_limit = conv.active_budget
        else:
            cart.spending_limit = commerce.effective_limit(profile, cart, conv.active_budget)
        rules = dict(cart.restrictions or {})
        rules["avoid"] = sorted(set(rules.get("avoid",[])) | avoid)
        if diet and rules.get("diet")!="jain":
            rules["diet"] = diet
        if minutes:
            rules["eta"] = int(minutes.group(1))
        cart.restrictions = rules
        cart.version += 1
    if conv.title == "New Genie Chat":
        conv.title = req.message[:60]

    history_rows = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in history_rows]

    user_msg_row = Message(conversation_id=conv.id, role="user", content=req.message)
    db.add(user_msg_row)
    db.commit()

    profile_dict = {
        "user_id": current_user.id,
        "name": profile.name,
        "city": profile.city,
        "diet": profile.diet,
        "allergens": list(profile.allergens or []),
        "default_budget": profile.default_budget,
        "learned_preferences": compute_learned_preferences(db, current_user.id),
    }
    current_cart = commerce.get_or_create_cart(db,current_user.id)
    rules = current_cart.restrictions or {}
    profile_dict["allergens"] = sorted(set(profile_dict["allergens"]) | set(rules.get("avoid",[])))
    profile_dict["extra_constraints"] = rules
    active_budget = commerce.effective_limit(profile,current_cart,conv.active_budget)

    if not req.stream:
        try:
            result = await run_genie_turn(
                user_token=token, pending=pending,
                user_profile=profile_dict,
                active_budget=active_budget,
                history_messages=history,
                user_message=req.message,
            )
            asst_row = Message(
                conversation_id=conv.id,
                role="assistant",
                content=result["reply"],
                tool_calls=result["tool_traces"],
            )
            conv.pending = result.get("pending")
            db.add(asst_row)
            db.commit()
            cart_state = commerce.view_cart(db, current_user, profile, budget_override=active_budget)
            return {
                "conversation_id": conv.id,
                "reply": result["reply"],
                "tool_traces": result["tool_traces"],
                "usage": result["usage"],
                "cart": cart_state.model_dump(mode="json"),
            }
        except GenieAgentError as exc:
            cart_state = commerce.view_cart(db, current_user, profile, budget_override=active_budget)
            return {
                "conversation_id": conv.id,
                "error": str(exc),
                "fallback_manual_ordering": True,
                "cart": cart_state.model_dump(mode="json"),
            }

    queue: asyncio.Queue = asyncio.Queue()

    async def on_event(evt_type: str, data: dict):
        await queue.put((evt_type, data))

    async def run_task():
        try:
            result = await run_genie_turn(
                user_token=token, pending=pending,
                user_profile=profile_dict,
                active_budget=active_budget,
                history_messages=history,
                user_message=req.message,
                event_callback=on_event,
            )
            await queue.put(("result", result))
        except GenieAgentError as exc:
            await queue.put(("agent_error", {"message": str(exc)}))
        except Exception:
            await queue.put(("agent_error", {"message":"Could not complete the request. Check cart and orders before retrying."}))
        finally:
            await queue.put(("eof", {}))

    async def sse_generator():
        yield f"event: session\ndata: {json.dumps({'conversation_id': conv.id})}\n\n"
        task = asyncio.create_task(run_task())
        try:
            while True:
                evt_type, data = await queue.get()
                if evt_type == "eof":
                    break
                if evt_type == "result":
                    asst_row = Message(
                        conversation_id=conv.id,
                        role="assistant",
                        content=data["reply"],
                        tool_calls=data["tool_traces"],
                    )
                    conv.pending = data.get("pending")
                    db.add(asst_row)
                    db.commit()
                    cart_state = commerce.view_cart(db, current_user, profile, budget_override=active_budget)
                    yield f"event: message\ndata: {json.dumps({'order': data.get('order'), 'reply': data['reply'], 'tool_traces': data['tool_traces'], 'usage': data['usage'], 'conversation_id': conv.id})}\n\n"
                    yield f"event: cart\ndata: {json.dumps(cart_state.model_dump(mode='json'))}\n\n"
                elif evt_type == "agent_error":
                    cart_state = commerce.view_cart(db, current_user, profile, budget_override=active_budget)
                    yield f"event: error\ndata: {json.dumps({'message': data['message'], 'fallback_manual_ordering': True, 'cart': cart_state.model_dump(mode='json')})}\n\n"
                else:
                    yield f"event: {evt_type}\ndata: {json.dumps(data)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(sse_generator(), media_type="text/event-stream")
