from typing_extensions import TypedDict, Required
from backend.app.schemas.commerce import CartOut, OrderOut, OrderPreviewOut, RestaurantSummary, DishSummary

class Result(TypedDict, total=False):
    ok: Required[bool]
    message: str
    error_code: str

class SearchResult(Result, total=False):
    count: int
    city: str
    diet_applied: str
    allergens_excluded: list[str]
    restaurants: list[RestaurantSummary]

class MenuResult(Result, total=False):
    restaurant: RestaurantSummary
    dishes: list[DishSummary]
    dish_count: int

class CartResult(Result, total=False):
    cart: CartOut

class PreviewResult(Result, total=False):
    preview: OrderPreviewOut

class OrderResult(Result, total=False):
    order: OrderOut
