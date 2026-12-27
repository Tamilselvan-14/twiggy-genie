"""Mocked regression tests for provider selection, rate-limit intelligence, cooldowns, and fallback safety."""
from datetime import datetime, timedelta, timezone
import email.utils
from types import SimpleNamespace
import httpx
import pytest

from genie_agent import graph
from genie_agent.provider_manager import (
    classify_provider_error,
    is_in_cooldown,
    parse_retry_after,
    reset_provider_state,
)


@pytest.fixture(autouse=True)
def _clean_provider_state():
    reset_provider_state()
    yield
    reset_provider_state()


def _settings(**overrides):
    base = dict(
        LLM_PROVIDER="gemini",
        effective_gemini_api_key="gemini-fake",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        GROQ_API_KEY="gsk_fake",
        GROQ_MODEL="qwen/qwen3.8-27b",
        GROQ_FALLBACK=True,
        LLM_MAX_CONCURRENT_REQUESTS=2,
        LLM_COOLDOWN_SECONDS=60,
        LLM_MIN_REQUEST_INTERVAL_MS=0,
        LLM_REQUEST_TIMEOUT_SECONDS=10.0,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


async def test_gemini_succeeds_without_groq_fallback(monkeypatch):
    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            return graph.AIMessage(content="Here are safe vegetarian options in Chennai.")

    async def fail_groq(*args, **kwargs):
        raise AssertionError("Groq should not be called when Gemini succeeds")

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fail_groq)

    res = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "veg food")
    assert res["usage"]["last_provider"] == "gemini"
    assert "Chennai" in res["reply"]


async def test_gemini_429_after_readonly_search_switches_to_groq_preserving_state(monkeypatch):
    calls = []

    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if not calls:
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "search_restaurants", "args": {"city": "Chennai"}, "id": "s1"}],
                )
            raise RuntimeError("429 Too Many Requests")

    async def fake_groq(key, model, messages, tools, **kwargs):
        # Verify prior tool result and system constraints are preserved across fallback
        assert any(m.type == "tool" for m in messages)
        assert any("peanut" in str(m.content).lower() for m in messages if m.type == "system")
        return graph.AIMessage(content="Found Chaat Hub 1 in Chennai.")

    async def fake_tool(self, name, args):
        calls.append(name)
        return {"ok": True, "restaurants": [{"id": "R001", "name": "Chaat Hub 1"}]}

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fake_groq)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_tool)

    res = await graph.run_genie_turn(
        "tok", {"city": "Chennai", "diet": "veg", "allergens": ["peanut"]}, 300, [], "spicy veg"
    )
    assert res["usage"]["last_provider"] == "groq"
    assert calls == ["search_restaurants"]
    assert len(res["tool_traces"]) == 1
    assert is_in_cooldown("gemini")[0] is True


async def test_gemini_timeout_switches_to_groq(monkeypatch):
    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            raise TimeoutError("Request timed out")

    async def fake_groq(key, model, messages, tools, **kwargs):
        return graph.AIMessage(content="Recovered via Groq after timeout.")

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fake_groq)

    res = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "hi")
    assert res["usage"]["last_provider"] == "groq"
    assert "Groq" in res["reply"]


async def test_both_providers_429_returns_friendly_error(monkeypatch):
    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            raise RuntimeError("429 Too Many Requests")

    async def fake_groq(key, model, messages, tools, **kwargs):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        resp = httpx.Response(429, request=req, headers={"retry-after": "5"})
        raise httpx.HTTPStatusError("429", request=req, response=resp)

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fake_groq)

    with pytest.raises(graph.GenieAgentError, match="manual ordering"):
        await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "order dosa")


async def test_invalid_api_key_401_fails_immediately_without_fallback(monkeypatch):
    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            raise RuntimeError("401 API_KEY_INVALID")

    async def fail_groq(*args, **kwargs):
        raise AssertionError("Should not fall back on permanent 401 invalid key")

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fail_groq)

    with pytest.raises(graph.GenieAgentError, match="invalid or unauthorized"):
        await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "order dosa")


async def test_gemini_cooldown_skips_gemini_on_next_turn(monkeypatch):
    gemini_attempts = {"n": 0}

    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            gemini_attempts["n"] += 1
            raise RuntimeError("429 Too Many Requests")

    async def fake_groq(key, model, messages, tools, **kwargs):
        return graph.AIMessage(content="Groq handled it.")

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fake_groq)

    await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "turn 1")
    await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "turn 2")
    assert gemini_attempts["n"] == 1


async def test_provider_failure_after_cart_mutation_never_duplicates_add(monkeypatch):
    tool_calls = []

    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            if not tool_calls:
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}, "id": "a1"}],
                )
            raise RuntimeError("429 Too Many Requests")

    async def fail_groq(*args, **kwargs):
        raise AssertionError("Must not replay or switch providers after write mutation")

    async def fake_tool(self, name, args):
        tool_calls.append((name, args))
        if name == "add_to_cart":
            assert args.get("budget_override") == 300
            return {"ok": True, "cart": {"items": [{"dish_id": "D0001", "quantity": 1}]}}
        if name == "preview_order":
            return {
                "ok": True,
                "preview": {
                    "confirmation_id": "conf-xyz",
                    "total_amount": 250,
                    "restaurant_name": "Chaat Hub 1",
                    "eta_minutes": 20,
                    "items": [{"quantity": 1, "dish_name": "Dosa", "line_total": 250}],
                },
            }
        return {"ok": True}

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fail_groq)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_tool)

    res = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "add dosa")
    assert [c[0] for c in tool_calls] == ["add_to_cart", "preview_order"]
    assert res["pending"]["id"] == "conf-xyz"


async def test_retry_after_parsing_and_bounded_groq_retries(monkeypatch):
    assert parse_retry_after("4.5") == 4.5
    future_dt = datetime.now(timezone.utc) + timedelta(seconds=12)
    http_date = email.utils.format_datetime(future_dt)
    parsed_date = parse_retry_after(http_date)
    assert parsed_date is not None and 5.0 <= parsed_date <= 15.0

    cat, status, rec, _ = classify_provider_error(RuntimeError("401 unauthorized"))
    assert (cat, status, rec) == ("invalid_credentials", 401, False)

    attempts = {"n": 0}

    async def always_429(self, url, headers, json):
        attempts["n"] += 1
        req = httpx.Request("POST", url)
        return httpx.Response(429, request=req, headers={"retry-after": "0.1"})

    async def no_sleep(_):
        return None

    monkeypatch.setattr(httpx.AsyncClient, "post", always_429)
    monkeypatch.setattr(graph.groq_backup.asyncio, "sleep", no_sleep)

    with pytest.raises(httpx.HTTPStatusError):
        await graph.groq_backup.complete(
            "gsk_fake",
            "qwen/qwen3.8-27b",
            [graph.HumanMessage(content="hi")],
            graph._build_mcp_tools(None, 500)[:1],
            max_retries=2,
        )
    assert attempts["n"] == 3


async def test_per_turn_read_cache_deduplicates_identical_search(monkeypatch):
    turn = {"n": 0}
    mcp_calls = []

    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            turn["n"] += 1
            if turn["n"] in (1, 2):
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "search_restaurants", "args": {"city": "Chennai"}, "id": f"s{turn['n']}"}],
                )
            return graph.AIMessage(content="Done searching.")

    async def fake_tool(self, name, args):
        mcp_calls.append(name)
        return {"ok": True, "restaurants": [{"id": "R001", "name": "Chaat Hub 1"}]}

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_tool)

    res = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "find food")
    assert mcp_calls == ["search_restaurants"]
    assert len(res["tool_traces"]) == 2


async def test_failure_after_search_and_after_menu_render_verified_options(monkeypatch):
    # 1) Failure after search_restaurants renders verified open restaurants
    step = {"n": 0}

    class GroqSearchThenFail:
        pass

    async def groq_after_search(key, model, messages, tools):
        step["n"] += 1
        if step["n"] == 1:
            return graph.AIMessage(
                content="",
                tool_calls=[{"name": "search_restaurants", "args": {"city": "Chennai"}, "id": "s1"}],
            )
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req))

    async def fake_search(self, name, args):
        return {
            "ok": True,
            "restaurants": [{"id": "R001", "name": "Chaat Hub 1", "cuisine": "South Indian", "city": "Chennai", "is_open": True}],
        }

    monkeypatch.setattr(graph, "get_settings", lambda: _settings(LLM_PROVIDER="groq"))
    monkeypatch.setattr(graph.groq_backup, "complete", groq_after_search)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_search)

    res1 = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "find dosa")
    assert res1["usage"]["execution_mode"] == "deterministic_recovery"
    assert "Chaat Hub 1" in res1["reply"]

    # 2) Failure after get_menu renders verified safe dishes (with IDs and prices)
    reset_provider_state()
    step["n"] = 0

    async def groq_after_menu(key, model, messages, tools):
        step["n"] += 1
        if step["n"] == 1:
            return graph.AIMessage(
                content="",
                tool_calls=[{"name": "get_menu", "args": {"restaurant_id": "R001"}, "id": "m1"}],
            )
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req))

    async def fake_menu(self, name, args):
        return {
            "ok": True,
            "restaurant": {"id": "R001", "name": "Chaat Hub 1"},
            "dishes": [
                {"id": "D0001", "name": "Mysore Masala Dosa", "price": 228, "veg_type": "veg", "jain_friendly": False, "allergens": []}
            ],
        }

    monkeypatch.setattr(graph.groq_backup, "complete", groq_after_menu)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_menu)

    res2 = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "dosa")
    assert res2["usage"]["execution_mode"] == "deterministic_recovery"
    assert "D0001" in res2["reply"]
    assert "₹228" in res2["reply"]


async def test_preview_stops_graph_without_extra_llm_call(monkeypatch):
    llm_calls = {"n": 0}

    async def groq_preview(key, model, messages, tools):
        llm_calls["n"] += 1
        if llm_calls["n"] == 1:
            return graph.AIMessage(
                content="",
                tool_calls=[{"name": "preview_order", "args": {}, "id": "p1"}],
            )
        raise AssertionError("Extra LLM call after preview_order should be skipped")

    async def fake_preview(self, name, args):
        return {
            "ok": True,
            "preview": {
                "confirmation_id": "conf-fast",
                "total_amount": 228,
                "restaurant_name": "Dragon Hub 66",
                "eta_minutes": 27,
                "items": [{"quantity": 1, "dish_name": "Mysore Masala Dosa (Large)", "line_total": 228}],
            },
        }

    monkeypatch.setattr(graph, "get_settings", lambda: _settings(LLM_PROVIDER="groq"))
    monkeypatch.setattr(graph.groq_backup, "complete", groq_preview)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_preview)

    res = await graph.run_genie_turn("tok", {"city": "Chennai", "diet": "veg", "allergens": []}, 300, [], "preview")
    assert llm_calls["n"] == 1
    assert res["pending"]["id"] == "conf-fast"
    assert "Reply yes or no" in res["reply"]


async def test_both_providers_429_recovers_deterministically_for_explicit_search(monkeypatch):
    class Gemini:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            raise RuntimeError("429 Too Many Requests")

    async def fake_groq(*args, **kwargs):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req))

    async def fake_mcp(self, name, args):
        if name == "search_restaurants":
            return {"ok": True, "restaurants": [{"id": "R001", "name": "Chaat Hub 1", "is_open": True}]}
        if name == "get_menu":
            return {
                "ok": True,
                "restaurant": {"id": "R001", "name": "Chaat Hub 1"},
                "dishes": [
                    {"id": "D0001", "name": "Mysore Masala Dosa", "price": 228, "veg_type": "veg", "jain_friendly": False, "allergens": []}
                ],
            }
        return {"ok": False}

    monkeypatch.setattr(graph, "get_settings", lambda: _settings())
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Gemini)
    monkeypatch.setattr(graph.groq_backup, "complete", fake_groq)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_mcp)

    res = await graph.run_genie_turn(
        "tok",
        {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]},
        300,
        [],
        "Spicy food under ₹300 in 30 minutes",
    )
    assert res["usage"]["execution_mode"] == "deterministic_recovery"
    assert "D0001" in res["reply"]
    assert "₹228" in res["reply"]
