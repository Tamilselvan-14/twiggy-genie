from mcp_server.schemas import SearchResult, MenuResult, CartResult, PreviewResult, OrderResult
from typing import Any, Dict, Optional
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from backend.app.database.session import SessionLocal
from backend.app.services import commerce
from mcp_server.authentication import MCPAuthError, authenticate_bearer_header, bearer_token_ctx

mcp_server = MCPServer(
    name="Twiggy Genie",
    title="Twiggy Genie MCP Commerce Server",
    description=(
        "Authenticated remote MCP server for Twiggy Genie food discovery, "
        "guardrail-enforced cart management, order preview/placement, and live tracking."
    ),
    version="1.0.0",
)


def _get_auth_context(ctx: Context):
    auth_header = bearer_token_ctx.get()
    if not auth_header:
        try:
            headers = ctx.headers or {}
            auth_header = headers.get("authorization") or headers.get("Authorization")
        except Exception:
            auth_header = None
    db = SessionLocal()
    try:
        user, profile = authenticate_bearer_header(auth_header, db)
        return db, user, profile
    except MCPAuthError as exc:
        db.close()
        raise ValueError(f"Unauthorized: {exc}")


@mcp_server.tool(
    name="search_restaurants",
    description=(
        "Search restaurants in a city with optional cuisine, query, rating, max_price, "
        "spice_min/spice_max, and max_eta filters. Automatically enforces the authenticated "
        "user's diet and allergen guardrails."
    ),
)
def search_restaurants(
    ctx: Context,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price: Optional[int] = None,
    max_eta: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    limit: int = 15,
) -> SearchResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        results = commerce.search_restaurants(
            db=db,
            profile=profile,
            city=city,
            cuisine=cuisine,
            query=query,
            min_rating=min_rating,
            is_open_only=True,
            max_price=commerce.effective_limit(profile, commerce.get_or_create_cart(db, user.id), max_price),
            max_eta=max_eta,
            spice_min=spice_min,
            spice_max=spice_max,
            respect_profile=True,
            limit=max(1, min(limit, 50)),
        )
        return {
            "ok": True,
            "count": len(results),
            "city": city or profile.city,
            "diet_applied": profile.diet,
            "allergens_excluded": list(profile.allergens or []),
            "restaurants": [r.model_dump(mode="json") for r in results],
        }
    finally:
        db.close()


@mcp_server.tool(
    name="get_menu",
    description=(
        "Get the menu for a specific restaurant ID (e.g. R001). Filters out dishes that "
        "violate the authenticated user's diet or allergen restrictions by default."
    ),
)
def get_menu(
    ctx: Context,
    restaurant_id: str,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
    spice_max: Optional[int] = None,
    query: Optional[str] = None,
) -> MenuResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        rest, dishes = commerce.get_menu(
            db=db,
            profile=profile,
            restaurant_id=restaurant_id,
            include_incompatible=False,
            max_price=commerce.effective_limit(profile, commerce.get_or_create_cart(db, user.id), max_price),
            spice_min=spice_min,
            spice_max=spice_max,
            query=query,
        )
        return {
            "ok": True,
            "restaurant": rest.model_dump(mode="json"),
            "dish_count": len(dishes),
            "dishes": [d.model_dump(mode="json") for d in dishes],
        }
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="add_to_cart",
    description=(
        "Add a dish (e.g. D0001) with quantity to the authenticated user's cart. "
        "Enforces diet, allergen, closed-restaurant, and budget guardrails."
    ),
)
def add_to_cart(
    ctx: Context,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    budget_override: Optional[int] = None,
) -> CartResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        cart = commerce.add_to_cart(
            db=db,
            user=user,
            profile=profile,
            dish_id=dish_id,
            quantity=quantity,
            replace_cart=replace_cart,
            budget_override=budget_override,
        )
        return {"ok": True, "cart": cart.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="view_cart",
    description="View the authenticated user's current cart, item totals, ETA, and remaining budget.",
)
def view_cart(
    ctx: Context,
    budget_override: Optional[int] = None,
) -> CartResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        cart = commerce.view_cart(db=db, user=user, profile=profile, budget_override=budget_override)
        return {"ok": True, "cart": cart.model_dump(mode="json")}
    finally:
        db.close()


@mcp_server.tool(
    name="update_cart_item",
    description="Update quantity of a dish in the cart (set quantity=0 to remove it).",
)
def update_cart_item(
    ctx: Context,
    dish_id: str,
    quantity: int,
    budget_override: Optional[int] = None,
) -> CartResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        cart = commerce.update_cart_item(
            db=db,
            user=user,
            profile=profile,
            dish_or_item_id=dish_id,
            quantity=quantity,
            budget_override=budget_override,
        )
        return {"ok": True, "cart": cart.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="preview_order",
    description=(
        "Validate the cart and generate a single-use, expiring confirmation_id required by place_order. "
        "Also checks if high-value (> ₹2,000) second confirmation is required."
    ),
)
def preview_order(
    ctx: Context,
    budget_override: Optional[int] = None,
) -> PreviewResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        preview = commerce.preview_order(
            db=db, user=user, profile=profile, budget_override=budget_override
        )
        return {"ok": True, "preview": preview.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="place_order",
    description=(
        "After user approval send the preview confirmation_id. For high value first call with false, then ask again before retrying with true. "
        "For orders above ₹2,000, high_value_confirm=True must be explicitly passed."
    ),
)
def place_order(
    ctx: Context,
    confirmation_id: str,
    high_value_confirm: bool = False,
) -> OrderResult:
    db, user, profile = _get_auth_context(ctx)
    try:
        order = commerce.place_order(
            db=db,
            user=user,
            profile=profile,
            confirmation_id=confirmation_id,
            high_value_confirm=high_value_confirm,
        )
        return {"ok": True, "order": order.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="track_order",
    description="Track the live simulated status and history of an order belonging to the authenticated user.",
)
def track_order(ctx: Context, order_id: str) -> OrderResult:
    db, user, _ = _get_auth_context(ctx)
    try:
        order = commerce.track_order(db=db, user=user, order_id=order_id)
        return {"ok": True, "order": order.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


@mcp_server.tool(
    name="cancel_order",
    description="Cancel an eligible order (PLACED or ACCEPTED) belonging to the authenticated user.",
)
def cancel_order(ctx: Context, order_id: str) -> OrderResult:
    db, user, _ = _get_auth_context(ctx)
    try:
        order = commerce.cancel_order(db=db, user=user, order_id=order_id)
        return {"ok": True, "order": order.model_dump(mode="json")}
    except commerce.CommerceError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message}
    finally:
        db.close()


def create_mcp_asgi_app():
    return mcp_server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
