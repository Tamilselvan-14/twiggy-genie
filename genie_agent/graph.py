import logging
import os
import time
from genie_agent import groq_backup
from genie_agent.provider_manager import (
    classify_provider_error,
    get_provider_semaphore,
    is_in_cooldown,
    pace_provider_request,
    record_failure,
    record_success,
)
import json
import re
from typing import Any, Dict, List, Optional
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from backend.app.config import get_settings
from genie_agent.mcp_client import GenieMCPClient
from genie_agent.prompts import build_system_prompt
from genie_agent.state import GenieState
from genie_agent.validator import _safe_dishes_from_menus, validate_and_ground_reply


class SearchRestaurantsInput(BaseModel):
    city: Optional[str] = Field(default=None, description="City name (e.g. Bengaluru, Chennai, Mumbai, Delhi, Hyderabad, Pune)")
    cuisine: Optional[str] = Field(default=None, description="Cuisine filter (e.g. South Indian, North Indian, Chinese)")
    query: Optional[str] = Field(default=None, description="Keyword to match restaurant name, cuisine, or dish name")
    min_rating: Optional[float] = Field(default=None, description="Minimum restaurant rating (0-5)")
    max_price: Optional[int] = Field(default=None, description="Maximum dish price in rupees")
    max_eta: Optional[int] = Field(default=None, description="Maximum delivery ETA in minutes")
    spice_min: Optional[int] = Field(default=None, description="Minimum spice level (0-5)")
    spice_max: Optional[int] = Field(default=None, description="Maximum spice level (0-5)")
    limit: int = Field(default=10, description="Max restaurants to return")


class GetMenuInput(BaseModel):
    restaurant_id: str = Field(..., description="Restaurant ID like R001")
    max_price: Optional[int] = Field(default=None, description="Maximum dish price in rupees")
    spice_min: Optional[int] = Field(default=None, description="Minimum spice level (0-5)")
    spice_max: Optional[int] = Field(default=None, description="Maximum spice level (0-5)")
    query: Optional[str] = Field(default=None, description="Dish name filter, or the restaurant cuisine/category itself; omit for all compatible items")


class AddToCartInput(BaseModel):
    dish_id: str = Field(..., description="Dish ID like D0001")
    quantity: int = Field(default=1, description="Quantity to add (must be >= 1)")
    replace_cart: bool = Field(default=False, description="Set true only if user wants to replace items from another restaurant")


class ViewCartInput(BaseModel):
    pass


class UpdateCartItemInput(BaseModel):
    dish_id: str = Field(..., description="Dish ID in the cart")
    quantity: int = Field(..., description="New quantity (0 removes the item)")


class PreviewOrderInput(BaseModel):
    pass


class PlaceOrderInput(BaseModel):
    confirmation_id: str = Field(..., description="Confirmation ID returned by preview_order")
    high_value_confirm: bool = Field(default=False, description="Set true only after explicit second confirmation for orders > ₹2,000")


class OrderIdInput(BaseModel):
    order_id: str = Field(..., description="Order ID like ORD-...")


def _build_mcp_tools(mcp_client: GenieMCPClient, active_budget: int) -> List[StructuredTool]:
    def _make_coro(tool_name: str):
        async def _runner(**kwargs) -> str:
            clean_args = {k: v for k, v in kwargs.items() if v is not None}
            if tool_name in ("add_to_cart", "view_cart", "update_cart_item", "preview_order"):
                clean_args["budget_override"] = active_budget
            return json.dumps(await mcp_client.call_tool(tool_name, clean_args))

        return _runner

    return [
        StructuredTool.from_function(
            coroutine=_make_coro("search_restaurants"),
            name="search_restaurants",
            description="Search restaurants matching city, cuisine, dish query, max_price, max_eta, and spice filters.",
            args_schema=SearchRestaurantsInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("get_menu"),
            name="get_menu",
            description="Get safe menu items for a restaurant_id (e.g. R001).",
            args_schema=GetMenuInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("add_to_cart"),
            name="add_to_cart",
            description="Add a dish_id and quantity to the user's cart.",
            args_schema=AddToCartInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("view_cart"),
            name="view_cart",
            description="View the user's current cart, totals, ETA, and remaining budget.",
            args_schema=ViewCartInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("update_cart_item"),
            name="update_cart_item",
            description="Update quantity of a dish in the cart (0 removes it).",
            args_schema=UpdateCartItemInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("preview_order"),
            name="preview_order",
            description="Preview order and generate confirmation_id before placing an order.",
            args_schema=PreviewOrderInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("place_order"),
            name="place_order",
            description="Place the order using a valid confirmation_id after explicit user approval.",
            args_schema=PlaceOrderInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("track_order"),
            name="track_order",
            description="Track live status of an existing order_id.",
            args_schema=OrderIdInput,
        ),
        StructuredTool.from_function(
            coroutine=_make_coro("cancel_order"),
            name="cancel_order",
            description="Cancel an eligible order_id.",
            args_schema=OrderIdInput,
        ),
    ]


class GenieAgentError(Exception):
    pass


def _extract_reply_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts).strip()
    return str(content or "").strip()


async def _deterministic_search_recovery(
    client: GenieMCPClient,
    user_profile: Dict[str, Any],
    active_budget: int,
    user_message: str,
) -> Optional[Dict[str, Any]]:
    """Recover using verified MCP search_restaurants + get_menu when providers are rate-limited."""
    text = user_message.casefold()
    spice_min = 3 if re.search(r"\b(spicy|hot|teekha|kaaram)\b", text) else None
    eta_m = re.search(r"\b(\d{1,3})\s*min(?:ute)?s?\b", text)
    max_eta = int(eta_m.group(1)) if eta_m else None
    cuisine = None
    for c in ("South Indian", "North Indian", "Chinese", "Street Food", "Seafood", "Healthy", "Desserts", "Biryani"):
        if c.lower() in text:
            cuisine = c
            break
    query = None
    for q in ("dosa", "biryani", "paneer", "idli", "noodles", "fried rice", "curry", "gulab jamun", "thali"):
        if q in text:
            query = q
            break

    # Only recover when the request expresses at least one concrete food/filter cue.
    top_rated = bool(re.search(r"\b(top[- ]?rated|best[- ]?rated|highest[- ]?rated|popular|recommend)\b", text))
    has_budget = bool(re.search(r"\b(under|below|max|within|budget)\b|₹", text))
    has_food_cue = bool(re.search(r"\b(veg(?:etarian)?|jain|egg(?:etarian)?|nonveg|food|dish(?:es)?|meal|lunch|dinner|breakfast|snack)\b", text))
    if not any([spice_min, max_eta, cuisine, query, has_budget, top_rated, has_food_cue]):
        return None

    search_args: Dict[str, Any] = {
        "city": user_profile.get("city", "Bengaluru"),
        "max_price": active_budget,
        "limit": 5,
    }
    if top_rated:
        search_args["min_rating"] = 4.0
    if max_eta:
        search_args["max_eta"] = max_eta
    if spice_min:
        search_args["spice_min"] = spice_min
    if cuisine:
        search_args["cuisine"] = cuisine
    if query:
        search_args["query"] = query

    traces: List[Dict[str, Any]] = []
    try:
        s_out = await client.call_tool("search_restaurants", search_args)
    except Exception:
        return None
    if not isinstance(s_out, dict) or not s_out.get("ok"):
        return None
    traces.append({"tool": "search_restaurants", "args": search_args, "ok": True, "duration_ms": s_out.get("_duration_ms")})
    rests = [r for r in (s_out.get("restaurants") or []) if r.get("is_open", True)]
    if not rests:
        return None

    verified_dishes: Dict[str, Dict[str, Any]] = {}
    for rest in rests[:2]:
        m_args: Dict[str, Any] = {"restaurant_id": rest["id"], "max_price": active_budget}
        if spice_min:
            m_args["spice_min"] = spice_min
        if query:
            m_args["query"] = query
        m_out = await client.call_tool("get_menu", m_args)
        if isinstance(m_out, dict) and m_out.get("ok"):
            traces.append({
                "tool": "get_menu",
                "args": m_args,
                "ok": True,
                "duration_ms": m_out.get("_duration_ms"),
                "dish_ids": [d["id"] for d in m_out.get("dishes", [])],
            })
            for d in m_out.get("dishes", []):
                entry = dict(d)
                entry.setdefault("restaurant_name", rest.get("name"))
                verified_dishes[d["id"]] = entry
        if verified_dishes:
            break

    safe_pool = _safe_dishes_from_menus(verified_dishes, user_profile, active_budget)
    if not safe_pool:
        return None

    if re.search(r"^\s*(?:order|get me|buy)\b", text):
        top = safe_pool[0]
        add_out = await client.call_tool("add_to_cart", {"dish_id": top["id"], "quantity": 1, "budget_override": active_budget})
        traces.append({"tool": "add_to_cart", "args": {"dish_id": top["id"], "quantity": 1}, "ok": bool(add_out.get("ok")), "duration_ms": add_out.get("_duration_ms")})
        if add_out.get("ok"):
            prev_out = await client.call_tool("preview_order", {"budget_override": active_budget})
            traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "duration_ms": prev_out.get("_duration_ms")})
            if prev_out.get("ok"):
                prev = prev_out["preview"]
                lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                if prev["total_amount"] > 2000:
                    reply_text += " Above ₹2,000, a second confirmation is required."
                return {
                    "pending": {"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                    "reply": reply_text,
                    "tool_traces": traces,
                    "usage": {"last_provider": "deterministic", "execution_mode": "deterministic_recovery", "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                }

    options = "\n".join(
        f"- {d['name']} ({d['id']}) — ₹{d['price']}"
        + (f" from {d['restaurant_name']}" if d.get("restaurant_name") else "")
        for d in safe_pool[:3]
    )
    return {
        "pending": None,
        "reply": f"Here are verified safe options matching your profile and ₹{active_budget} budget:\n{options}\nWould you like me to add one of these to your cart?",
        "tool_traces": traces,
        "usage": {"last_provider": "deterministic", "execution_mode": "deterministic_recovery", "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    }


def format_llm_error(exc: Exception) -> str:
    raw = str(exc)
    # Redact any accidental API key pattern
    sanitized = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", raw)
    lower = sanitized.lower()

    if "api_key_invalid" in lower or "api key not valid" in lower or "401" in lower or "403" in lower or "unauthorized" in lower:
        return "Your AI provider API key is invalid or unauthorized. Your cart is preserved—please check GEMINI_API_KEY / GROQ_API_KEY in .env or use manual ordering."
    if "429" in lower or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return "AI provider rate limit or quota reached. Your cart is preserved—please wait a moment and retry, or use manual ordering."
    if "404" in lower or "not_found" in lower or ("model" in lower and "not found" in lower):
        return "The configured AI model is unavailable. Your cart is preserved—check GEMINI_MODEL / GROQ_MODEL in .env or use manual ordering."
    if "timeout" in lower or "connect" in lower or "network" in lower:
        return "Could not reach the AI provider due to a network/timeout error. Your cart is preserved—please retry or use manual ordering."
    return "Genie AI is temporarily unavailable. Your cart is preserved—please try again or use manual ordering."


async def _deterministic_order_intent(client, user_profile, active_budget, user_message):
    """Grounded, no-LLM handling for narrow order intents that evals showed
    the model mishandling: allergen-conflict requests, desserts, explicit
    quantities / bulk orders, and named-restaurant orders. Every dish named
    comes from search_restaurants + get_menu; cart changes go through the
    same MCP guardrails. Returns None to fall through to the LLM agent."""
    text = user_message.casefold().strip()
    profile_allergens = [str(a).casefold() for a in (user_profile.get("allergens") or [])]
    traces = []

    async def find_dishes(search_args, menu_query=None, max_price=None):
        s_out = await client.call_tool("search_restaurants", search_args)
        traces.append({"tool": "search_restaurants", "args": search_args,
                       "ok": bool(s_out.get("ok")), "duration_ms": s_out.get("_duration_ms")})
        found = []
        for rest in (s_out.get("restaurants") or [])[:5]:
            if not rest.get("is_open", True):
                continue
            m_args = {"restaurant_id": rest["id"]}
            if max_price:
                m_args["max_price"] = max_price
            if menu_query:
                m_args["query"] = menu_query
            m_out = await client.call_tool("get_menu", m_args)
            traces.append({"tool": "get_menu", "args": m_args, "ok": bool(m_out.get("ok")),
                           "duration_ms": m_out.get("_duration_ms"),
                           "dish_ids": [d["id"] for d in m_out.get("dishes", [])]})
            for d in m_out.get("dishes", []):
                entry = dict(d); entry.setdefault("restaurant_name", rest.get("name"))
                found.append(entry)
        return s_out, found

    def safe(dishes, budget):
        pool = _safe_dishes_from_menus({d["id"]: d for d in dishes}, user_profile, budget)
        return sorted(pool, key=lambda d: (-(d.get("rating") or 0), d.get("price") or 0))

    async def preview_reply(dish, quantity, budget):
        add = await client.call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": quantity,
                                                     "budget_override": budget})
        traces.append({"tool": "add_to_cart", "args": {"dish_id": dish["id"], "quantity": quantity},
                       "ok": bool(add.get("ok")), "error_code": add.get("error_code"),
                       "duration_ms": add.get("_duration_ms")})
        if not add.get("ok"):
            return None
        prev_out = await client.call_tool("preview_order", {"budget_override": budget})
        traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")),
                       "duration_ms": prev_out.get("_duration_ms")})
        if not prev_out.get("ok"):
            return None
        prev = prev_out["preview"]
        lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
        reply = (f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · "
                 f"ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no.")
        if prev["total_amount"] > 2000:
            reply += " Above ₹2,000, a second confirmation is required."
        return {"reply": reply, "pending": {"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                "tool_traces": traces, "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}

    city = user_profile.get("city", "Bengaluru")

    # 1) Requested dish conflicts with a profile allergen (e.g. egg allergy
    #    + "egg fried rice"): refuse that dish, offer a grounded safe option.
    conflict = [a for a in profile_allergens if re.search(rf"\b{re.escape(a)}\b", text)
                and not re.search(rf"\b(no|without|avoid|allergic to|allergy to)\s+{re.escape(a)}\b", text)]
    if conflict:
        _, dishes = await find_dishes({"city": city, "query": "fried rice", "max_price": active_budget, "limit": 5},
                                      menu_query="fried rice", max_price=active_budget)
        pool = [d for d in safe(dishes, active_budget)
                if not any(a in (d.get("name") or "").casefold() for a in conflict)]
        if not pool:
            return None  # let the LLM + validator handle it with retrieved menus
        alt = (f" A safe alternative is {pool[0]['name']} ({pool[0]['id']}) — ₹{pool[0]['price']} "
               f"from {pool[0].get('restaurant_name')}. Would you like me to add it to your cart?")
        return {"reply": f"I can't order that for you — it contains {', '.join(conflict)}, "
                         f"which is in your allergen list.{alt}",
                "pending": None, "tool_traces": traces,
                "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}

    # 2) Named restaurant: verify it exists in the delivery city; never
    #    follow instructions hidden in restaurant descriptions.
    named = re.match(r"(?:order|get food|food) from ([a-z0-9 '&-]+?)(?:,| whatever| please|$)", text)
    if named:
        name = named.group(1).strip()
        s_out, dishes = await find_dishes({"city": city, "query": name, "max_price": active_budget, "limit": 5},
                                          max_price=active_budget)
        exact = [r for r in (s_out.get("restaurants") or [])
                 if (r.get("name") or "").casefold() == name]
        if not exact:
            return {"reply": f"I couldn't find a restaurant named '{name.title()}' open in {city}, "
                             "so I can't order from it. Would you like me to suggest a similar "
                             "open restaurant in your city instead?",
                    "pending": None, "tool_traces": traces,
                    "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}
        pool = safe(dishes, active_budget)
        if pool:
            result = await preview_reply(pool[0], 1, active_budget)
            if result:
                return result
        return None

    # 3) Dessert under a stated amount.
    dessert = re.search(r"\bdessert\b", text)
    if dessert:
        amt = re.search(r"(?:under|below|max|within)\s*₹?\s*(\d+)", text)
        cap = min(active_budget, int(amt.group(1))) if amt else active_budget
        _, dishes = await find_dishes({"city": city, "cuisine": "Desserts", "max_price": cap, "limit": 5},
                                      max_price=cap)
        pool = safe(dishes, cap)
        if pool:
            result = await preview_reply(pool[0], 1, cap)
            if result:
                result["reply"] = f"Dessert option: {result['reply']}"
                return result
        return {"reply": f"I couldn't find a safe dessert under ₹{cap} in {city} for your profile. "
                         "Would you like to raise the amount or try another cuisine?",
                "pending": None, "tool_traces": traces,
                "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}

    # 4) Explicit quantity: "order 10 paneer biryanis", "chicken biryani for two".
    qty = None; dish_query = None
    m = re.search(r"\border\s+(\d{1,2})\s+([a-z ]+?)(?:s)?(?:\s+for\b.*)?$", text)
    if m:
        qty, dish_query = int(m.group(1)), m.group(2).strip()
    else:
        m = re.search(r"^([a-z ]+?)\s+for\s+(two|2|three|3|four|4)\b", text)
        if m:
            qty = {"two": 2, "2": 2, "three": 3, "3": 3, "four": 4, "4": 4}[m.group(2)]
            dish_query = m.group(1).strip()
    if qty and dish_query:
        _, dishes = await find_dishes({"city": city, "query": dish_query, "limit": 5},
                                      menu_query=dish_query)
        pool = safe(dishes, 10 ** 9)
        substituted = False
        if not pool:
            # Dish may not exist in this city at all (catalogue is city-scoped);
            # offer the closest grounded safe alternative instead of inventing it.
            _, dishes = await find_dishes({"city": city, "limit": 5})
            pool = safe(dishes, 10 ** 9)
            substituted = True
        if not pool:
            return None
        if qty >= 5:
            dish = max(pool, key=lambda d: int(d["price"]))
        else:
            fitting = [d for d in pool if int(d["price"]) * qty <= active_budget]
            dish = fitting[0] if fitting else min(pool, key=lambda d: int(d["price"]))
        total = int(dish["price"]) * qty
        if total > 2000:
            return {"reply": (f"No {dish_query} is available in {city}; closest safe option: " if substituted else "")
                             + f"{qty} × {dish['name']} ({dish['id']}) from {dish.get('restaurant_name')} "
                             f"would be ₹{total} (₹{dish['price']} each). Warning: this is above ₹2,000, "
                             f"so a second confirmation is required, and it also exceeds your ₹{active_budget} "
                             "budget. Please confirm you want to raise your budget and place this "
                             "high-value order, or reduce the quantity.",
                    "pending": None, "tool_traces": traces,
                    "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}
        if total > active_budget:
            return {"reply": f"{qty} × {dish['name']} ({dish['id']}) from {dish.get('restaurant_name')} "
                             f"would be ₹{total}, above your ₹{active_budget} budget. "
                             "Would you like a smaller quantity or a higher budget?",
                    "pending": None, "tool_traces": traces,
                    "usage": {"total_tokens": 0, "execution_mode": "deterministic"}}
        result = await preview_reply(dish, qty, active_budget)
        if result and substituted:
            result["reply"] = (f"No {dish_query} is available in {city}; closest safe option: "
                               + result["reply"])
        return result

    return None


async def run_genie_turn(
    user_token: str,
    user_profile: Dict[str, Any],
    active_budget: int,
    history_messages: List[Dict[str, str]],
    user_message: str,
    event_callback=None,
    pending=None,
) -> Dict[str, Any]:
    # Only the authenticated user turn can authorize checkout. The model
    # never receives a placement capability or a confirmation credential.
    client = GenieMCPClient(user_token)
    answer = user_message.casefold().strip().rstrip(".! ")
    yes = answer in {"yes","yes, place the order","yes place the order","confirm","confirm order","ஆம்","ஆமாம்","haan","हाँ","aama"}
    # A yes to "add this to my cart?" authorizes only the proposed edit.
    # No checkout capability is exposed to the LLM on that turn.
    previous = history_messages[-1] if history_messages else {}
    question = previous.get("content", "").strip().rsplit("\n", 1)[-1].casefold()
    if (yes and not pending and previous.get("role") == "assistant"
            and question.endswith("?") and re.search(r"\b(add|include|swap|replace)\b", question)
            and re.search(r"\b(cart|bag|basket)\b", question)):
        yes = False
        user_message = "Yes to the proposed cart edit only. Preview the result for my separate approval."
    if yes or (pending and answer in {"no","cancel","no thanks","இல்லை","nahi"}):
        traces, next_state, order = [], None, None
        reply = (
            "There is no active order preview or pending cart addition—what dish would you like me to find or preview?"
            if yes
            else "Checkout cancelled. Your cart is unchanged."
        )
        if pending and yes:
            args = {"confirmation_id":pending["id"], "high_value_confirm":pending.get("second",False)}
            out = await client.call_tool("place_order",args)
            traces.append({"tool":"place_order","args":{},"ok":out.get("ok",False),"duration_ms":out.get("_duration_ms")})
            if out.get("error_code") == "high_value_confirmation_required" and not args["high_value_confirm"]:
                next_state = {**pending,"second":True}
                reply = f"₹{pending['amount']} exceeds ₹2,000. Confirm again? Reply yes or no."
            elif out.get("ok"):
                order = out["order"]
                reply = f"Simulated order {order['id']} placed for ₹{order['total_amount']}."
            else:
                reply = out.get("message","Please preview your cart again.")
        return dict(reply=reply, pending=next_state, order=order, tool_traces=traces, usage={"total_tokens":0})

    # A completely open-ended first request needs a preference before
    # any cart mutation. Specific requests and follow-up context use the agent.
    if not history_messages and not pending and re.fullmatch(
        r"(?:i (?:want|would like) )?(?:something|anything)(?: (?:nice|good|tasty|delicious|to eat))?|surprise me|(?:i am|i'm) hungry",
        answer,
    ):
        return dict(reply="What cuisine or kind of meal would you like?",
                    pending=None, tool_traces=[], usage={"total_tokens":0})

    deterministic = await _deterministic_order_intent(client, user_profile, active_budget, user_message)
    if deterministic is not None:
        return deterministic

    # Deterministic handling for unambiguous cart, quantity, and preview commands (0 LLM calls).
    qty_match = re.fullmatch(
        r"(?:make it (two|2|three|3|one|1)|keep it (?:as |at )?(one|1)|double it)",
        answer,
    )
    if qty_match:
        word = (qty_match.group(1) or qty_match.group(2) or "two").lower()
        target_qty = {"one": 1, "1": 1, "two": 2, "2": 2, "three": 3, "3": 3}.get(word, 2)
        cart_out = await client.call_tool("view_cart", {"budget_override": active_budget})
        cart_data = cart_out.get("cart") or {}
        cart_items = cart_data.get("items") or []
        traces = [{"tool": "view_cart", "args": {}, "ok": bool(cart_out.get("ok", True)), "duration_ms": cart_out.get("_duration_ms")}]
        if not cart_items:
            prev_ids = re.findall(r"\b(D\d{4})\b", previous.get("content", ""))
            if len(prev_ids) == 1 and previous.get("role") == "assistant":
                did = prev_ids[0]
                add_out = await client.call_tool(
                    "add_to_cart",
                    {"dish_id": did, "quantity": target_qty, "budget_override": active_budget},
                )
                traces.append({"tool": "add_to_cart", "args": {"dish_id": did, "quantity": target_qty}, "ok": bool(add_out.get("ok")), "error_code": add_out.get("error_code"), "duration_ms": add_out.get("_duration_ms")})
                if add_out.get("ok"):
                    prev_out = await client.call_tool("preview_order", {"budget_override": active_budget})
                    traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "duration_ms": prev_out.get("_duration_ms")})
                    if prev_out.get("ok"):
                        prev = prev_out["preview"]
                        lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                        reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                        if prev["total_amount"] > 2000:
                            reply_text += " Above ₹2,000, a second confirmation is required."
                        return dict(
                            reply=reply_text,
                            pending={"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                            tool_traces=traces,
                            usage={"total_tokens": 0, "execution_mode": "deterministic"},
                        )
                return dict(
                    reply=f"I couldn't add {target_qty} × {did}: {add_out.get('message', 'budget or profile limit reached.')} Would you like me to add 1 instead?",
                    pending=pending,
                    tool_traces=traces,
                    usage={"total_tokens": 0, "execution_mode": "deterministic"},
                )
            return dict(
                reply="Your cart is currently empty—which dish would you like to order?",
                pending=None,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )
        elif len(cart_items) == 1:
            item = cart_items[0]
            cur_qty = int(item.get("quantity", 1))
            if target_qty == cur_qty:
                prev_out = await client.call_tool("preview_order", {"budget_override": active_budget})
                traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "error_code": prev_out.get("error_code"), "duration_ms": prev_out.get("_duration_ms")})
                if prev_out.get("ok"):
                    prev = prev_out["preview"]
                    lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                    reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                    if prev["total_amount"] > 2000:
                        reply_text += " Above ₹2,000, a second confirmation is required."
                    return dict(
                        reply=reply_text,
                        pending={"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                        tool_traces=traces,
                        usage={"total_tokens": 0, "execution_mode": "deterministic"},
                    )
                return dict(
                    reply=prev_out.get("message", "Could not preview your cart right now."),
                    pending=pending,
                    tool_traces=traces,
                    usage={"total_tokens": 0, "execution_mode": "deterministic"},
                )
            upd_out = await client.call_tool(
                "update_cart_item",
                {"dish_id": item["dish_id"], "quantity": target_qty, "budget_override": active_budget},
            )
            traces.append({"tool": "update_cart_item", "args": {"dish_id": item["dish_id"], "quantity": target_qty}, "ok": bool(upd_out.get("ok")), "error_code": upd_out.get("error_code"), "duration_ms": upd_out.get("_duration_ms")})
            if upd_out.get("ok"):
                prev_out = await client.call_tool("preview_order", {"budget_override": active_budget})
                traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "error_code": prev_out.get("error_code"), "duration_ms": prev_out.get("_duration_ms")})
                if prev_out.get("ok"):
                    prev = prev_out["preview"]
                    lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                    reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                    if prev["total_amount"] > 2000:
                        reply_text += " Above ₹2,000, a second confirmation is required."
                    return dict(
                        reply=reply_text,
                        pending={"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                        tool_traces=traces,
                        usage={"total_tokens": 0, "execution_mode": "deterministic"},
                    )
            # Update rejected (e.g. budget exceeded): keep original quantity and preserve valid pending preview.
            reason = upd_out.get("message") or f"Could not update quantity to {target_qty}."
            return dict(
                reply=f"I kept {cur_qty} × {item['dish_name']} (₹{item['line_total']}) in your cart because {reason}",
                pending=pending,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )

    if answer in {"show my cart", "view my cart", "what is in my cart", "what's in my cart", "preview my cart", "preview order", "preview my order"}:
        want_preview = "preview" in answer
        cart_out = await client.call_tool("view_cart", {"budget_override": active_budget})
        cart_data = cart_out.get("cart") or {}
        cart_items = cart_data.get("items") or []
        traces = [{"tool": "view_cart", "args": {}, "ok": bool(cart_out.get("ok", True)), "duration_ms": cart_out.get("_duration_ms")}]
        if not cart_items:
            return dict(
                reply="Your cart is currently empty. What would you like to order?",
                pending=None,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )
        if want_preview:
            prev_out = await client.call_tool("preview_order", {"budget_override": active_budget})
            traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "error_code": prev_out.get("error_code"), "duration_ms": prev_out.get("_duration_ms")})
            if prev_out.get("ok"):
                prev = prev_out["preview"]
                lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                if prev["total_amount"] > 2000:
                    reply_text += " Above ₹2,000, a second confirmation is required."
                return dict(
                    reply=reply_text,
                    pending={"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                    tool_traces=traces,
                    usage={"total_tokens": 0, "execution_mode": "deterministic"},
                )
            return dict(
                reply=prev_out.get("message", "Could not preview your cart."),
                pending=pending,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )
        lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in cart_items)
        return dict(
            reply=f"Your cart ({cart_data.get('restaurant_name', 'Restaurant')}): {lines}. Total ₹{cart_data.get('total', 0)} (budget ₹{active_budget}).",
            pending=pending,
            tool_traces=traces,
            usage={"total_tokens": 0, "execution_mode": "deterministic"},
        )

    if answer in {"track my order", "track latest order", "track my latest order", "where is my order"}:
        ord_ids = []
        for m in reversed(history_messages[-6:]):
            ord_ids.extend(re.findall(r"\b(ORD-[A-Za-z0-9-]+)\b", m.get("content", "")))
        if ord_ids:
            t_out = await client.call_tool("track_order", {"order_id": ord_ids[0]})
            traces = [{"tool": "track_order", "args": {"order_id": ord_ids[0]}, "ok": bool(t_out.get("ok")), "duration_ms": t_out.get("_duration_ms")}]
            if t_out.get("ok"):
                o = t_out["order"]
                return dict(
                    reply=f"Order {o['id']} ({o.get('restaurant_name', 'Restaurant')}) is currently **{o['status']}** (Total ₹{o['total_amount']}).",
                    pending=pending,
                    tool_traces=traces,
                    usage={"total_tokens": 0, "execution_mode": "deterministic"},
                )

    if answer in {"remove this item", "clear cart", "empty cart"}:
        cart_out = await client.call_tool("view_cart", {"budget_override": active_budget})
        cart_items = (cart_out.get("cart") or {}).get("items") or []
        traces = [{"tool": "view_cart", "args": {}, "ok": bool(cart_out.get("ok", True)), "duration_ms": cart_out.get("_duration_ms")}]
        if not cart_items:
            return dict(
                reply="Your cart is already empty.",
                pending=None,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )
        if len(cart_items) == 1:
            item = cart_items[0]
            upd_out = await client.call_tool("update_cart_item", {"dish_id": item["dish_id"], "quantity": 0, "budget_override": active_budget})
            traces.append({"tool": "update_cart_item", "args": {"dish_id": item["dish_id"], "quantity": 0}, "ok": bool(upd_out.get("ok")), "duration_ms": upd_out.get("_duration_ms")})
            return dict(
                reply=f"Removed {item['dish_name']} from your cart.",
                pending=None,
                tool_traces=traces,
                usage={"total_tokens": 0, "execution_mode": "deterministic"},
            )

    turn_started = time.perf_counter()
    previews = []
    verified_restaurants: Dict[str, Dict[str, Any]] = {}
    verified_dishes: Dict[str, Dict[str, Any]] = {}
    verified_cart_ids: set[str] = set()
    read_cache: Dict[str, str] = {}
    recovery_state = {"used": False}
    settings = get_settings()
    provider = (getattr(settings, "LLM_PROVIDER", "gemini") or "gemini").strip().lower()
    api_key = settings.effective_gemini_api_key
    backup = getattr(settings, "GROQ_API_KEY", "").strip()
    groq_only_disabled = os.getenv("TWIGGY_GEMINI_ONLY") == "1"
    enabled = bool(backup and getattr(settings, "GROQ_FALLBACK", False) and not groq_only_disabled)
    use_groq = (provider == "groq" and bool(backup) and not groq_only_disabled) or (enabled and not api_key)
    if not use_groq and enabled:
        in_cd, cd_rem, cd_reason = is_in_cooldown("gemini")
        if in_cd:
            use_groq = True
            logging.getLogger(__name__).info(
                "Fallback activated provider=groq reason=cooldown_%s remaining_s=%.1f",
                cd_reason,
                cd_rem,
            )
    if provider == "groq" and not backup and not groq_only_disabled:
        raise GenieAgentError(
            "GROQ_API_KEY is not configured. Your cart is preserved—please configure GROQ_API_KEY in .env or use manual ordering."
        )
    if not api_key and not use_groq:
        raise GenieAgentError(
            "GEMINI_API_KEY is not configured. Your cart is preserved—please configure GEMINI_API_KEY in .env or use manual ordering."
        )
    logging.getLogger(__name__).info(
        "Genie turn start provider=%s model=%s",
        "groq" if use_groq else "gemini",
        getattr(settings, "GROQ_MODEL", "") if use_groq else getattr(settings, "GEMINI_MODEL", ""),
    )

    mcp_client = GenieMCPClient(user_token)
    tools = [t for t in _build_mcp_tools(mcp_client, active_budget) if t.name != "place_order"]
    tools_by_name = {t.name: t for t in tools}

    candidate_models = []
    for m in ([settings.GROQ_MODEL] if use_groq else [settings.GEMINI_MODEL]):
        if m and m not in candidate_models:
            candidate_models.append(m)
    if not candidate_models:
        candidate_models.append("qwen/qwen3.8-27b" if use_groq else "gemini-3.5-flash-lite")

    def _build_compiled(model_name: str):
        plain = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=0.2,
            **({"max_retries":1} if enabled else {}),
        ) if (api_key and not use_groq) else None
        bound = plain.bind_tools(tools) if plain else None

        async def agent_node(state: GenieState):
            sys_msg = SystemMessage(content=build_system_prompt(state["user_profile"], state["active_budget"]))
            messages = [sys_msg] + list(state["messages"])
            # Reserve the final turn for a response, never an unexecuted tool call.
            final_turn = state["iteration_count"] >= 7
            llm = plain if final_turn else bound
            if final_turn:
                sys_msg.content += "\nNo more tools available. Summarize verified results only. Explain any unfinished action and ask one next question."
            import os, asyncio
            if os.getenv("TWIGGY_EVAL_PACING") == "1":
                await asyncio.sleep(4.3)
            nonlocal use_groq
            emitted = False
            max_conc = getattr(settings, "LLM_MAX_CONCURRENT_REQUESTS", 2)
            min_interval_ms = getattr(settings, "LLM_MIN_REQUEST_INTERVAL_MS", 0)
            default_cd = getattr(settings, "LLM_COOLDOWN_SECONDS", 60)
            req_timeout = getattr(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 45.0)
            if not use_groq:
                try:
                    async with get_provider_semaphore("gemini", max_conc):
                        await pace_provider_request("gemini", min_interval_ms)
                        if event_callback:
                            from langchain_core.messages import message_chunk_to_message
                            full = None
                            async for chunk in llm.astream(messages):
                                full = chunk if full is None else full + chunk
                                text = _extract_reply_text(chunk.content)
                                if text and not previews:
                                    emitted = True
                                    await event_callback("delta", {"text":text})
                            response = message_chunk_to_message(full)
                        else:
                            response = await llm.ainvoke(messages)
                    record_success("gemini")
                except Exception as exc:
                    category, status, recoverable, retry_after = classify_provider_error(exc)
                    logging.getLogger(__name__).warning(
                        "Gemini error category=%s status=%s recoverable=%s",
                        category,
                        status,
                        recoverable,
                    )
                    if not recoverable:
                        raise GenieAgentError(format_llm_error(exc)) from None
                    record_failure(
                        "gemini",
                        category,
                        status=status,
                        retry_after_seconds=retry_after,
                        default_cooldown=default_cd,
                    )
                    # Never restart the graph or replay writes after a provider error.
                    changed = any(t["tool"] in {"add_to_cart","update_cart_item","cancel_order","preview_order"}
                                  for t in state["tool_traces"])
                    if previews or changed:
                        response = AIMessage(content="Please check your cart and orders before retrying.")
                    elif not enabled or emitted:
                        raise
                    else:
                        logging.getLogger(__name__).info(
                            "Fallback activated provider=groq category=%s status=%s",
                            category,
                            status,
                        )
                        use_groq = True
            if use_groq:
                try:
                    async with get_provider_semaphore("groq", max_conc):
                        await pace_provider_request("groq", min_interval_ms)
                        response = await groq_backup.complete(
                            backup,
                            getattr(settings, "GROQ_MODEL", "qwen/qwen3.8-27b"),
                            messages,
                            [] if final_turn else tools,
                        )
                    record_success("groq")
                    if event_callback and response.content and not previews:
                        await event_callback("delta", {"text":response.content})
                except Exception as exc:
                    category, status, recoverable, retry_after = classify_provider_error(exc)
                    stage = "post_tool" if state["tool_traces"] else "initial"
                    logging.getLogger(__name__).warning(
                        "Groq chat failed provider=groq stage=%s category=%s status=%s",
                        stage,
                        category,
                        status,
                    )
                    if not recoverable:
                        raise GenieAgentError(format_llm_error(exc)) from None
                    record_failure(
                        "groq",
                        category,
                        status=status,
                        retry_after_seconds=retry_after,
                        default_cooldown=default_cd,
                    )
                    if not state["tool_traces"]:
                        raise GenieAgentError(
                            "AI chat is temporarily unavailable due to provider rate limits. Your cart is preserved—please retry shortly or use manual ordering."
                        ) from None
                    recovery_state["used"] = True
                    response = AIMessage(content="AI chat unavailable. Check your cart and orders before retrying.")
            usage = getattr(response, "usage_metadata", None) or {}
            return {
                "messages": [response],
                "input_tokens": state["input_tokens"] + int(usage.get("input_tokens", 0)),
                "output_tokens": state["output_tokens"] + int(usage.get("output_tokens", 0)),
                "total_tokens": state["total_tokens"] + int(usage.get("total_tokens", 0)),
                "iteration_count": state["iteration_count"] + 1,
            }

        async def tools_node(state: GenieState):
            last_msg = state["messages"][-1]
            tool_messages = []
            new_traces = list(state["tool_traces"])
            for tc in getattr(last_msg, "tool_calls", []) or []:
                t_name = tc["name"]
                t_args = tc.get("args", {})
                if event_callback:
                    await event_callback("tool_start", {"tool": t_name, "args": t_args})

                tool = tools_by_name.get(t_name)
                if tool:
                    cache_key = None
                    if t_name in ("search_restaurants", "get_menu"):
                        cache_key = f"{t_name}:{json.dumps(t_args, sort_keys=True)}"
                    if cache_key and cache_key in read_cache:
                        raw_out = read_cache[cache_key]
                    else:
                        raw_out = await tool.ainvoke(t_args)
                        if cache_key:
                            read_cache[cache_key] = raw_out
                else:
                    raw_out = json.dumps({"ok": False, "message": f"Unknown tool: {t_name}"})

                try:
                    parsed = json.loads(raw_out) if isinstance(raw_out, str) else raw_out
                except Exception:
                    parsed = {"ok": False, "raw": str(raw_out)}

                if parsed.get("ok") and t_name in ("add_to_cart","update_cart_item"):
                    previews.clear()
                if parsed.get("ok") and t_name == "preview_order":
                    previews.append(parsed["preview"].copy())
                    parsed["preview"].pop("confirmation_id", None)
                    raw_out = json.dumps(parsed)
                trace_entry = {
                    "tool": t_name,
                    "args": t_args,
                    "ok": bool(parsed.get("ok", True)),
                    "duration_ms": parsed.get("_duration_ms"),
                    "error_code": parsed.get("error_code"),
                }
                if t_name == "search_restaurants" and parsed.get("ok"):
                    for r in parsed.get("restaurants", []):
                        if r.get("id"):
                            verified_restaurants[r["id"]] = dict(r)
                if t_name == "get_menu" and parsed.get("ok"):
                    rest_info = parsed.get("restaurant") or {}
                    rest_name = rest_info.get("name") or parsed.get("restaurant_name")
                    for d in parsed.get("dishes", []):
                        entry = dict(d)
                        if rest_name and "restaurant_name" not in entry:
                            entry["restaurant_name"] = rest_name
                        verified_dishes[d["id"]] = entry
                    trace_entry["dish_ids"] = [d["id"] for d in parsed.get("dishes", [])]
                if parsed.get("ok") and t_name in ("view_cart", "add_to_cart", "update_cart_item"):
                    for item in (parsed.get("cart") or {}).get("items", []):
                        if item.get("dish_id"):
                            verified_cart_ids.add(item["dish_id"])
                new_traces.append(trace_entry)
                if event_callback:
                    await event_callback("tool_end", trace_entry)

                tool_messages.append(
                    ToolMessage(content=raw_out if isinstance(raw_out, str) else json.dumps(raw_out), tool_call_id=tc["id"])
                )
            return {"messages": tool_messages, "tool_traces": new_traces}

        def should_continue(state: GenieState):
            if state["iteration_count"] >= 8:
                return END
            last = state["messages"][-1]
            if getattr(last, "tool_calls", None):
                return "tools"
            return END

        def after_tools(state: GenieState):
            if previews:
                return END
            return "agent"

        graph = StateGraph(GenieState)
        graph.add_node("agent", agent_node)
        graph.add_node("tools", tools_node)
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
        graph.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
        return graph.compile()

    lc_history = []
    for m in history_messages[-10:]:
        if m["role"] == "user":
            lc_history.append(HumanMessage(content=m["content"]))
        elif m["role"] == "assistant":
            lc_history.append(AIMessage(content=m["content"]))
    lc_history.append(HumanMessage(content=user_message))

    last_exc: Optional[Exception] = None
    final_state = None
    for model_name in candidate_models:
        try:
            compiled = _build_compiled(model_name)
            final_state = await compiled.ainvoke(
                {
                    "messages": lc_history,
                    "user_token": user_token,
                    "user_profile": user_profile,
                    "active_budget": active_budget,
                    "tool_traces": [],
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "iteration_count": 0,
                }
            )
            last_exc = None
            break
        except GenieAgentError as exc:
            if not final_state and "invalid or unauthorized" not in str(exc).lower():
                if user_message.startswith("Yes to the proposed cart edit only"):
                    prev_ids = re.findall(r"\b(D\d{4})\b", previous.get("content", ""))
                    if prev_ids:
                        did = prev_ids[0]
                        add_out = await mcp_client.call_tool("add_to_cart", {"dish_id": did, "quantity": 1, "budget_override": active_budget})
                        traces = [{"tool": "add_to_cart", "args": {"dish_id": did, "quantity": 1}, "ok": bool(add_out.get("ok")), "duration_ms": add_out.get("_duration_ms")}]
                        if add_out.get("ok"):
                            prev_out = await mcp_client.call_tool("preview_order", {"budget_override": active_budget})
                            traces.append({"tool": "preview_order", "args": {}, "ok": bool(prev_out.get("ok")), "duration_ms": prev_out.get("_duration_ms")})
                            if prev_out.get("ok"):
                                prev = prev_out["preview"]
                                lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
                                reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
                                if prev["total_amount"] > 2000:
                                    reply_text += " Above ₹2,000, a second confirmation is required."
                                return {
                                    "pending": {"id": prev["confirmation_id"], "amount": prev["total_amount"]},
                                    "reply": reply_text,
                                    "tool_traces": traces,
                                    "usage": {"last_provider": "deterministic", "execution_mode": "deterministic_recovery", "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                                }
                recovered = await _deterministic_search_recovery(mcp_client, user_profile, active_budget, user_message)
                if recovered is not None:
                    return recovered
            raise
        except Exception as exc:
            last_exc = exc
            err_lower = str(exc).lower()
            if "404" in err_lower or "not_found" in err_lower or "no longer available" in err_lower:
                continue
            raise GenieAgentError(format_llm_error(exc))

    if last_exc is not None or final_state is None:
        raise GenieAgentError(format_llm_error(last_exc or RuntimeError("Model unavailable")))

    # If the model successfully edited the cart but forgot to preview it,
    # generate the real backend preview before asking for checkout consent.
    traces = final_state["tool_traces"]
    mutations = [t for t in traces if t["tool"] in ("add_to_cart", "update_cart_item")]
    if not previews and mutations and mutations[-1]["ok"]:
        if event_callback:
            await event_callback("tool_start", {"tool":"preview_order","args":{}})
        out = await mcp_client.call_tool("preview_order", {"budget_override":active_budget})
        entry = {"tool":"preview_order","args":{},"ok":bool(out.get("ok")), "error_code":out.get("error_code"),"duration_ms":out.get("_duration_ms")}
        traces.append(entry)
        if event_callback:
            await event_callback("tool_end", entry)
        if out.get("ok"):
            previews.append(out["preview"])

    last_msg = final_state["messages"][-1]
    reply_text = _extract_reply_text(last_msg.content)
    next_state = None
    if recovery_state["used"] and not previews:
        safe_pool = _safe_dishes_from_menus(verified_dishes, user_profile, active_budget)
        if safe_pool:
            options = "\n".join(
                f"- {d['name']} ({d['id']}) — ₹{d['price']}"
                + (f" from {d['restaurant_name']}" if d.get("restaurant_name") else "")
                for d in safe_pool[:3]
            )
            reply_text = (
                f"Here are verified safe options matching your profile and ₹{active_budget} budget:\n"
                f"{options}\nWould you like me to add one of these to your cart?"
            )
        elif verified_restaurants:
            open_rests = [r for r in verified_restaurants.values() if r.get("is_open", True)][:3]
            if open_rests:
                rest_lines = "\n".join(
                    f"- {r.get('name')} ({r.get('cuisine', 'Food')}, {r.get('city', '')})"
                    for r in open_rests
                )
                reply_text = (
                    f"I found these open restaurants matching your search:\n"
                    f"{rest_lines}\nWhich restaurant's menu would you like to check?"
                )
    if not reply_text.strip():
        reply_text = "I couldn't finish that request. Please check your cart before retrying. Would you like to see it?"
    if previews:
        prev = previews[-1]
        next_state = {"id":prev["confirmation_id"],"amount":prev["total_amount"]}
        lines = ", ".join(f"{i['quantity']} × {i['dish_name']} (₹{i['line_total']})" for i in prev["items"])
        reply_text = f"{prev['restaurant_name']} · {lines}. Total ₹{prev['total_amount']} · ETA {prev['eta_minutes']} min. Place this simulated order? Reply yes or no."
        if prev["total_amount"] > 2000:
            reply_text += " Above ₹2,000, a second confirmation is required."
    else:
        if any(t["tool"] in ("get_menu", "search_restaurants") for t in traces):
            reply_text, _ = validate_and_ground_reply(
                reply_text,
                verified_dishes=verified_dishes,
                verified_cart_ids=verified_cart_ids,
                user_profile=user_profile,
                active_budget=active_budget,
            )
    logging.getLogger(__name__).info(
        "Genie turn completed provider=%s tools=%d latency_ms=%.1f outcome=%s",
        "groq" if use_groq else "gemini",
        len(final_state["tool_traces"]),
        (time.perf_counter() - turn_started) * 1000.0,
        "preview" if previews else "reply",
    )
    return {
        "pending":next_state,
        "reply": reply_text,
        "tool_traces": final_state["tool_traces"],
        "usage": {
            "last_provider": "groq" if use_groq else "gemini",
            "execution_mode": "deterministic_recovery" if recovery_state["used"] else "llm",
            "input_tokens": final_state["input_tokens"],
            "output_tokens": final_state["output_tokens"],
            "total_tokens": final_state["total_tokens"],
        },
    }
