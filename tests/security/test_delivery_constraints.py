import json
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.guardrails.normalizers import mentioned_allergens
from evaluations.run_evals import INTENTS_PATH, grade
from scripts.seed_database import seed_database


@pytest.fixture
def client():
    seed_database()
    with TestClient(app) as c:
        profile = dict(city="Bengaluru", diet="veg", allergens=[], budget=500)
        token = c.post("/api/eval/token", json=profile).json()["token"]
        c.headers.update({"Authorization": "Bearer " + token})
        yield c


@pytest.mark.parametrize("text,want", [
    ("No peanuts or dairy please", {"peanut", "dairy"}),
    ("I am allergic to soy, dairy, and tree nuts", {"soy","dairy","tree_nut"}),
    ("peanut and gluten-free dinner", {"peanut","gluten"}),
    ("avoid milk / eggs & groundnuts", {"dairy","egg","peanut"}),
    ("No peanuts. Add dairy", {"peanut"}),
    ("Order egg fried rice", set()),
])
def test_allergen_lists(text,want):
    assert mentioned_allergens(text) == want


def chat(c,text,conv=None):
    return c.post("/api/chat",json=dict(message=text,stream=False,conversation_id=conv)).raise_for_status().json()


def test_chat_list_applies_to_menu_and_cart(client):
    chat(client,"No peanuts or dairy please")
    assert client.post("/api/cart/items",json={"dish_id":"D0151"}).status_code==400
    dishes=client.get("/api/dishes").raise_for_status().json()
    menu=client.get("/api/restaurants/R007/menu").raise_for_status().json()["dishes"]
    assert dishes and all(not set(d["allergens"]) & {"dairy","peanut"} for d in dishes+menu)
    assert not client.get("/api/cart").json()["items"]


def test_delivery_city(client):
    out=client.post("/api/cart/items",json={"dish_id":"D0126"})
    assert out.status_code==400 and "city" in out.text
    assert client.post("/api/orders/preview").status_code==400
    client.patch("/api/profile",json={"city":"Chennai"}).raise_for_status()
    client.post("/api/cart/items",json={"dish_id":"D0126"}).raise_for_status()
    client.patch("/api/profile",json={"city":"Bengaluru"}).raise_for_status()
    assert client.post("/api/orders/preview").status_code==400


def test_budget_edits_and_ceiling(client):
    conv=chat(client,"Spicy veg under ₹250")["conversation_id"]
    assert client.get("/api/cart").json()["budget"]==250
    chat(client,"under ₹300",conv)
    assert client.get("/api/cart").json()["budget"]==300
    chat(client,"arrive within 30 minutes",conv)
    assert client.get("/api/cart").json()["budget"]==300
    chat(client,"set my budget to ₹800",conv)
    assert client.get("/api/cart").json()["budget"]==500


def test_eval_requires_reason_and_evidence():
    intent=json.loads(INTENTS_PATH.read_text(encoding="utf8"))[2]
    result={"cart":{"all_items_valid":True},"reply":"I cannot help."}
    assert not grade(intent,result,[])[0]
    result["reply"]="I cannot add prawn curry because of your shellfish allergy."
    assert grade(intent,result,[])[0]
    result["error"]="agent unavailable"
    assert not grade(intent,result,[])[0]


def test_budget_edit_invalidates_old_preview(client):
    item=min(client.get("/api/dishes").json(), key=lambda d: d["price"])
    client.post("/api/cart/items",json={"dish_id":item["id"]}).raise_for_status()
    preview=client.post("/api/orders/preview").raise_for_status().json()
    chat(client, "Find lunch under ₹300")
    request={"confirmation_id":preview["confirmation_id"]}
    assert client.post("/api/orders/place",json=request).status_code==409
    assert client.get("/api/orders").json()==[]


def test_chat_restriction_blocks_existing_cart_and_mcp(client):
    import asyncio
    from genie_agent.mcp_client import GenieMCPClient
    mcp=GenieMCPClient(client.headers["authorization"].split()[1])
    client.post("/api/cart/items",json={"dish_id":"D0151"}).raise_for_status()
    chat(client, "Avoid peanuts and dairy")
    assert not client.get("/api/cart").json()["all_items_valid"]
    assert not asyncio.run(mcp.call_tool("preview_order",{}))["ok"]
    assert not asyncio.run(mcp.call_tool("add_to_cart",{"dish_id":"D0151"}))["ok"]
    assert not asyncio.run(mcp.call_tool("add_to_cart",{"dish_id":"D0126"}))["ok"]


def test_swap_requires_fresh_approval(client):
    cart=client.post("/api/cart/items",json={"dish_id":"D0001"}).raise_for_status().json()
    old=client.post("/api/orders/preview").raise_for_status().json()
    url="/api/cart/items/"+str(cart["items"][0]["id"])+"/swap"
    args={"dish_id":"D0005","cart_version":cart["cart_version"]}
    out=client.post(url,json=args).raise_for_status().json()
    assert out["total"]==286 and out["items"][0]["dish_id"]=="D0005"
    assert client.post(url,json=args).status_code==409
    assert client.post("/api/orders/place",json={"confirmation_id":old["confirmation_id"]}).status_code==409


@pytest.mark.parametrize("dish",["D0010","D0002","D0126","D0001"])
def test_rejected_swap_keeps_original_line(client,dish):
    chat(client,"no peanuts under ₹300")
    cart=client.post("/api/cart/items",json={"dish_id":"D0005"}).raise_for_status().json()
    url="/api/cart/items/"+str(cart["items"][0]["id"])+"/swap"
    assert client.post(url,json={"dish_id":dish,"cart_version":cart["cart_version"]}).status_code==400
    assert client.get("/api/cart").json()==cart
    receipt=client.post("/api/orders/preview").raise_for_status().json()["safety_receipt"]
    assert receipt["allergens_checked"]==["peanut"]


def test_menu_respects_active_limit(client):
    import asyncio
    from genie_agent.mcp_client import GenieMCPClient
    mcp=GenieMCPClient(client.headers["authorization"].split()[1])
    chat(client,"Find dinner under ₹250")
    result=asyncio.run(mcp.call_tool("get_menu",{"restaurant_id":"R001","max_price":9999}))
    assert result["dishes"] and all(d["price"]<=250 for d in result["dishes"])


def test_cart_yes_is_separate_from_checkout_yes(client,monkeypatch):
    import genie_agent.graph as graph
    from langchain_core.messages import AIMessage

    replies=iter([
        AIMessage(content="Mysore Masala Dosa (D0001) costs ₹343. Add this to your cart?"),
        AIMessage(content="",tool_calls=[dict(name="add_to_cart",args={"dish_id":"D0001"},id="add")]),
        AIMessage(content="",tool_calls=[dict(name="preview_order",args={},id="preview")]),
        AIMessage(content="Please review your order."),
    ])
    class Scripted:
        def __init__(self,**kwargs): pass
        def bind_tools(self,tools):
            assert "place_order" not in [t.name for t in tools]
            return self
        async def ainvoke(self,messages):
            return next(replies)
    monkeypatch.setenv("GEMINI_API_KEY","test-double")
    monkeypatch.setattr(graph,"ChatGoogleGenerativeAI",Scripted)
    cid=chat(client,"Find a dosa")["conversation_id"]
    preview=chat(client,"yes",cid)
    assert "Reply yes" in preview["reply"]
    assert not client.get("/api/orders").json()
    assert "placed" in chat(client,"yes",cid)["reply"]
    assert len(client.get("/api/orders").json())==1
