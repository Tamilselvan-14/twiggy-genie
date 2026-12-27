from datetime import datetime, timedelta, timezone
import secrets
from typing import List, Optional
import uuid

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user
from backend.app.config import get_settings
from backend.app.database.session import get_db
from backend.app.guardrails.normalizers import CITY_FALLBACK_COORDS, normalize_city
from backend.app.models.models import (
    Dish,
    EvaluationRun,
    GroupCartItem,
    GroupMember,
    GroupOrder,
    Order,
    OrderItem,
    Restaurant,
    User,
    UserProfile,
)
from backend.app.services import commerce

router = APIRouter(tags=["features"])


def _ist_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def _time_slot_label(hour: int) -> str:
    if 6 <= hour < 11:
        return "Breakfast"
    if 11 <= hour < 16:
        return "Lunch"
    if 16 <= hour < 19:
        return "Evening Snacks"
    if 19 <= hour < 23:
        return "Dinner"
    return "Late Night"


_WEATHER_CACHE: dict[str, dict] = {}
_WEATHER_TTL_SECONDS = 600.0
_WEATHER_STALE_SECONDS = 3600.0
_WEATHER_LOCKS: dict[int, dict[str, "asyncio.Lock"]] = {}


def reset_weather_cache() -> None:
    _WEATHER_CACHE.clear()
    _WEATHER_LOCKS.clear()


@router.get("/api/weather")
async def get_city_weather(city: str = Query(default="Bengaluru")):
    import asyncio
    import logging
    import time

    norm_city = normalize_city(city)
    now = time.monotonic()
    cached = _WEATHER_CACHE.get(norm_city)
    if cached and (now - cached["fetched_at"]) < _WEATHER_TTL_SECONDS:
        return dict(cached["data"])

    loop = asyncio.get_running_loop()
    lock_map = _WEATHER_LOCKS.setdefault(id(loop), {})
    city_lock = lock_map.setdefault(norm_city, asyncio.Lock())

    async with city_lock:
        now = time.monotonic()
        cached = _WEATHER_CACHE.get(norm_city)
        if cached and (now - cached["fetched_at"]) < _WEATHER_TTL_SECONDS:
            return dict(cached["data"])

        lat, lng = CITY_FALLBACK_COORDS.get(norm_city, (12.9716, 77.5946))
        settings = get_settings()
        url = f"{settings.WEATHER_API_BASE_URL}/v1/forecast"
        logger = logging.getLogger(__name__)
        last_exc: Optional[Exception] = None
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                for attempt in range(2):
                    try:
                        r = await client.get(
                            url,
                            params={"latitude": lat, "longitude": lng, "current_weather": "true"},
                        )
                        if r.status_code >= 500 and attempt == 0:
                            await asyncio.sleep(0.25)
                            continue
                        r.raise_for_status()
                        payload = r.json()
                        cw = payload.get("current_weather")
                        if not isinstance(cw, dict) or cw.get("temperature") is None:
                            raise ValueError("Malformed weather payload")
                        temp = float(cw["temperature"])
                        code = int(cw.get("weathercode") or 0)
                        condition = "Rainy" if code in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95) else (
                            "Hot" if temp >= 31 else ("Cool" if temp <= 20 else "Pleasant")
                        )
                        data = {
                            "city": norm_city,
                            "temperature_c": temp,
                            "weather_code": code,
                            "condition": condition,
                            "source": "open-meteo",
                            "stale": False,
                        }
                        _WEATHER_CACHE[norm_city] = {"fetched_at": time.monotonic(), "data": data}
                        return dict(data)
                    except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
                        last_exc = exc
                        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                            raise
                        if attempt == 0:
                            await asyncio.sleep(0.25)
                            continue
                        raise
        except Exception as exc:
            err = last_exc or exc
            status = getattr(getattr(err, "response", None), "status_code", None)
            logger.warning("Weather fetch failed city=%s error=%s status=%s", norm_city, type(err).__name__, status)
            if settings.APP_ENV.lower() != "test" and "open-meteo.com" in settings.WEATHER_API_BASE_URL:
                try:
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        wr = await client.get(
                            f"https://wttr.in/{lat},{lng}",
                            params={"format": "j1"},
                            headers={"User-Agent": "TwiggyGenie/1.0"},
                        )
                        wr.raise_for_status()
                        cur = (wr.json().get("current_condition") or [{}])[0]
                        temp_raw = cur.get("temp_C")
                        if temp_raw is not None:
                            temp = float(temp_raw)
                            wcode = int(cur.get("weatherCode") or 0)
                            desc = ((cur.get("weatherDesc") or [{}])[0].get("value") or "").lower()
                            is_rain = wcode in (176, 263, 266, 293, 296, 299, 302, 305, 308, 353, 356, 359, 386, 389) or "rain" in desc or "drizzle" in desc or "thunder" in desc
                            condition = "Rainy" if is_rain else ("Hot" if temp >= 31 else ("Cool" if temp <= 20 else "Pleasant"))
                            data = {
                                "city": norm_city,
                                "temperature_c": temp,
                                "weather_code": wcode,
                                "condition": condition,
                                "source": "wttr.in",
                                "stale": False,
                            }
                            _WEATHER_CACHE[norm_city] = {"fetched_at": time.monotonic(), "data": data}
                            return dict(data)
                except Exception as wexc:
                    logger.warning("Weather fallback failed city=%s error=%s", norm_city, type(wexc).__name__)
            if cached and (time.monotonic() - cached["fetched_at"]) < _WEATHER_STALE_SECONDS:
                stale_data = dict(cached["data"])
                stale_data["stale"] = True
                stale_data["source"] = "open-meteo-cache"
                return stale_data
            return {
                "city": norm_city,
                "temperature_c": None,
                "weather_code": None,
                "condition": "Unavailable",
                "source": "fallback",
                "stale": False,
            }


@router.get("/api/recommendations")
async def get_context_recommendations(
    city: Optional[str] = None,
    budget: Optional[int] = Query(default=None, ge=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    target_city = normalize_city(city) if city else profile.city
    target_budget = min(budget or profile.default_budget, profile.default_budget)
    ist_hour = _ist_now().hour
    slot = _time_slot_label(ist_hour)
    weather = await get_city_weather(target_city)

    # Fetch safe dishes within budget
    dishes = commerce.search_dishes(
        db=db,
        profile=profile,
        city=target_city,
        max_price=target_budget,
        limit=100,
    )
    preferences = {"Breakfast":"dosa idli poha paratha", "Lunch":"thali rice biryani",
                   "Dinner":"roti paneer curry", "Evening Snacks":"chaat roll fries",
                   "Late Night":"wrap sandwich noodles"}
    weather_terms = {"Rainy":"soup pakora chai", "Hot":"ice lassi juice", "Cool":"soup curry"}
    keywords = (preferences[slot]+" "+weather_terms.get(weather["condition"],"")).split()
    dishes.sort(key=lambda d: (-sum(k in d.name.lower() for k in keywords),-d.rating,d.price))
    dishes = dishes[:12]
    reason_prefix = f"{slot} pick in {target_city} ({weather['condition']} weather)"
    recs = []
    for d in dishes:
        reasons = [
            reason_prefix,
            f"Within ₹{target_budget} budget (₹{d.price})",
            f"Matches {profile.diet} diet",
            f"ETA ~{d.eta_minutes} mins",
        ]
        recs.append({**d.model_dump(mode="json"), "reasons": reasons})

    return {
        "city": target_city,
        "time_slot": slot,
        "weather": weather,
        "recommendations": recs,
    }


@router.get("/api/meal-builder")
def build_smart_meal(
    people: int = Query(default=1, ge=1, le=10),
    budget: Optional[int] = Query(default=None, ge=50, le=20000),
    city: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deterministic budget-aware meal builder from a single open restaurant."""
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    target_budget = min(budget or profile.default_budget, profile.default_budget)
    target_city = normalize_city(city) if city else profile.city

    restaurants = commerce.search_restaurants(
        db=db, profile=profile, city=target_city, max_price=target_budget, limit=15
    )
    best_plan = None
    for rest in restaurants:
        _, dishes = commerce.get_menu(db, profile, rest.id, max_price=target_budget)
        if not dishes:
            continue
        choices = sorted(dishes, key=lambda d: (-d.rating,d.price))
        chosen, spent = [], 0
        while choices and len(chosen)<people:
            need = people - len(chosen) - 1
            feasible = [d for d in choices if spent+d.price+
                sum(sorted(x.price for x in choices if x.id!=d.id)[:need])<=target_budget]
            if not feasible:
                break
            pick = feasible[0]
            chosen.append(pick)
            choices.remove(pick)
            spent += pick.price
        score = (sum(x.rating for x in chosen), -spent, rest.rating)
        if len(chosen)==people and (not best_plan or score>best_score):
            best_score = score
            best_plan = {
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "restaurant_rating": rest.rating,
                "items": [c.model_dump(mode="json") for c in chosen],
                "total_price": spent,
                "remaining_budget": target_budget - spent,
                "budget": target_budget,
                "people": people,
            }
    return best_plan or {"items": [], "total_price": 0, "remaining_budget": target_budget, "budget": target_budget, "people": people}


class GroupCreateRequest(BaseModel):
    city: Optional[str] = None
    budget: int = Field(default=1000, ge=100, le=50000)


class GroupJoinRequest(BaseModel):
    invite_token: str


class GroupAddItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


@router.post("/api/groups")
def create_group_order(
    req: GroupCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    city = normalize_city(req.city) if req.city else (profile.city if profile else "Bengaluru")
    group_id = f"GRP-{secrets.token_hex(4).upper()}"
    invite_token = secrets.token_urlsafe(12)
    grp = GroupOrder(
        id=group_id,
        owner_id=current_user.id,
        invite_token=invite_token,
        city=city,
        budget=req.budget,
        status="OPEN",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=4),
    )
    db.add(grp)
    db.add(GroupMember(group_id=group_id, user_id=current_user.id))
    db.commit()
    return {"id": grp.id, "invite_token": grp.invite_token, "city": grp.city, "budget": grp.budget, "status": grp.status}


@router.post("/api/groups/join")
def join_group_order(
    req: GroupJoinRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grp = db.query(GroupOrder).filter(GroupOrder.invite_token == req.invite_token).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Invalid group invite token.")
    exp = grp.expires_at.replace(tzinfo=timezone.utc) if grp.expires_at.tzinfo is None else grp.expires_at
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Group invite token has expired.")
    existing = db.query(GroupMember).filter(GroupMember.group_id == grp.id, GroupMember.user_id == current_user.id).first()
    if grp.status != "OPEN":
        raise HTTPException(409,"Group is closed")
    if not existing:
        db.add(GroupMember(group_id=grp.id, user_id=current_user.id))
        db.commit()
    return {"id": grp.id, "city": grp.city, "budget": grp.budget, "status": grp.status}


@router.get("/api/groups/{group_id}")
def get_group_order(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grp = db.query(GroupOrder).filter(GroupOrder.id == group_id).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found.")
    member = db.query(GroupMember).filter(GroupMember.group_id == grp.id, GroupMember.user_id == current_user.id).first()
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this group order.")

    members = db.query(GroupMember).filter(GroupMember.group_id == grp.id).all()
    items = db.query(GroupCartItem).filter(GroupCartItem.group_id == grp.id).all()
    total = 0
    per_user = {}
    items_out = []
    for it in items:
        d = db.query(Dish).filter(Dish.id == it.dish_id).first()
        p = db.query(UserProfile).filter(UserProfile.user_id == it.user_id).first()
        if not d:
            continue
        line = d.price * it.quantity
        total += line
        uname = f"{p.name} · {it.user_id[:6]}" if p else it.user_id[:8]
        per_user[uname] = per_user.get(uname, 0) + line
        items_out.append({"dish_id": d.id, "dish_name": d.name, "unit_price": d.price, "quantity": it.quantity, "line_total": line, "added_by": uname})

    member_count = max(1, len(members))
    return {
        "id": grp.id,
        "invite_token": grp.invite_token,
        "city": grp.city,
        "budget": grp.budget,
        "status": grp.status,
        "is_owner": grp.owner_id == current_user.id,
        "member_count": member_count,
        "total_amount": total,
        "equal_split_per_person": round(total / member_count, 2),
        "item_based_split": per_user,
        "items": items_out,
    }


@router.post("/api/groups/{group_id}/items")
def add_group_item(
    group_id: str,
    req: GroupAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grp = db.query(GroupOrder).filter(GroupOrder.id == group_id).first()
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found.")
    member = db.query(GroupMember).filter(GroupMember.group_id == grp.id, GroupMember.user_id == current_user.id).first()
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this group order.")

    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    dish = db.query(Dish).filter(Dish.id == req.dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found.")
    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    from backend.app.guardrails.service import validate_dish_for_profile

    ok, reason = validate_dish_for_profile(db, profile, dish, rest, log_failures=True)
    if not ok:
        db.commit()
        raise HTTPException(status_code=400, detail=reason)

    # Serialize group writes before calculating the shared total.
    db.query(GroupOrder).filter_by(id=group_id).update({GroupOrder.status: GroupOrder.status})
    db.refresh(grp)
    if grp.status != "OPEN" or grp.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
        raise HTTPException(409, "Group closed or expired.")
    rows = db.query(GroupCartItem, Dish).join(Dish, Dish.id == GroupCartItem.dish_id).filter(GroupCartItem.group_id == group_id).all()
    if rest.city != grp.city or any(d.restaurant_id!=dish.restaurant_id for i,d in rows):
        raise HTTPException(400, "Use one restaurant in the group city.")
    if sum(i.quantity for i,d in rows if d.id==dish.id)+req.quantity>50:
        raise HTTPException(400,"Maximum 50 per item")
    total = sum(i.quantity*d.price for i,d in rows)
    own = sum(i.quantity*d.price for i,d in rows if i.user_id == current_user.id)
    if total + dish.price*req.quantity > (grp.budget or 1000) or own + dish.price*req.quantity > profile.default_budget:
        raise HTTPException(400, "Group or personal budget exceeded")
    db.add(GroupCartItem(group_id=grp.id, user_id=current_user.id, dish_id=dish.id, quantity=req.quantity))
    db.commit()
    return get_group_order(group_id, current_user, db)


@router.get("/api/evaluations/results")
def get_evaluation_results(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    runs = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(10).all()
    return [
        {
            "id": r.id,
            "model_name": r.model_name,
            "total_intents": r.total_intents,
            "passed": r.passed,
            "failed": r.failed,
            "constraint_violations": r.constraint_violations,
            "avg_tool_calls": r.avg_tool_calls,
            "avg_latency_ms": r.avg_latency_ms,
            "total_tokens": r.total_tokens,
            "estimated_cost_usd": r.estimated_cost_usd,
            "results": r.results_json,
            "created_at": r.created_at,
        }
        for r in runs
    ]


class PreferencesUpdateRequest(BaseModel):
    favorite_cuisines: Optional[List[str]] = None
    preferred_spice: Optional[int] = Field(default=None, ge=0, le=5)
    default_budget: Optional[int] = Field(default=None, ge=50, le=50000)


def compute_learned_preferences(db: Session, user_id: str) -> dict:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user_id, Order.status != "CANCELLED")
        .order_by(Order.created_at.desc())
        .limit(20)
        .all()
    )
    rest_counts: dict[str, int] = {}
    dish_counts: dict[str, int] = {}
    total_spent = 0
    for o in orders:
        rest_counts[o.restaurant_id] = rest_counts.get(o.restaurant_id, 0) + 1
        total_spent += o.total_amount
        for item in db.query(OrderItem).filter(OrderItem.order_id == o.id).all():
            dish_counts[item.dish_name] = dish_counts.get(item.dish_name, 0) + item.quantity

    fav_rest_name = None
    if rest_counts:
        top_rest_id = max(rest_counts, key=lambda k: rest_counts[k])
        r = db.query(Restaurant).filter(Restaurant.id == top_rest_id).first()
        if r:
            fav_rest_name = r.name

    top_dishes = [k for k, _ in sorted(dish_counts.items(), key=lambda kv: -kv[1])[:3]]
    avg_order = round(total_spent / len(orders)) if orders else None
    return {
        "order_count": len(orders),
        "favorite_restaurant": fav_rest_name,
        "favorite_dishes": top_dishes,
        "average_order_value": avg_order,
    }


@router.get("/api/preferences")
def get_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    return {
        "diet": profile.diet,
        "allergens": list(profile.allergens or []),
        "city": profile.city,
        "default_budget": profile.default_budget,
        "favorite_cuisines": list(profile.favorite_cuisines or []),
        "preferred_spice": profile.preferred_spice,
        "learned_from_orders": compute_learned_preferences(db, current_user.id),
    }


@router.patch("/api/preferences")
def update_preferences(
    req: PreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(profile, k, v)
    db.commit()
    return get_preferences(current_user, db)


async def _transcribe_with_gemini(api_key: str, model_name: str, audio_bytes: bytes, mime_type: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    response = await client.aio.models.generate_content(
        model=model_name,
        contents=[
            (
                "Transcribe the exact words spoken in this audio verbatim. "
                "Do NOT invent, guess, or add any words. "
                "If there is no clear speech or only silence/noise, respond with exactly: [NO_SPEECH]"
            ),
            types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
        ],
        config=types.GenerateContentConfig(temperature=0.0),
    )
    transcript = (response.text or "").strip()
    if not transcript or "[NO_SPEECH]" in transcript:
        raise HTTPException(status_code=422, detail="No clear speech detected. Please speak closer to the mic and try again.")
    return transcript


async def _transcribe_with_groq(groq_key: str, audio_bytes: bytes, mime_type: str, filename: str) -> str:
    import asyncio
    import httpx
    from genie_agent.provider_manager import parse_retry_after

    ext = "wav" if "wav" in mime_type else ("mp4" if "mp4" in mime_type else ("ogg" if "ogg" in mime_type else "webm"))
    upload_name = filename or f"voice.{ext}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        for attempt in range(2):
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {groq_key}"},
                data={"model": "whisper-large-v3-turbo", "response_format": "verbose_json"},
                files={"file": (upload_name, audio_bytes, mime_type)},
            )
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                wait_s = parse_retry_after(resp.headers.get("retry-after")) or 1.5
                await asyncio.sleep(min(wait_s, 5.0))
                continue
            resp.raise_for_status()
            data = resp.json()
            break
    transcript = (data.get("text") or "").strip()
    if not transcript:
        raise HTTPException(status_code=422, detail="No clear speech detected. Please speak closer to the mic and try again.")
    return transcript


@router.post("/api/voice/transcribe")
async def transcribe_voice_audio(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """Transcribe a short voice clip using Gemini with Groq Whisper fallback."""
    import logging
    from genie_agent.provider_manager import classify_provider_error, is_in_cooldown, record_failure, record_success

    settings = get_settings()
    api_key = settings.effective_gemini_api_key
    groq_key = getattr(settings, "GROQ_API_KEY", "").strip()
    provider = (getattr(settings, "LLM_PROVIDER", "gemini") or "gemini").strip().lower()
    groq_enabled = bool(groq_key and (provider == "groq" or getattr(settings, "GROQ_FALLBACK", False)))
    if not api_key and not groq_enabled:
        raise HTTPException(status_code=503, detail="No AI provider API key is configured for voice transcription.")

    audio_bytes = await file.read(5 * 1024 * 1024 + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording.")
    if len(audio_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Audio clip too large (max 5 MB).")

    raw_mime = (file.content_type or "audio/wav").split(";")[0].strip().lower()
    if raw_mime and not raw_mime.startswith("audio/") and raw_mime != "application/octet-stream":
        raise HTTPException(status_code=415, detail="Unsupported audio format.")
    mime_type = raw_mime if raw_mime.startswith("audio/") else "audio/wav"

    logger = logging.getLogger(__name__)
    prefer_groq = groq_enabled and (
        provider == "groq" or not api_key or is_in_cooldown("gemini")[0]
    )
    order = ["groq", "gemini"] if prefer_groq else ["gemini", "groq"]

    for target in order:
        if target == "gemini" and not api_key:
            continue
        if target == "groq" and not groq_enabled:
            continue
        try:
            if target == "groq":
                text = await _transcribe_with_groq(groq_key, audio_bytes, mime_type, file.filename or "voice.wav")
                record_success("groq")
                logger.info("Voice transcribed provider=groq model=whisper-large-v3-turbo")
                return {"text": text, "provider": "groq"}
            text = await _transcribe_with_gemini(api_key, settings.GEMINI_MODEL, audio_bytes, mime_type)
            record_success("gemini")
            logger.info("Voice transcribed provider=gemini model=%s", settings.GEMINI_MODEL)
            return {"text": text, "provider": "gemini"}
        except HTTPException:
            raise
        except Exception as exc:
            cat, status, _, retry_after = classify_provider_error(exc)
            logger.warning("Voice transcription failed provider=%s category=%s status=%s", target, cat, status)
            record_failure(target, cat, status=status, retry_after_seconds=retry_after)
            continue

    raise HTTPException(status_code=502, detail="Voice transcription unavailable. Please type your order.")

@router.post("/api/groups/{group_id}/transfer")
def transfer_group(group_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Freeze group choices and copy to an empty owner cart for normal checkout."""
    from backend.app.models.models import CartItem
    from backend.app.guardrails.service import validate_dish_for_profile
    profile = db.query(UserProfile).filter_by(user_id=current_user.id).one()
    cart = commerce.get_or_create_cart(db,current_user.id)
    locked = db.query(GroupOrder).filter_by(id=group_id,owner_id=current_user.id,status="OPEN").filter(
        GroupOrder.expires_at > datetime.now(timezone.utc)).update({GroupOrder.status:"TRANSFERRED"},synchronize_session=False)
    if not locked:
        raise HTTPException(409,"Only the owner of an active group can transfer it.")
    grp = db.get(GroupOrder,group_id)
    if cart.items or cart.restrictions:
        raise HTTPException(409,"Clear the personal cart and temporary limits before transferring.")
    rows = db.query(GroupCartItem).filter_by(group_id=group_id).all()
    counts, totals, restaurants = {}, {}, set()
    limit = min(grp.budget,commerce.effective_limit(profile,cart))
    for row in rows:
        person = db.query(UserProfile).filter_by(user_id=row.user_id).one()
        dish = db.get(Dish,row.dish_id)
        rest = db.get(Restaurant,dish.restaurant_id)
        restaurants.add(rest.id)
        for owner in (person,profile):
            if not validate_dish_for_profile(db,owner,dish,rest,False)[0]:
                raise HTTPException(400,"A group item conflicts with the participant or owner profile.")
        counts[dish.id] = counts.get(dish.id,0)+row.quantity
        totals[row.user_id] = totals.get(row.user_id,0)+row.quantity*dish.price
        if totals[row.user_id]>person.default_budget or counts[dish.id]>50:
            raise HTTPException(400,"Participant or quantity limit exceeded.")
    if not rows or sum(totals.values())>limit or len(restaurants)!=1:
        raise HTTPException(400,"Select items from one restaurant within the group and owner budgets.")
    for key,qty in counts.items():
        db.add(CartItem(cart_id=cart.id,dish_id=key,quantity=qty))
    cart.version+=1
    cart.spending_limit=limit
    db.commit()
    return commerce.view_cart(db,current_user,profile)
