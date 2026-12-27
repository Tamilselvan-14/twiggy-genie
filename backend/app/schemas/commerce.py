from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: int
    compatible_dish_count: int = 0
    min_dish_price: Optional[int] = None


class DishSummary(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: Optional[str] = None
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    is_compatible: bool = True
    rejection_reason: Optional[str] = None
    safety_note: str = "Allergen info is based on the simulated dataset; not a medical guarantee."


class CartItemOut(BaseModel):
    id: int
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    unit_price: int
    quantity: int
    line_total: int


class CartOut(BaseModel):
    cart_version: int
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    items: List[CartItemOut]
    subtotal: int
    total: int
    budget: int
    remaining_budget: int
    eta_minutes: Optional[int] = None
    all_items_valid: bool = True
    validation_errors: List[str] = Field(default_factory=list)


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)


class OrderPreviewOut(BaseModel):
    confirmation_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: List[CartItemOut]
    total_amount: int
    budget: int
    remaining_budget: int
    eta_minutes: int
    requires_high_value_confirm: bool
    high_value_threshold: int
    expires_at: datetime
    safety_receipt: dict


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirm: bool = False


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderStatusEventOut(BaseModel):
    status: str
    note: str
    timestamp: datetime


class OrderOut(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total_amount: int
    eta_minutes: int
    delivery_address: str
    delivery_city: str
    created_at: datetime
    updated_at: datetime
    items: List[OrderItemOut]
    status_history: List[OrderStatusEventOut]


class SwapRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    cart_version: int = Field(ge=1)
