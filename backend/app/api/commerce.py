import asyncio
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user, get_user_from_token
from backend.app.database.session import SessionLocal, get_db
from backend.app.models.models import GuardrailEvent, User, UserProfile
from backend.app.schemas.commerce import (
    AddToCartRequest,
    SwapRequest,
    CartOut,
    DishSummary,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderRequest,
    RestaurantSummary,
    UpdateCartItemRequest,
)
from backend.app.services import commerce

router = APIRouter(tags=["commerce"])


def _get_profile(db: Session, user: User) -> UserProfile:
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found.")
    return profile


def _handle_commerce_error(exc: commerce.CommerceError):
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("/api/restaurants", response_model=List[RestaurantSummary])
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    is_open_only: bool = True,
    max_price: Optional[int] = Query(default=None, ge=1),
    max_eta: Optional[int] = Query(default=None, ge=1),
    spice_min: Optional[int] = Query(default=None, ge=0, le=5),
    spice_max: Optional[int] = Query(default=None, ge=0, le=5),
    respect_profile: bool = True,
    limit: int = Query(default=20, ge=1, le=120),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    return commerce.search_restaurants(
        db=db,
        profile=profile,
        city=city,
        cuisine=cuisine,
        query=query,
        min_rating=min_rating,
        is_open_only=is_open_only,
        max_price=max_price,
        max_eta=max_eta,
        spice_min=spice_min,
        spice_max=spice_max,
        respect_profile=respect_profile,
        limit=limit,
        offset=offset,
    )


@router.get("/api/restaurants/{restaurant_id}/menu")
def get_restaurant_menu(
    restaurant_id: str,
    include_incompatible: bool = False,
    max_price: Optional[int] = Query(default=None, ge=1),
    spice_min: Optional[int] = Query(default=None, ge=0, le=5),
    spice_max: Optional[int] = Query(default=None, ge=0, le=5),
    query: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        rest, dishes = commerce.get_menu(
            db=db,
            profile=profile,
            restaurant_id=restaurant_id,
            include_incompatible=include_incompatible,
            max_price=max_price,
            spice_min=spice_min,
            spice_max=spice_max,
            query=query,
        )
        return {"restaurant": rest, "dishes": dishes}
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.get("/api/dishes", response_model=List[DishSummary])
def list_dishes(
    city: Optional[str] = None,
    query: Optional[str] = None,
    max_price: Optional[int] = Query(default=None, ge=1),
    max_eta: Optional[int] = Query(default=None, ge=1),
    spice_min: Optional[int] = Query(default=None, ge=0, le=5),
    spice_max: Optional[int] = Query(default=None, ge=0, le=5),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    return commerce.search_dishes(
        db=db,
        profile=profile,
        city=city,
        query=query,
        max_price=max_price,
        max_eta=max_eta,
        spice_min=spice_min,
        spice_max=spice_max,
        min_rating=min_rating,
        limit=limit,
    )


@router.get("/api/cart", response_model=CartOut)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    return commerce.view_cart(db, current_user, profile)


@router.post("/api/cart/items", response_model=CartOut)
def add_cart_item(
    req: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        return commerce.add_to_cart(
            db, current_user, profile, req.dish_id, req.quantity, req.replace_cart
        )
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.patch("/api/cart/items/{item_id}", response_model=CartOut)
def patch_cart_item(
    item_id: str,
    req: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        return commerce.update_cart_item(db, current_user, profile, item_id, req.quantity)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.delete("/api/cart/items/{item_id}", response_model=CartOut)
def delete_cart_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        return commerce.update_cart_item(db, current_user, profile, item_id, 0)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.delete("/api/cart", response_model=CartOut)
def delete_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    return commerce.clear_cart(db, current_user, profile)


@router.post("/api/orders/preview", response_model=OrderPreviewOut)
def preview_user_order(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        return commerce.preview_order(db, current_user, profile)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/api/orders/place", response_model=OrderOut)
def place_user_order(
    req: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_profile(db, current_user)
    try:
        return commerce.place_order(
            db, current_user, profile, req.confirmation_id, req.high_value_confirm
        )
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.get("/api/orders", response_model=List[OrderOut])
def list_user_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.list_orders(db, current_user)


@router.get("/api/orders/{order_id}", response_model=OrderOut)
def get_user_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.track_order(db, current_user, order_id)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_user_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.cancel_order(db, current_user, order_id)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)


@router.get("/api/orders/{order_id}/events")
async def stream_order_events(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """SSE endpoint for live simulated order status tracking."""
    # Initial ownership check
    try:
        initial = commerce.track_order(db, user, order_id)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)

    async def event_generator():
        last_status = None
        while True:
            session = SessionLocal()
            try:
                order_out = commerce.track_order(session, user, order_id)
                if order_out.status != last_status:
                    last_status = order_out.status
                    payload = order_out.model_dump(mode="json")
                    yield f"event: status\ndata: {json.dumps(payload)}\n\n"
                if order_out.status in ("DELIVERED", "CANCELLED"):
                    break
            finally:
                session.close()
            await asyncio.sleep(3)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/api/security/events")
def get_security_events(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(GuardrailEvent)
    if not current_user.is_admin:
        q = q.filter(GuardrailEvent.user_id == current_user.id)
    events = q.order_by(GuardrailEvent.created_at.desc()).limit(limit).all()
    return [
        {
            "id": e.id,
            "event_type": e.event_type,
            "severity": e.severity,
            "details": e.details,
            "created_at": e.created_at,
        }
        for e in events
    ]


@router.post("/api/cart/items/{item_id}/swap", response_model=CartOut)
def swap_cart_item(item_id: int, req: SwapRequest, current_user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    try:
        return commerce.swap_cart_item(db, current_user, _get_profile(db, current_user),
                                       item_id, req.dish_id, req.cart_version)
    except commerce.CommerceError as exc:
        _handle_commerce_error(exc)
