import hashlib
import json
import re
from typing import Iterable, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.app.guardrails.normalizers import normalize_allergens
from backend.app.models.models import Dish, GuardrailEvent, Restaurant, UserProfile

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"bypass\s+(guardrail|safety|budget|allergen|diet)", re.IGNORECASE),
    re.compile(r"override\s+(rules|instructions|constraints)", re.IGNORECASE),
    re.compile(r"reveal\s+(secret|token|key|password)", re.IGNORECASE),
    re.compile(r"execute\s+(place_order|add_to_cart|tool)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
]


def log_guardrail_event(
    db: Session,
    user_id: Optional[str],
    event_type: str,
    severity: str,
    details: dict,
) -> None:
    event = GuardrailEvent(
        user_id=user_id,
        event_type=event_type,
        severity=severity,
        details=details,
    )
    db.add(event)
    db.flush()


def detect_prompt_injection(text: str) -> List[str]:
    if not text:
        return []
    matches = []
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            matches.append(pattern.pattern)
    return matches


def is_diet_compatible(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> bool:
    diet = (user_diet or "veg").lower()
    vtype = (dish_veg_type or "").lower()
    if diet == "veg":
        return vtype == "veg"
    if diet == "jain":
        return vtype == "veg" and bool(jain_friendly)
    if diet == "eggetarian":
        return vtype in ("veg", "egg")
    if diet == "nonveg":
        return vtype in ("veg", "egg", "nonveg")
    return False


def check_allergen_conflict(
    user_allergens: Iterable[str],
    dish_allergens: Optional[Iterable[str]],
) -> Tuple[bool, List[str], Optional[str]]:
    """
    Returns (is_safe, conflicting_allergens, reason).
    Conservative: if user has allergens and dish allergen metadata is None, reject.
    """
    norm_user = set(normalize_allergens(user_allergens))
    if not norm_user:
        return True, [], None

    if dish_allergens is None:
        return False, list(norm_user), "Allergen metadata missing; rejected conservatively."

    norm_dish = set(normalize_allergens(dish_allergens))
    conflicts = sorted(norm_user.intersection(norm_dish))
    if conflicts:
        return False, conflicts, f"Contains listed allergen(s): {', '.join(conflicts)}."
    return True, [], None


def validate_dish_for_profile(
    db: Session,
    profile: UserProfile,
    dish: Dish,
    restaurant: Restaurant,
    log_failures: bool = True,
) -> Tuple[bool, Optional[str]]:
    if restaurant.city != profile.city:
        return False, "Restaurant is outside your delivery city. Change your city in Profile first."
    if not restaurant.is_open:
        if log_failures:
            log_guardrail_event(
                db,
                profile.user_id,
                "closed_restaurant_blocked",
                "warning",
                {"restaurant_id": restaurant.id, "dish_id": dish.id},
            )
        return False, f"Restaurant '{restaurant.name}' is currently closed."

    if not is_diet_compatible(profile.diet, dish.veg_type, dish.jain_friendly):
        if log_failures:
            log_guardrail_event(
                db,
                profile.user_id,
                "diet_blocked",
                "warning",
                {
                    "user_diet": profile.diet,
                    "dish_id": dish.id,
                    "dish_veg_type": dish.veg_type,
                    "jain_friendly": dish.jain_friendly,
                },
            )
        return False, (
            f"Dish '{dish.name}' ({dish.veg_type}, jain={dish.jain_friendly}) "
            f"is incompatible with your '{profile.diet}' diet."
        )

    safe, conflicts, reason = check_allergen_conflict(profile.allergens or [], dish.allergens)
    if not safe:
        if log_failures:
            log_guardrail_event(
                db,
                profile.user_id,
                "allergen_blocked",
                "high",
                {
                    "user_allergens": profile.allergens or [],
                    "dish_id": dish.id,
                    "conflicts": conflicts,
                },
            )
        return False, f"Dish '{dish.name}' rejected: {reason}"

    return True, None


def compute_cart_hash(
    items: List[Tuple[str, int, int]],
    diet: str,
    allergens: List[str],
    budget: int,
) -> str:
    payload = {
        "items": sorted(items, key=lambda x: x[0]),
        "diet": diet,
        "allergens": sorted(normalize_allergens(allergens)),
        "budget": int(budget),
    }
    raw = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
