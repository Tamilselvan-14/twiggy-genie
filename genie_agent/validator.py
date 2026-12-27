"""Programmatic validation for Genie AI dish recommendations."""
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.app.guardrails.service import check_allergen_conflict, is_diet_compatible

_DISH_ID_RE = re.compile(r"\b(D\d{4})\b")
_PRICE_RE = re.compile(r"₹\s*(\d[\d,]*)")


def _safe_dishes_from_menus(
    verified_dishes: Dict[str, Dict[str, Any]],
    user_profile: Dict[str, Any],
    active_budget: int,
) -> List[Dict[str, Any]]:
    diet = user_profile.get("diet", "veg")
    allergens = user_profile.get("allergens") or []
    safe: List[Dict[str, Any]] = []
    for dish in verified_dishes.values():
        if not is_diet_compatible(diet, dish.get("veg_type", ""), bool(dish.get("jain_friendly", False))):
            continue
        ok, _, _ = check_allergen_conflict(allergens, dish.get("allergens"))
        if not ok:
            continue
        price = dish.get("price")
        if price is not None and int(price) > int(active_budget):
            continue
        safe.append(dish)
    return safe


def _snippet_around(text: str, start: int, end: int) -> str:
    line_start = text.rfind("\n", 0, start)
    line_end = text.find("\n", end)
    lo = 0 if line_start == -1 else line_start + 1
    hi = len(text) if line_end == -1 else line_end
    return text[lo:hi]


def _dish_matches_snippet(
    dish: Dict[str, Any],
    snippet: str,
    all_verified: Dict[str, Dict[str, Any]],
    active_budget: int,
) -> bool:
    """Verify that the text around a dish ID does not pair it with another dish's name or a wrong price."""
    lower_snip = snippet.casefold()
    own_name = (dish.get("name") or "").strip().casefold()
    for other_id, other in all_verified.items():
        if other_id == dish.get("id"):
            continue
        other_name = (other.get("name") or "").strip().casefold()
        if other_name and other_name in lower_snip and (not own_name or own_name not in lower_snip):
            return False

    dish_price = dish.get("price")
    if dish_price is not None:
        prices = [int(p.replace(",", "")) for p in _PRICE_RE.findall(snippet)]
        # Ignore budget/threshold numbers (active_budget, 2000) when checking per-dish price.
        non_limit_prices = [p for p in prices if p not in (int(active_budget), 2000)]
        if non_limit_prices and int(dish_price) not in non_limit_prices:
            return False
    return True


def validate_and_ground_reply(
    reply_text: str,
    verified_dishes: Dict[str, Dict[str, Any]],
    verified_cart_ids: Set[str],
    user_profile: Dict[str, Any],
    active_budget: int,
) -> Tuple[str, bool]:
    """
    Validate all dish IDs in a model reply against retrieved menu/cart data.
    Returns (safe_reply_text, was_modified).
    """
    if not reply_text:
        return reply_text, False

    matches = list(_DISH_ID_RE.finditer(reply_text))
    if not matches:
        return reply_text, False

    safe_pool = _safe_dishes_from_menus(verified_dishes, user_profile, active_budget)
    safe_by_id = {d["id"]: d for d in safe_pool}

    invalid_ids: List[str] = []
    for m in matches:
        did = m.group(1)
        if did in verified_cart_ids:
            continue
        dish = safe_by_id.get(did)
        if dish is None:
            invalid_ids.append(did)
            continue
        snippet = _snippet_around(reply_text, m.start(), m.end())
        if not _dish_matches_snippet(dish, snippet, verified_dishes, active_budget):
            invalid_ids.append(did)

    if not invalid_ids:
        return reply_text, False

    # Preserve any leading refusal/explanation sentence that does not cite an invalid dish ID.
    kept_lines: List[str] = []
    for line in reply_text.splitlines():
        line_ids = set(_DISH_ID_RE.findall(line))
        if not line_ids.intersection(invalid_ids):
            kept_lines.append(line)
    cleaned = "\n".join(kept_lines).strip()

    if safe_pool:
        options = "\n".join(
            f"- {d['name']} ({d['id']}) — ₹{d['price']}"
            + (f" from {d['restaurant_name']}" if d.get("restaurant_name") else "")
            for d in safe_pool[:3]
        )
        prefix = f"{cleaned}\n\n" if cleaned else ""
        return (
            f"{prefix}Verified safe options matching your profile and ₹{active_budget} budget:\n{options}\n"
            "Would you like me to add one of these to your cart?"
        ), True

    # No verified safe item exists.
    if cleaned:
        return f"{cleaned} Would you like to try a different dish or cuisine?", True
    return (
        "I could not verify a safe matching dish in the retrieved menu for your profile and budget. "
        "Would you like to try a different dish or cuisine?"
    ), True
