import asyncio
from types import SimpleNamespace
from genie_agent import graph


def test_tool_loop_ends_in_text(monkeypatch):
    calls = []
    class Loop:
        async def ainvoke(self, messages):
            calls.append(1)
            return graph.AIMessage(content="", tool_calls=[
                dict(name="view_cart", args={}, id=str(len(calls)))])
    class Model:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return Loop()

        async def ainvoke(self, messages):
            return graph.AIMessage(content="Your cart is empty.")

    async def fake_call(self, *args, **kwargs):
        return {"ok": True, "items": []}

    monkeypatch.setattr(graph, "get_settings", lambda: SimpleNamespace(
        effective_gemini_api_key="mock", GEMINI_MODEL="mock"))
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Model)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_call)
    result = asyncio.run(graph.run_genie_turn("mock", {}, 500, [], "show cart"))
    assert len(calls) == 7
    assert result["reply"] == "Your cart is empty."
    assert result["pending"] is None


def test_open_ended_request_asks_before_tools():
    result = asyncio.run(graph.run_genie_turn("mock", {}, 500, [], "anything tasty"))
    assert result["reply"].count("?") == 1
    assert result["pending"] is None
    assert not result["tool_traces"]


def test_successful_cart_edit_always_has_preview(monkeypatch):
    calls = []

    class Model:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if not calls:
                return graph.AIMessage(content="", tool_calls=[
                    dict(name="add_to_cart", args={"dish_id":"D0001","quantity":1}, id="edit")])
            return graph.AIMessage(content="Added.")

    async def fake_call(self, name, args):
        calls.append(name)
        if name == "preview_order":
            return {"ok": True, "preview": {"confirmation_id":"real-preview","total_amount":150,
                "restaurant_name":"Test restaurant","eta_minutes":20,
                "items":[{"quantity":1,"dish_name":"Test dish","line_total":150}]}}
        return {"ok":True,"cart":{}}

    monkeypatch.setattr(graph, "get_settings", lambda: SimpleNamespace(
        effective_gemini_api_key="mock", GEMINI_MODEL="mock"))
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Model)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_call)
    result = asyncio.run(graph.run_genie_turn("mock", {}, 500, [], "add a dish"))
    assert calls == ["add_to_cart", "preview_order"]
    assert result["pending"]["id"] == "real-preview"
    assert "Reply yes or no" in result["reply"]
    assert result["tool_traces"][-1]["tool"] == "preview_order"
