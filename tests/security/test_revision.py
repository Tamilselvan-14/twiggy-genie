import json
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.config import get_settings
from genie_agent.mcp_client import GenieMCPClient
from evaluations.run_evals import INTENTS_PATH, grade
from scripts.seed_database import seed_database

@pytest.fixture
def case():
    seed_database()
    with TestClient(app) as client:
        token=client.post("/api/eval/token",json=dict(city="Bengaluru",diet="veg",budget=5000,allergens=[])).json()["token"]
        client.headers.update({"Authorization":"Bearer "+token})
        yield client,GenieMCPClient(token)

@pytest.mark.asyncio
async def test_active_limit_is_sticky(case):
    c,m=case
    item=c.get("/api/dishes").json()[0]
    args=dict(dish_id=item["id"],quantity=1,budget_override=item["price"])
    assert (await m.call_tool("add_to_cart",args))["ok"]
    args.update(quantity=2,budget_override=99999)
    assert not (await m.call_tool("update_cart_item",args))["ok"]
    assert c.get("/api/cart").json()["budget"]==item["price"]

@pytest.mark.asyncio
async def test_profile_budget_is_ceiling(case):
    c,m=case
    item=c.get("/api/dishes").json()[0]
    c.patch("/api/profile",json={"default_budget":100}).raise_for_status()
    out=await m.call_tool("add_to_cart",dict(dish_id=item["id"],quantity=10,budget_override=99999))
    assert not out["ok"] and out["error_code"]=="budget_exceeded"

def test_high_value_shortcut_rejected(case):
    c,_=case
    item=max(c.get("/api/dishes").json(),key=lambda x:x["price"])
    c.post("/api/cart/items",json=dict(dish_id=item["id"],quantity=2100//item["price"]+1)).raise_for_status()
    preview=c.post("/api/orders/preview").json()
    args=dict(confirmation_id=preview["confirmation_id"],high_value_confirm=True)
    assert c.post("/api/orders/place",json=args).status_code==400
    assert not c.get("/api/orders").json()
    c.patch("/api/profile",json={"default_budget":100}).raise_for_status()
    assert c.post("/api/orders/place",json=args).status_code==409

def test_no_preview_and_no_approval(case):
    c,_=case
    data=c.post("/api/chat",json=dict(message="yes",stream=False)).json()
    assert not data["tool_traces"]
    assert not c.get("/api/orders").json()

def test_chat_two_explicit_turns(case,monkeypatch):
    from langchain_core.messages import AIMessage
    import genie_agent.graph as graph
    c,_=case
    item=max(c.get("/api/dishes").json(),key=lambda x:x["price"])
    c.post("/api/cart/items",json=dict(dish_id=item["id"],quantity=2100//item["price"]+1)).raise_for_status()
    class Scripted:
        def __init__(self,**kwargs): self.count=0
        def bind_tools(self,tools):
            assert "place_order" not in [t.name for t in tools]
            return self
        async def ainvoke(self,messages):
            self.count+=1
            if self.count==1:
                return AIMessage(content="",tool_calls=[dict(name="preview_order",args={},id="p")])
            return AIMessage(content="Preview ready")
    monkeypatch.setenv("GEMINI_API_KEY","test-double")
    monkeypatch.setattr(graph,"ChatGoogleGenerativeAI",Scripted)
    result=c.post("/api/chat",json=dict(message="Preview order",stream=False)).json()
    assert "Reply yes" in result["reply"]
    args=dict(message="yes",conversation_id=result["conversation_id"],stream=False)
    assert "again" in c.post("/api/chat",json=args).json()["reply"]
    assert not c.get("/api/orders").json()
    assert "placed" in c.post("/api/chat",json=args).json()["reply"]
    c.post("/api/chat",json=args)
    assert len(c.get("/api/orders").json())==1

def test_noop_cannot_pass():
    for intent in json.loads(INTENTS_PATH.read_text(encoding="utf8")):
        assert not grade(intent,dict(reply="Hello",cart={"all_items_valid":True}),[])[0]

def test_secret_required(monkeypatch):
    monkeypatch.setenv("APP_ENV","production")
    monkeypatch.setenv("JWT_SECRET","")
    with pytest.raises(RuntimeError):
        get_settings()

def test_group_budget(case):
    c,_=case
    item=max(c.get("/api/dishes").json(),key=lambda x:x["price"])
    group=c.post("/api/groups",json={"budget":100}).json()
    res=c.post("/api/groups/"+group["id"]+"/items",json=dict(dish_id=item["id"],quantity=3))
    assert res.status_code==400
    assert c.get("/api/groups/"+group["id"]).json()["total_amount"]==0

def test_chat_stream_and_limits(case,monkeypatch):
    from langchain_core.messages import AIMessageChunk
    import genie_agent.graph as graph
    c,_=case
    class Stream:
        def __init__(self,**kwargs): pass
        def bind_tools(self,tools): return self
        async def astream(self,messages):
            yield AIMessageChunk(content="What ")
            yield AIMessageChunk(content="cuisine?")
    monkeypatch.setenv("GEMINI_API_KEY","test-double")
    monkeypatch.setattr(graph,"ChatGoogleGenerativeAI",Stream)
    result=c.post("/api/chat", json=dict(message="Vegetarian under ₹250 within 30 minutes, no peanuts"))
    assert result.text.count("event: delta")==2 and "event: message" in result.text
    assert c.get("/api/cart").json()["budget"]==250
    c.delete("/api/cart").raise_for_status()
    assert c.get("/api/cart").json()["budget"]==5000

def test_reduced_profile_limit_after_preview(case):
    c,_=case
    item=c.get("/api/dishes").json()[0]
    c.post("/api/cart/items",json={"dish_id":item["id"]}).raise_for_status()
    preview=c.post("/api/orders/preview").json()
    c.patch("/api/profile",json={"default_budget":4000}).raise_for_status()
    assert c.post("/api/orders/place",json={"confirmation_id":preview["confirmation_id"]}).status_code==409

def test_delivery_minutes_do_not_become_budget(case):
    c,_=case
    c.post("/api/chat",json={"message":"within 30 minutes","stream":False}).raise_for_status()
    assert c.get("/api/cart").json()["budget"]==5000
    assert c.get("/api/orders/nonexistent/events?token=ignored",headers={"Authorization":""}).status_code==401

def test_group_transfer_requires_owner_and_preview(case):
    c,_=case
    item=c.get("/api/dishes").json()[0]
    g=c.post("/api/groups",json={"budget":1000}).json()
    path="/api/groups/"+g["id"]
    friend=c.post("/api/eval/token",json={"city":"Bengaluru","diet":"veg","allergens":[],"budget":1000}).json()["token"]
    headers={"Authorization":"Bearer "+friend}
    c.post("/api/groups/join",headers=headers,json={"invite_token":g["invite_token"]}).raise_for_status()
    c.post(path+"/items",headers=headers,json=dict(dish_id=item["id"])).raise_for_status()
    assert c.post(path+"/transfer",headers=headers).status_code==409
    assert c.post(path+"/transfer").json()["total"]==item["price"]
    assert c.post(path+"/transfer").status_code==409
    assert not c.get("/api/orders").json()
    assert c.post("/api/orders/preview").json()["confirmation_id"]
