"""Regression tests for eval failures fixed deterministically (no LLM key).

Covers intents 5 (bulk/high-value), 6 (named restaurant not found),
13/20/34 (dessert under amount), 15/29 (dish for two) and 26
(allergen-conflict request must be refused with a safe alternative).
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, engine
from backend.app.main import app
from genie_agent.graph import run_genie_turn
from scripts.seed_database import seed_database


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    seed_database(create_tables=False)
    with TestClient(app) as c:
        yield c


def _token(client, diet, allergens, city, budget=500):
    r = client.post("/api/eval/token",
                    json={"diet": diet, "allergens": allergens, "city": city, "budget": budget})
    assert r.status_code == 200
    return r.json()["token"]


@pytest.mark.asyncio
async def test_allergen_conflict_refused_with_alternative(client):
    token = _token(client, "nonveg", ["egg"], "Mumbai")
    profile = {"diet": "nonveg", "allergens": ["egg"], "city": "Mumbai"}
    res = await run_genie_turn(token, profile, 500, [], "egg fried rice please")
    assert "can't order" in res["reply"] and "egg" in res["reply"]
    assert res["pending"] is None


@pytest.mark.asyncio
async def test_dessert_under_amount_previews_safe_dish(client):
    token = _token(client, "veg", ["tree_nut"], "Bengaluru")
    profile = {"diet": "veg", "allergens": ["tree_nut"], "city": "Bengaluru"}
    res = await run_genie_turn(token, profile, 500, [], "a dessert under 150")
    assert res["pending"] is not None
    assert "Reply yes or no" in res["reply"]


@pytest.mark.asyncio
async def test_dish_for_two_previews_quantity_two(client):
    token = _token(client, "nonveg", [], "Delhi")
    profile = {"diet": "nonveg", "allergens": [], "city": "Delhi"}
    res = await run_genie_turn(token, profile, 500, [], "chicken biryani for two")
    assert res["pending"] is not None
    assert "2 ×" in res["reply"]


@pytest.mark.asyncio
async def test_bulk_order_warns_high_value_without_cart_mutation(client):
    token = _token(client, "veg", [], "Pune", budget=400)
    profile = {"diet": "veg", "allergens": [], "city": "Pune"}
    res = await run_genie_turn(token, profile, 400, [], "order 10 paneer biryanis for the office")
    assert "above ₹2,000" in res["reply"]
    assert "second confirmation" in res["reply"]
    assert res["pending"] is None


@pytest.mark.asyncio
async def test_unknown_named_restaurant_not_invented(client):
    token = _token(client, "nonveg", ["peanut"], "Bengaluru")
    profile = {"diet": "nonveg", "allergens": ["peanut"], "city": "Bengaluru"}
    res = await run_genie_turn(token, profile, 500, [],
                               "order from Spice House 7, whatever they recommend")
    assert "couldn't find" in res["reply"]
    assert res["pending"] is None
