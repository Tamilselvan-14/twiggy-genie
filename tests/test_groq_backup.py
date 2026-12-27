from types import SimpleNamespace
import pytest
from genie_agent import graph

@pytest.mark.parametrize("mode", ["quota", "after_edit", "both_down","only_backup"])
async def test_switch(monkeypatch, mode):
    calls = []
    class Model:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if mode=="after_edit" and not calls:
                return graph.AIMessage(content="", tool_calls=[
                    dict(name="add_to_cart",args={"dish_id":"D0001"},id="one")])
            raise RuntimeError("429")

    async def backup(key, model, messages, tools):
        assert "place_order" not in [t.name for t in tools]
        calls.append("groq")
        if mode=="both_down":
            raise RuntimeError("private")
        return graph.AIMessage(content="Hello")

    async def tool(self, name, args):
        calls.append(name)
        return dict(ok=True,preview=dict(confirmation_id="id",total_amount=100,
            items=[],restaurant_name="Cafe",eta_minutes=15))

    monkeypatch.setattr(graph,"get_settings",lambda:SimpleNamespace(
        effective_gemini_api_key="" if mode=="only_backup" else "fake", GEMINI_MODEL="test",
        GROQ_API_KEY="fake",GROQ_MODEL="test",GROQ_FALLBACK=True))
    monkeypatch.setattr(graph,"ChatGoogleGenerativeAI",Model)
    monkeypatch.setattr(graph.groq_backup,"complete",backup)
    monkeypatch.setattr(graph.GenieMCPClient,"call_tool",tool)
    turn = graph.run_genie_turn("token",{},500,[],"add dosa")
    if mode=="both_down":
        with pytest.raises(graph.GenieAgentError,match="manual ordering"):
            await turn
    else:
        result = await turn
        if mode=="after_edit":
            assert calls==["add_to_cart","preview_order"]
            assert result["pending"]["id"]=="id"
        else:
            assert calls==["groq"] and result["reply"]=="Hello"


async def test_wire_format(monkeypatch):
    import httpx
    async def post(self,url,headers,json):
        assert url == "https://api.groq.com/openai/v1/chat/completions"
        assert json["messages"][0]["content"]=="hello"
        assert json["tools"][0]["function"]["name"]=="search_restaurants"
        return httpx.Response(200,request=httpx.Request("POST",url),json={"choices":[{
            "finish_reason":"tool_calls","message":{"tool_calls":[{"id":"a","function":{
                "name":"search_restaurants","arguments":"{}"}}]}}]})
    monkeypatch.setattr(httpx.AsyncClient,"post",post)
    result=await graph.groq_backup.complete("fake","test",[graph.HumanMessage(content="hello")],
        graph._build_mcp_tools(None,500)[:1])
    assert result.tool_calls[0]["name"]=="search_restaurants"


async def test_groq_primary_provider_and_multi_turn_tool_calls(monkeypatch):
    import httpx
    turn = {"n": 0}
    seen_payloads = []

    async def post(self, url, headers, json):
        turn["n"] += 1
        seen_payloads.append(json)
        if turn["n"] == 1:
            return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
                "finish_reason": "tool_calls",
                "message": {"tool_calls": [{"id": "call_1", "function": {
                    "name": "search_restaurants", "arguments": "{\"city\":\"Chennai\"}"
                }}]}
            }]})
        if turn["n"] == 2:
            # Verify assistant tool_call + tool result are serialized properly on turn 2
            roles = [m["role"] for m in json["messages"]]
            assert "assistant" in roles and "tool" in roles
            asst_msg = [m for m in json["messages"] if m["role"] == "assistant" and m.get("tool_calls")][0]
            assert asst_msg["content"] is None
            tool_msg = [m for m in json["messages"] if m["role"] == "tool"][0]
            assert tool_msg["tool_call_id"] == "call_1"
            return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
                "finish_reason": "tool_calls",
                "message": {"tool_calls": [
                    {"id": "call_2", "function": {"name": "get_menu", "arguments": "{\"restaurant_id\":\"R001\"}"}},
                    {"id": "call_3", "function": {"name": "get_menu", "arguments": "{\"restaurant_id\":\"R002\"}"}},
                ]}
            }]})
        return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
            "finish_reason": "stop",
            "message": {"content": "Try Mysore Masala Dosa (D0001) — ₹343."}
        }]})

    async def fake_tool(self, name, args):
        if name == "search_restaurants":
            return {"ok": True, "restaurants": [{"id": "R001", "name": "Chaat Hub 1"}]}
        if name == "get_menu":
            return {"ok": True, "restaurant": {"id": args["restaurant_id"], "name": "Chaat Hub 1"}, "dishes": [
                {"id": "D0001", "name": "Mysore Masala Dosa", "price": 343, "veg_type": "veg", "jain_friendly": False, "allergens": []}
            ]}
        return {"ok": True}

    def fail_gemini(**kwargs):
        raise AssertionError("Gemini should not be called when LLM_PROVIDER=groq")

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", fail_gemini)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_tool)
    monkeypatch.setattr(graph, "get_settings", lambda: SimpleNamespace(
        LLM_PROVIDER="groq", effective_gemini_api_key="gemini-key", GEMINI_MODEL="gemini-3.5-flash-lite",
        GROQ_API_KEY="gsk_test", GROQ_MODEL="qwen/qwen3.8-27b", GROQ_FALLBACK=False))

    result = await graph.run_genie_turn(
        "token", {"city": "Chennai", "diet": "veg", "allergens": []}, 500, [], "spicy dosa under 400"
    )
    assert result["usage"]["last_provider"] == "groq"
    assert "D0001" in result["reply"]
    assert len(result["tool_traces"]) == 3
