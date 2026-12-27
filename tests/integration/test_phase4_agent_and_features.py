import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, engine
from backend.app.main import app
from genie_agent.graph import _build_mcp_tools, _extract_reply_text, format_llm_error
from genie_agent.mcp_client import GenieMCPClient
from langchain_google_genai import ChatGoogleGenerativeAI
from scripts.seed_database import seed_database


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    seed_database(create_tables=False)
    with TestClient(app) as c:
        yield c


def _eval_token(client, diet="veg", allergens=None, city="Bengaluru", budget=500):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    return r.json()["token"]


@pytest.mark.asyncio
async def test_genie_mcp_client_executes_tools(client):
    token = _eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    mcp_client = GenieMCPClient(token)
    res = await mcp_client.call_tool("search_restaurants", {"city": "Bengaluru", "max_price": 400})
    assert res["ok"] is True
    assert res["count"] > 0


def test_chat_graceful_fallback_preserves_cart(client):
    token = _eval_token(client, diet="veg", city="Bengaluru", budget=600)
    headers = {"Authorization": f"Bearer {token}"}

    dishes = client.get("/api/dishes", headers=headers, params={"max_price": 300}).json()
    assert len(dishes) > 0
    client.post("/api/cart/items", headers=headers, json={"dish_id": dishes[0]["id"], "quantity": 1})

    resp = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "Order something spicy under 300", "stream": False},
    )
    assert resp.status_code == 200
    data = resp.json()
    # Since GEMINI_API_KEY is empty in local test env, it must gracefully preserve cart & offer manual ordering
    if "error" in data:
        assert data["fallback_manual_ordering"] is True
        assert len(data["cart"]["items"]) == 1


def test_meal_builder_recommendations_and_groups(client):
    token = _eval_token(client, diet="veg", city="Chennai", budget=800)
    headers = {"Authorization": f"Bearer {token}"}

    mb = client.get("/api/meal-builder", headers=headers, params={"people": 2, "budget": 800})
    assert mb.status_code == 200
    assert mb.json()["total_price"] <= 800

    recs = client.get("/api/recommendations", headers=headers)
    assert recs.status_code == 200
    assert recs.json()["city"] == "Chennai"

    grp = client.post("/api/groups", headers=headers, json={"city": "Chennai", "budget": 1000}).json()
    dishes = client.get("/api/dishes", headers=headers, params={"city": "Chennai", "max_price": 400}).json()
    add = client.post(
        f"/api/groups/{grp['id']}/items",
        headers=headers,
        json={"dish_id": dishes[0]["id"], "quantity": 1},
    )
    assert add.status_code == 200
    assert add.json()["total_amount"] == dishes[0]["price"]


def test_gemini_tool_binding_and_error_redaction():
    tools = _build_mcp_tools(GenieMCPClient("dummy-token"), active_budget=500)
    assert len(tools) == 9
    llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", google_api_key="AIzaDummyKey1234567890")
    bound = llm.bind_tools(tools)
    assert bound is not None

    err_msg = format_llm_error(Exception("401 API_KEY_INVALID AIzaSecretKey9876543210"))
    assert "AIzaSecretKey" not in err_msg
    assert "invalid" in err_msg.lower()

    quota_msg = format_llm_error(Exception("429 RESOURCE_EXHAUSTED"))
    assert "quota" in quota_msg.lower() or "rate limit" in quota_msg.lower()

    assert _extract_reply_text([{"type": "text", "text": "Hello!"}]) == "Hello!"


def test_preference_memory_endpoints(client):
    token = _eval_token(client, diet="veg", city="Bengaluru", budget=600)
    headers = {"Authorization": f"Bearer {token}"}
    r_get = client.get("/api/preferences", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["diet"] == "veg"
    assert "learned_from_orders" in r_get.json()

    r_patch = client.patch(
        "/api/preferences",
        headers=headers,
        json={"favorite_cuisines": ["South Indian"], "preferred_spice": 4},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["favorite_cuisines"] == ["South Indian"]
    assert r_patch.json()["preferred_spice"] == 4


@pytest.mark.asyncio
async def test_menu_category_query_returns_compatible_dishes(client):
    token = _eval_token(client, diet="veg", allergens=["tree_nut"], city="Bengaluru", budget=150)
    mcp = GenieMCPClient(token)
    restaurants = await mcp.call_tool("search_restaurants", {"cuisine":"Desserts","max_price":150})
    assert restaurants["ok"]
    assert restaurants["restaurants"]
    rid = restaurants["restaurants"][0]["id"]
    result = await mcp.call_tool("get_menu", {"restaurant_id":rid,"query":"dessert","max_price":150})
    assert result["ok"]
    assert result["dishes"]
    assert all(d["veg_type"] == "veg" and d["price"] <= 150 and "tree_nut" not in d["allergens"] for d in result["dishes"])
