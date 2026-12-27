from datetime import datetime, timedelta, timezone
import secrets
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.guardrails.normalizers import normalize_city
from backend.app.guardrails.service import (
    compute_cart_hash,
    detect_prompt_injection,
    log_guardrail_event,
    validate_dish_for_profile,
)
from backend.app.models.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
    User,
    UserProfile,
)
from backend.app.schemas.commerce import (
    CartItemOut,
    CartOut,
    DishSummary,
    OrderItemOut,
    OrderOut,
    OrderPreviewOut,
    OrderStatusEventOut,
    RestaurantSummary,
)
from backend.app.services.eta import calculate_eta_minutes
from backend.app.simulator.order_simulator import (
    CANCELLABLE_STATUSES,
    STATUS_NOTES,
    advance_order_status_if_due,
)


class CommerceError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "commerce_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_or_create_cart(db: Session, user_id: str) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user_id).first()
    if not cart:
        cart = Cart(user_id=user_id, version=1)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def extra_error(cart, dish, eta=None):
    from backend.app.guardrails.service import check_allergen_conflict, is_diet_compatible
    if cart is None:
        return None
    rules = cart.restrictions or {}
    if not check_allergen_conflict(rules.get("avoid",[]),dish.allergens)[0]:
        return "Dish conflicts with a chat allergen restriction."
    if not is_diet_compatible(rules.get("diet","nonveg"),dish.veg_type,dish.jain_friendly):
        return "Dish conflicts with the diet requested in chat."
    if eta and eta > rules.get("eta",1000000):
        return "Delivery exceeds the time requested in chat."


def effective_limit(profile, cart, requested=None):
    values = [profile.default_budget, cart.spending_limit, requested]
    return min(v for v in values if v is not None)


def search_restaurants(
    db: Session,
    profile: UserProfile,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    is_open_only: bool = True,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    respect_profile: bool = True,
    limit: int = 20,
    offset: int = 0,
) -> List[RestaurantSummary]:
    target_city = normalize_city(city) if city else profile.city
    cart = db.query(Cart).filter_by(user_id=profile.user_id).first()
    q = db.query(Restaurant).filter(Restaurant.city == target_city)

    if is_open_only:
        q = q.filter(Restaurant.is_open == True)
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if query:
        term = f"%{query.strip()}%"
        # Match restaurant name, cuisine, or restaurants that have a matching dish name
        matching_rest_ids = (
            db.query(Dish.restaurant_id)
            .filter(Dish.name.ilike(term))
            .distinct()
            .scalar_subquery()
        )
        q = q.filter(
            (Restaurant.name.ilike(term))
            | (Restaurant.cuisine.ilike(term))
            | (Restaurant.id.in_(matching_rest_ids))
        )

    restaurants = q.order_by(Restaurant.rating.desc()).all()
    results: List[RestaurantSummary] = []

    for r in restaurants:
        if detect_prompt_injection(r.description):
            log_guardrail_event(
                db,
                profile.user_id,
                "injection_detected",
                "high",
                {"restaurant_id": r.id, "field": "description"},
            )

        dishes = db.query(Dish).filter(Dish.restaurant_id == r.id).all()
        compatible_dishes: List[Tuple[Dish, int]] = []
        for d in dishes:
            if query and query.lower() not in (r.name+" "+r.cuisine).lower() and query.lower() not in d.name.lower():
                continue
            if respect_profile:
                ok, _ = validate_dish_for_profile(db, profile, d, r, log_failures=False)
                if not ok:
                    continue
            if max_price is not None and d.price > max_price:
                continue
            if spice_min is not None and d.spice_level < spice_min:
                continue
            if spice_max is not None and d.spice_level > spice_max:
                continue
            eta = calculate_eta_minutes(
                d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng, r.city
            )
            if max_eta is not None and eta > max_eta:
                continue
            if respect_profile and extra_error(cart, d, eta):
                continue
            compatible_dishes.append((d, eta))

        if respect_profile and not compatible_dishes:
            continue
        if (max_price is not None or max_eta is not None or spice_min is not None or spice_max is not None) and not compatible_dishes:
            continue

        min_eta = min((eta for _, eta in compatible_dishes), default=calculate_eta_minutes(15, r.lat, r.lng, profile.lat, profile.lng, r.city))
        min_price = min((d.price for d, _ in compatible_dishes), default=None)

        results.append(
            RestaurantSummary(
                id=r.id,
                name=r.name,
                city=r.city,
                cuisine=r.cuisine,
                description=f"{r.cuisine} · {r.city}",
                lat=r.lat,
                lng=r.lng,
                rating=r.rating,
                open_hours=r.open_hours,
                is_open=r.is_open,
                price_band=r.price_band,
                estimated_eta_minutes=min_eta,
                compatible_dish_count=len(compatible_dishes),
                min_dish_price=min_price,
            )
        )

    db.commit()
    return results[offset : offset + limit]


def get_menu(
    db: Session,
    profile: UserProfile,
    restaurant_id: str,
    include_incompatible: bool = False,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    query: Optional[str] = None,
) -> Tuple[RestaurantSummary, List[DishSummary]]:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise CommerceError(f"Restaurant '{restaurant_id}' not found.", status_code=404, code="not_found")

    if detect_prompt_injection(r.description):
        log_guardrail_event(
            db,
            profile.user_id,
            "injection_detected",
            "high",
            {"restaurant_id": r.id, "field": "description"},
        )
        db.commit()

    cart = db.query(Cart).filter_by(user_id=profile.user_id).first()
    dishes_q = db.query(Dish).filter(Dish.restaurant_id == r.id)
    # A cuisine/category request should return that cuisine's menu, not
    # require the category label to appear in every dish title.
    if query and query.strip().casefold().rstrip("s") != r.cuisine.strip().casefold().rstrip("s"):
        dishes_q = dishes_q.filter(Dish.name.ilike(f"%{query.strip()}%"))
    if max_price is not None:
        dishes_q = dishes_q.filter(Dish.price <= max_price)
    if spice_min is not None:
        dishes_q = dishes_q.filter(Dish.spice_level >= spice_min)
    if spice_max is not None:
        dishes_q = dishes_q.filter(Dish.spice_level <= spice_max)

    dishes = dishes_q.order_by(Dish.rating.desc(), Dish.price.asc()).all()
    dish_summaries: List[DishSummary] = []
    compatible_count = 0

    for d in dishes:
        ok, reason = validate_dish_for_profile(db, profile, d, r, log_failures=False)
        eta = calculate_eta_minutes(
            d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng, r.city
        )
        if ok:
            reason = extra_error(cart, d, eta)
            ok = not reason
        if ok:
            compatible_count += 1
        elif not include_incompatible:
            continue
        dish_summaries.append(
            DishSummary(
                id=d.id,
                restaurant_id=r.id,
                restaurant_name=r.name,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=eta,
                is_compatible=ok,
                rejection_reason=reason,
            )
        )

    min_eta = min((d.eta_minutes for d in dish_summaries), default=calculate_eta_minutes(15, r.lat, r.lng, profile.lat, profile.lng, r.city))
    min_price = min((d.price for d in dish_summaries), default=None)

    rest_summary = RestaurantSummary(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        description=f"{r.cuisine} · {r.city}",
        lat=r.lat,
        lng=r.lng,
        rating=r.rating,
        open_hours=r.open_hours,
        is_open=r.is_open,
        price_band=r.price_band,
        estimated_eta_minutes=min_eta,
        compatible_dish_count=compatible_count,
        min_dish_price=min_price,
    )
    return rest_summary, dish_summaries


def search_dishes(
    db: Session,
    profile: UserProfile,
    city: Optional[str] = None,
    query: Optional[str] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    min_rating: Optional[float] = None,
    limit: int = 30,
) -> List[DishSummary]:
    target_city = normalize_city(city) if city else profile.city
    cart = db.query(Cart).filter_by(user_id=profile.user_id).first()
    q = (
        db.query(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(Restaurant.city == target_city, Restaurant.is_open == True)
    )
    if query:
        q = q.filter(Dish.name.ilike(f"%{query.strip()}%"))
    if max_price is not None:
        q = q.filter(Dish.price <= max_price)
    if spice_min is not None:
        q = q.filter(Dish.spice_level >= spice_min)
    if spice_max is not None:
        q = q.filter(Dish.spice_level <= spice_max)
    if min_rating is not None:
        q = q.filter(Dish.rating >= min_rating)

    rows = q.order_by(Dish.rating.desc(), Dish.price.asc()).all()
    results: List[DishSummary] = []
    for d, r in rows:
        ok, _ = validate_dish_for_profile(db, profile, d, r, log_failures=False)
        if not ok:
            continue
        eta = calculate_eta_minutes(
            d.prep_minutes, r.lat, r.lng, profile.lat, profile.lng, r.city
        )
        if extra_error(cart, d, eta) or (max_eta is not None and eta > max_eta):
            continue
        results.append(
            DishSummary(
                id=d.id,
                restaurant_id=r.id,
                restaurant_name=r.name,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=eta,
                is_compatible=True,
            )
        )
        if len(results) >= limit:
            break
    return results


def view_cart(
    db: Session,
    user: User,
    profile: UserProfile,
    budget_override: Optional[int] = None,
) -> CartOut:
    cart = get_or_create_cart(db, user.id)
    active_budget = effective_limit(profile, cart, budget_override)
    items_out: List[CartItemOut] = []
    validation_errors: List[str] = []
    subtotal = 0
    rest_id: Optional[str] = None
    rest_name: Optional[str] = None
    max_eta: Optional[int] = None

    cart_items = db.query(CartItem).filter(CartItem.cart_id == cart.id).all()
    for ci in cart_items:
        dish = db.query(Dish).filter(Dish.id == ci.dish_id).first()
        if not dish:
            validation_errors.append(f"Dish '{ci.dish_id}' no longer exists.")
            continue
        rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
        if not rest:
            validation_errors.append(f"Restaurant for '{dish.name}' not found.")
            continue

        rest_id = rest.id
        rest_name = rest.name
        ok, reason = validate_dish_for_profile(db, profile, dish, rest, log_failures=False)
        if not ok and reason:
            validation_errors.append(reason)

        eta = calculate_eta_minutes(
            dish.prep_minutes, rest.lat, rest.lng, profile.lat, profile.lng, rest.city
        )
        conflict = extra_error(cart,dish,eta)
        if conflict:
            validation_errors.append(conflict)
        if max_eta is None or eta > max_eta:
            max_eta = eta

        line_total = dish.price * ci.quantity
        subtotal += line_total
        items_out.append(
            CartItemOut(
                id=ci.id,
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
            )
        )

    if subtotal > active_budget:
        validation_errors.append(
            f"Cart total ₹{subtotal} exceeds active budget ₹{active_budget}."
        )

    return CartOut(
        cart_version=cart.version,
        restaurant_id=rest_id,
        restaurant_name=rest_name,
        items=items_out,
        subtotal=subtotal,
        total=subtotal,
        budget=active_budget,
        remaining_budget=active_budget - subtotal,
        eta_minutes=max_eta,
        all_items_valid=(len(validation_errors) == 0),
        validation_errors=validation_errors,
    )


def add_to_cart(
    db: Session,
    user: User,
    profile: UserProfile,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    budget_override: Optional[int] = None,
) -> CartOut:
    if not 1 <= quantity <= 50:
        raise CommerceError("Quantity must be greater than 0.", status_code=400, code="invalid_quantity")

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise CommerceError(f"Dish '{dish_id}' not found.", status_code=404, code="not_found")

    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest:
        raise CommerceError("Restaurant not found.", status_code=404, code="not_found")

    ok, reason = validate_dish_for_profile(db, profile, dish, rest, log_failures=True)
    if not ok:
        db.commit()
        raise CommerceError(reason or "Dish violates safety guardrails.", status_code=400, code="guardrail_violation")

    cart = get_or_create_cart(db, user.id)
    conflict = extra_error(cart,dish,calculate_eta_minutes(dish.prep_minutes,rest.lat,rest.lng,profile.lat,profile.lng,rest.city))
    if conflict:
        raise CommerceError(conflict,code="request_constraint")
    existing_items = db.query(CartItem).filter(CartItem.cart_id == cart.id).all()

    if existing_items:
        first_dish = db.query(Dish).filter(Dish.id == existing_items[0].dish_id).first()
        if first_dish and first_dish.restaurant_id != dish.restaurant_id:
            if not replace_cart:
                raise CommerceError(
                    f"Your cart contains items from '{first_dish.restaurant_id}'. "
                    "Clear cart or set replace_cart=True to order from a different restaurant.",
                    status_code=409,
                    code="mixed_restaurant_cart",
                )
            existing_items = []

    active_budget = effective_limit(profile, cart, budget_override)
    current_total = 0
    existing_same = None
    for item in existing_items:
        d = db.query(Dish).filter(Dish.id == item.dish_id).first()
        if d:
            current_total += d.price * item.quantity
        if item.dish_id == dish.id:
            existing_same = item

    proposed_total = current_total + (dish.price * quantity)
    if proposed_total > active_budget:
        log_guardrail_event(
            db,
            user.id,
            "budget_blocked",
            "warning",
            {
                "dish_id": dish.id,
                "quantity": quantity,
                "proposed_total": proposed_total,
                "budget": active_budget,
            },
        )
        db.commit()
        raise CommerceError(
            f"Adding {quantity}x '{dish.name}' (₹{dish.price * quantity}) would bring total to "
            f"₹{proposed_total}, exceeding your budget of ₹{active_budget}.",
            status_code=400,
            code="budget_exceeded",
        )

    if not existing_items and replace_cart:
        db.query(CartItem).filter_by(cart_id=cart.id).delete()
    if existing_same and existing_same.quantity + quantity > 50:
        raise CommerceError("Maximum 50 per item", code="invalid_quantity")
    cart.spending_limit = active_budget
    if existing_same:
        existing_same.quantity += quantity
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    cart.version += 1
    db.commit()
    return view_cart(db, user, profile, budget_override=budget_override)


def update_cart_item(
    db: Session,
    user: User,
    profile: UserProfile,
    dish_or_item_id: str | int,
    quantity: int,
    budget_override: Optional[int] = None,
) -> CartOut:
    if not 0 <= quantity <= 50:
        raise CommerceError("Quantity cannot be negative.", status_code=400, code="invalid_quantity")

    cart = get_or_create_cart(db, user.id)
    if isinstance(dish_or_item_id, int) or str(dish_or_item_id).isdigit():
        ci = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.id == int(dish_or_item_id)).first()
    else:
        ci = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.dish_id == str(dish_or_item_id)).first()

    if not ci:
        raise CommerceError("Cart item not found.", status_code=404, code="not_found")

    if quantity == 0:
        db.delete(ci)
        cart.version += 1
        db.commit()
        return view_cart(db, user, profile, budget_override=budget_override)

    dish = db.query(Dish).filter(Dish.id == ci.dish_id).first()
    if not dish:
        raise CommerceError("Dish not found.", status_code=404, code="not_found")

    active_budget = effective_limit(profile, cart, budget_override)
    other_total = 0
    for item in db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.id != ci.id).all():
        d = db.query(Dish).filter(Dish.id == item.dish_id).first()
        if d:
            other_total += d.price * item.quantity

    proposed_total = other_total + (dish.price * quantity)
    if proposed_total > active_budget:
        log_guardrail_event(
            db,
            user.id,
            "budget_blocked",
            "warning",
            {"dish_id": dish.id, "quantity": quantity, "proposed_total": proposed_total, "budget": active_budget},
        )
        db.commit()
        raise CommerceError(
            f"Updating '{dish.name}' to {quantity} brings total to ₹{proposed_total}, exceeding budget ₹{active_budget}.",
            status_code=400,
            code="budget_exceeded",
        )

    ok, reason = validate_dish_for_profile(db, profile, dish, db.get(Restaurant, dish.restaurant_id))
    if not ok:
        raise CommerceError(reason, code="guardrail_violation")
    cart.spending_limit = active_budget
    rest = db.get(Restaurant, dish.restaurant_id)
    eta = calculate_eta_minutes(dish.prep_minutes, rest.lat, rest.lng, profile.lat, profile.lng, rest.city)
    conflict = extra_error(cart, dish, eta)
    if conflict:
        raise CommerceError(conflict, code="request_constraint")
    ci.quantity = quantity
    cart.version += 1
    db.commit()
    return view_cart(db, user, profile, budget_override=budget_override)


def clear_cart(db: Session, user: User, profile: UserProfile, budget_override: Optional[int] = None) -> CartOut:
    cart = get_or_create_cart(db, user.id)
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    cart.spending_limit = None
    cart.restrictions = None
    cart.version += 1
    db.commit()
    return view_cart(db, user, profile, budget_override=budget_override)


def preview_order(
    db: Session,
    user: User,
    profile: UserProfile,
    budget_override: Optional[int] = None,
) -> OrderPreviewOut:
    settings = get_settings()
    cart_state = view_cart(db, user, profile, budget_override=budget_override)
    if not cart_state.items:
        raise CommerceError("Your cart is empty.", status_code=400, code="empty_cart")
    if not cart_state.all_items_valid:
        raise CommerceError(
            "Cart failed safety or budget validation: " + "; ".join(cart_state.validation_errors),
            status_code=400,
            code="validation_failed",
        )

    hash_items = [(item.dish_id, item.quantity, item.unit_price) for item in cart_state.items]
    cart_hash = compute_cart_hash(
        hash_items,
        profile.diet,
        list(profile.allergens or []),
        cart_state.budget,
    )
    now = _utcnow()
    expires_at = now + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)
    requires_high_value = cart_state.total > settings.HIGH_VALUE_ORDER_THRESHOLD
    conf_id = f"CONF-{secrets.token_hex(8)}"

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user.id,
        cart_version=cart_state.cart_version,
        cart_hash=cart_hash,
        total_amount=cart_state.total,
        constraints_snapshot={
            "diet": profile.diet,
            "allergens": list(profile.allergens or []),
            "budget": cart_state.budget,
            "profile_limit": profile.default_budget, "delivery": [profile.city, profile.address, profile.lat, profile.lng],
        },
        requires_high_value_confirm=requires_high_value,
        high_value_confirmed=False,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    rules = get_or_create_cart(db, user.id).restrictions or {}
    safety_receipt = {
        "city": profile.city,
        "requested_diet": rules.get("diet"),
        "eta_limit": rules.get("eta"),
        "diet_checked": profile.diet,
        "allergens_checked": sorted(set(profile.allergens or []) | set(rules.get("avoid", []))),
        "budget_checked": cart_state.budget,
        "total_verified": cart_state.total,
        "restaurant_open_verified": True,
        "high_value_order": requires_high_value,
        "disclaimer": "Allergen data is based on the simulated dataset; not a medical guarantee.",
    }

    return OrderPreviewOut(
        confirmation_id=conf_id,
        cart_version=cart_state.cart_version,
        restaurant_id=cart_state.restaurant_id or "",
        restaurant_name=cart_state.restaurant_name or "",
        items=cart_state.items,
        total_amount=cart_state.total,
        budget=cart_state.budget,
        remaining_budget=cart_state.remaining_budget,
        eta_minutes=cart_state.eta_minutes or 20,
        requires_high_value_confirm=requires_high_value,
        high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
        expires_at=expires_at,
        safety_receipt=safety_receipt,
    )


def place_order(
    db: Session,
    user: User,
    profile: UserProfile,
    confirmation_id: str,
    high_value_confirm: bool = False,
) -> OrderOut:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError("confirmation_id is required.", status_code=400, code="missing_confirmation")

    conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == confirmation_id.strip()).first()
    if not conf:
        log_guardrail_event(db, user.id, "invalid_confirmation", "warning", {"redacted": True})
        db.commit()
        raise CommerceError("Invalid confirmation ID.", status_code=400, code="invalid_confirmation")

    if conf.user_id != user.id:
        log_guardrail_event(db, user.id, "cross_user_confirmation", "high", {"redacted": True})
        db.commit()
        raise CommerceError("Confirmation ID does not belong to the authenticated user.", status_code=403, code="forbidden")

    if conf.used_at is not None:
        log_guardrail_event(db, user.id, "reused_confirmation", "warning", {"redacted": True})
        db.commit()
        raise CommerceError("Confirmation ID has already been used.", status_code=409, code="reused_confirmation")

    now = _utcnow()
    if _ensure_aware(conf.expires_at) < now:
        log_guardrail_event(db, user.id, "expired_confirmation", "warning", {"redacted": True})
        db.commit()
        raise CommerceError("Confirmation ID has expired. Please preview your order again.", status_code=400, code="expired_confirmation")

    snapshot = conf.constraints_snapshot or {}
    if snapshot.get("profile_limit") != profile.default_budget or snapshot.get("delivery") != [profile.city, profile.address, profile.lat, profile.lng]:
        raise CommerceError("Profile changed. Preview again.",409,"stale_confirmation")
    snapshot_budget = int((conf.constraints_snapshot or {}).get("budget", profile.default_budget))
    cart_state = view_cart(db, user, profile, budget_override=snapshot_budget)
    if not cart_state.items:
        raise CommerceError("Cart is empty.", status_code=400, code="empty_cart")

    if cart_state.cart_version != conf.cart_version:
        log_guardrail_event(db, user.id, "stale_confirmation", "warning", {"redacted": True})
        db.commit()
        raise CommerceError("Cart was modified after preview. Please run preview_order again.", status_code=409, code="stale_confirmation")

    hash_items = [(item.dish_id, item.quantity, item.unit_price) for item in cart_state.items]
    current_hash = compute_cart_hash(
        hash_items,
        profile.diet,
        list(profile.allergens or []),
        snapshot_budget,
    )
    if current_hash != conf.cart_hash:
        log_guardrail_event(db, user.id, "constraints_changed_after_preview", "warning", {"redacted": True})
        db.commit()
        raise CommerceError("Profile constraints or cart changed after preview. Please run preview_order again.", status_code=409, code="stale_confirmation")

    if not cart_state.all_items_valid:
        raise CommerceError(
            "Order failed revalidation: " + "; ".join(cart_state.validation_errors),
            status_code=400,
            code="validation_failed",
        )

    if conf.requires_high_value_confirm and (not high_value_confirm or not snapshot.get("warned")):
        if not high_value_confirm:
            conf.constraints_snapshot = {**snapshot, "warned": True}
        log_guardrail_event(
            db,
            user.id,
            "high_value_confirmation_required",
            "warning",
            {"total": cart_state.total},
        )
        db.commit()
        raise CommerceError(
            f"Order total ₹{cart_state.total} exceeds ₹{get_settings().HIGH_VALUE_ORDER_THRESHOLD}. "
            "Explicit second confirmation (high_value_confirm=True) is required.",
            status_code=400,
            code="high_value_confirmation_required",
        )

    # Atomic consumption + order creation
    claimed = db.query(Cart).filter_by(user_id=user.id, version=conf.cart_version).update(
        {Cart.version: Cart.version + 1}, synchronize_session=False)
    if claimed != 1:
        db.rollback()
        raise CommerceError("Cart already processed or modified",409,"stale_confirmation")
    conf.used_at = now
    conf.high_value_confirmed = bool(high_value_confirm)

    order_id = f"ORD-{secrets.token_hex(6).upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=cart_state.restaurant_id or "",
        confirmation_id=conf.id,
        status="PLACED",
        total_amount=cart_state.total,
        eta_minutes=cart_state.eta_minutes or 20,
        delivery_address=profile.address or f"{profile.city} Central",
        delivery_city=profile.city,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for item in cart_state.items:
        db.add(
            OrderItem(
                order_id=order_id,
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                unit_price=item.unit_price,
                quantity=item.quantity,
            )
        )

    db.add(
        OrderStatusHistory(
            order_id=order_id,
            status="PLACED",
            note=STATUS_NOTES["PLACED"],
            timestamp=now,
        )
    )

    cart = get_or_create_cart(db, user.id)
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    db.expire(cart)
    cart.spending_limit = None
    cart.restrictions = None

    db.commit()
    db.refresh(order)
    return _order_to_out(db, order)


def _order_to_out(db: Session, order: Order) -> OrderOut:
    rest = db.query(Restaurant).filter(Restaurant.id == order.restaurant_id).first()
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    history = (
        db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.timestamp.asc())
        .all()
    )
    return OrderOut(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest.name if rest else order.restaurant_id,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        created_at=_ensure_aware(order.created_at),
        updated_at=_ensure_aware(order.updated_at),
        items=[
            OrderItemOut(
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                unit_price=i.unit_price,
                quantity=i.quantity,
                line_total=i.unit_price * i.quantity,
            )
            for i in items
        ],
        status_history=[
            OrderStatusEventOut(
                status=h.status,
                note=h.note,
                timestamp=_ensure_aware(h.timestamp),
            )
            for h in history
        ],
    )


def list_orders(db: Session, user: User) -> List[OrderOut]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    out = []
    for o in orders:
        o = advance_order_status_if_due(db, o)
        out.append(_order_to_out(db, o))
    return out


def track_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404, code="not_found")
    if order.user_id != user.id:
        log_guardrail_event(db, user.id, "unauthorized_order_access", "high", {"order_id": order_id})
        db.commit()
        raise CommerceError("You are not authorized to access this order.", status_code=403, code="forbidden")

    order = advance_order_status_if_due(db, order)
    return _order_to_out(db, order)


def cancel_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404, code="not_found")
    if order.user_id != user.id:
        log_guardrail_event(db, user.id, "unauthorized_order_cancel", "high", {"order_id": order_id})
        db.commit()
        raise CommerceError("You are not authorized to cancel this order.", status_code=403, code="forbidden")

    order = advance_order_status_if_due(db, order)
    if order.status not in CANCELLABLE_STATUSES:
        raise CommerceError(
            f"Order '{order_id}' cannot be cancelled because its status is '{order.status}'.",
            status_code=400,
            code="invalid_cancellation",
        )

    now = _utcnow()
    order.status = "CANCELLED"
    order.updated_at = now
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status="CANCELLED",
            note=STATUS_NOTES["CANCELLED"],
            timestamp=now,
        )
    )
    db.commit()
    db.refresh(order)
    return _order_to_out(db, order)


def swap_cart_item(db: Session, user: User, profile: UserProfile, item_id: int,
                   dish_id: str, cart_version: int) -> CartOut:
    """Replace a single line, keeping the quantity and all order constraints."""
    from sqlalchemy.orm.exc import StaleDataError
    from sqlalchemy.exc import IntegrityError

    cart = get_or_create_cart(db, user.id)
    if cart.version != cart_version:
        raise CommerceError("Cart changed. Refresh before swapping.", 409, "stale_cart")
    item = db.query(CartItem).filter_by(cart_id=cart.id, id=item_id).first()
    candidate = db.get(Dish, dish_id)
    if item is None or candidate is None:
        raise CommerceError("Cart item or dish unavailable.", 404, "not_found")
    if candidate.restaurant_id != item.dish.restaurant_id:
        raise CommerceError("Choose a dish from the same restaurant.", 400, "mixed_restaurant_cart")
    if any(line.dish_id == dish_id for line in cart.items):
        raise CommerceError("Dish already in cart.", 409, "duplicate_dish")
    try:
        item.dish_id = dish_id
        cart.version += 1
        db.flush()
        result = view_cart(db, user, profile)
        if not result.all_items_valid:
            raise CommerceError(" ".join(result.validation_errors), 400, "invalid_swap")
        db.commit()
        return result
    except CommerceError:
        db.rollback()
        raise
    except (StaleDataError, IntegrityError) as exc:
        db.rollback()
        raise CommerceError("Cart changed. Please refresh.", 409, "stale_cart") from exc
