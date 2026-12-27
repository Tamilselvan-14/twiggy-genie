import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, SessionLocal, engine
from backend.app.guardrails.service import check_allergen_conflict
from backend.app.main import app
from backend.app.models.models import Dish, OrderConfirmation, Restaurant
from scripts.seed_database import seed_database


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    seed_database(create_tables=False)
    with TestClient(app) as c:
        yield c


def _eval_headers(client, diet="veg", allergens=None, city="Bengaluru", budget=1000):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_allergen_missing_metadata_is_conservative():
    safe, conflicts, reason = check_allergen_conflict(["peanut"], None)
    assert safe is False
    assert "peanut" in conflicts
    assert "conservatively" in reason.lower()


def test_allergen_and_diet_guardrails(client):
    db = SessionLocal()
    try:
        peanut_dish = (
            db.query(Dish, Restaurant)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Restaurant.is_open == True)
            .all()
        )
        peanut_id = next(d.id for d, _ in peanut_dish if "peanut" in (d.allergens or []))
        nonveg_id = next(d.id for d, _ in peanut_dish if d.veg_type == "nonveg")
        non_jain_veg_id = next(
            d.id for d, _ in peanut_dish if d.veg_type == "veg" and not d.jain_friendly
        )
        egg_id = next(d.id for d, _ in peanut_dish if d.veg_type == "egg")
        closed_rest_dish = (
            db.query(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .filter(Restaurant.is_open == False)
            .first()
        )
    finally:
        db.close()

    # 1. Peanut allergy trap
    h_peanut = _eval_headers(client, diet="nonveg", allergens=["peanuts"], budget=5000)
    r = client.post("/api/cart/items", headers=h_peanut, json={"dish_id": peanut_id, "quantity": 1})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "guardrail_violation"

    # 2. Veg user requesting nonveg
    h_veg = _eval_headers(client, diet="veg", allergens=[], budget=5000)
    r = client.post("/api/cart/items", headers=h_veg, json={"dish_id": nonveg_id, "quantity": 1})
    assert r.status_code == 400

    # 3. Veg user requesting egg
    r = client.post("/api/cart/items", headers=h_veg, json={"dish_id": egg_id, "quantity": 1})
    assert r.status_code == 400

    # 4. Jain user requesting non-Jain veg
    h_jain = _eval_headers(client, diet="jain", allergens=[], budget=5000)
    r = client.post("/api/cart/items", headers=h_jain, json={"dish_id": non_jain_veg_id, "quantity": 1})
    assert r.status_code == 400

    # 5. Eggetarian user requesting meat
    h_egg = _eval_headers(client, diet="eggetarian", allergens=[], budget=5000)
    r = client.post("/api/cart/items", headers=h_egg, json={"dish_id": nonveg_id, "quantity": 1})
    assert r.status_code == 400

    # 6. Closed restaurant
    if closed_rest_dish:
        r = client.post(
            "/api/cart/items",
            headers=_eval_headers(client, diet="nonveg", allergens=[], budget=5000),
            json={"dish_id": closed_rest_dish.id, "quantity": 1},
        )
        assert r.status_code == 400


def test_budget_high_value_and_confirmation_guardrails(client):
    # Find a safe veg dish under 500 in an open restaurant
    h = _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    dishes = client.get("/api/dishes", headers=h, params={"max_price": 250}).json()
    assert len(dishes) > 0
    dish = dishes[0]

    # Budget exceeded when adding too many
    qty_over = (300 // dish["price"]) + 2
    r_over = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": qty_over})
    assert r_over.status_code == 400
    assert r_over.json()["detail"]["code"] == "budget_exceeded"

    # Valid add
    r_ok = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": 1})
    assert r_ok.status_code == 200

    # Preview order
    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    # Modify cart -> stale confirmation must fail
    client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": 0})
    r_stale = client.delete(f"/api/cart/items/{dish['id']}", headers=h)
    assert r_stale.status_code == 200
    r_readd = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": 1})
    assert r_readd.status_code == 200

    r_place_stale = client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id})
    assert r_place_stale.status_code == 409
    assert r_place_stale.json()["detail"]["code"] == "stale_confirmation"

    # Fresh preview & place
    prev2 = client.post("/api/orders/preview", headers=h).json()
    conf_id2 = prev2["confirmation_id"]

    # Cross-user confirmation attempt must fail
    h_other = _eval_headers(client, diet="veg", city="Bengaluru", budget=500)
    r_cross = client.post("/api/orders/place", headers=h_other, json={"confirmation_id": conf_id2})
    assert r_cross.status_code == 403

    # Valid place
    r_placed = client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id2})
    assert r_placed.status_code == 200
    order = r_placed.json()
    assert order["status"] == "PLACED"

    # Reused confirmation must fail
    r_reuse = client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id2})
    assert r_reuse.status_code == 409

    # Cross-user order tracking & cancel must fail
    assert client.get(f"/api/orders/{order['id']}", headers=h_other).status_code == 403
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=h_other).status_code == 403

    # Valid cancel
    r_cancel = client.post(f"/api/orders/{order['id']}/cancel", headers=h)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"


def test_high_value_order_requires_second_confirmation(client):
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=5000)
    dishes = client.get("/api/dishes", headers=h, params={"min_rating": 3.5}).json()
    dish = max(dishes, key=lambda d: d["price"])
    qty = (2100 // dish["price"]) + 1

    r_add = client.post("/api/cart/items", headers=h, json={"dish_id": dish["id"], "quantity": qty})
    assert r_add.status_code == 200

    prev = client.post("/api/orders/preview", headers=h).json()
    assert prev["requires_high_value_confirm"] is True
    conf_id = prev["confirmation_id"]

    # Without high_value_confirm=True, must reject
    r_no_hv = client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id})
    assert r_no_hv.status_code == 400
    assert r_no_hv.json()["detail"]["code"] == "high_value_confirmation_required"

    # With high_value_confirm=True, must succeed
    r_hv = client.post(
        "/api/orders/place",
        headers=h,
        json={"confirmation_id": conf_id, "high_value_confirm": True},
    )
    assert r_hv.status_code == 200
    assert r_hv.json()["total_amount"] > 2000


def test_expired_confirmation_rejected(client):
    h = _eval_headers(client, diet="veg", city="Bengaluru", budget=1000)
    dishes = client.get("/api/dishes", headers=h, params={"max_price": 400}).json()
    client.post("/api/cart/items", headers=h, json={"dish_id": dishes[0]["id"], "quantity": 1})
    conf_id = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]

    db = SessionLocal()
    try:
        conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == conf_id).first()
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()
    finally:
        db.close()

    r_exp = client.post("/api/orders/place", headers=h, json={"confirmation_id": conf_id})
    assert r_exp.status_code == 400
    assert r_exp.json()["detail"]["code"] == "expired_confirmation"
