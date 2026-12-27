"""Regression tests for live weather caching/fallback and deterministic multi-turn cart handling."""
import time
import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.api import features
from backend.app.main import app


@pytest.fixture(autouse=True)
def _clear_weather():
    features.reset_weather_cache()
    yield
    features.reset_weather_cache()


def test_weather_valid_response_and_cache_hit(monkeypatch):
    calls = {"n": 0}

    async def fake_get(self, url, params=None):
        calls["n"] += 1
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"current_weather": {"temperature": 32.5, "weathercode": 0}},
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    with TestClient(app) as client:
        r1 = client.get("/api/weather?city=Chennai").json()
        r2 = client.get("/api/weather?city=chennai").json()
    assert r1["condition"] == "Hot"
    assert r1["temperature_c"] == 32.5
    assert r1["stale"] is False
    assert r2["temperature_c"] == 32.5
    assert calls["n"] == 1


def test_weather_timeout_retry_malformed_and_stale_fallback(monkeypatch):
    # 1) Timeout once then succeed on retry
    attempts = {"n": 0}

    async def timeout_then_ok(self, url, params=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"current_weather": {"temperature": 24.0, "weathercode": 61}},
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", timeout_then_ok)
    with TestClient(app) as client:
        ok = client.get("/api/weather?city=Bengaluru").json()
    assert ok["condition"] == "Rainy"
    assert attempts["n"] == 2

    # 2) Expire TTL into stale window, then fail upstream -> returns stale cache
    features._WEATHER_CACHE["Bengaluru"]["fetched_at"] = time.monotonic() - 700.0

    async def always_fail(self, url, params=None):
        raise httpx.ConnectError("upstream down")

    monkeypatch.setattr(httpx.AsyncClient, "get", always_fail)
    with TestClient(app) as client:
        stale = client.get("/api/weather?city=Bengaluru").json()
    assert stale["condition"] == "Rainy"
    assert stale["stale"] is True
    assert stale["source"] == "open-meteo-cache"

    # 3) Malformed response with no cache -> Unavailable
    features.reset_weather_cache()

    async def malformed(self, url, params=None):
        return httpx.Response(200, request=httpx.Request("GET", url), json={"bad": "payload"})

    monkeypatch.setattr(httpx.AsyncClient, "get", malformed)
    with TestClient(app) as client:
        bad = client.get("/api/weather?city=Mumbai").json()
    assert bad["condition"] == "Unavailable"
    assert bad["temperature_c"] is None


def test_deterministic_make_it_two_budget_rejection_preserves_pending_and_keep_one(monkeypatch):
    import genie_agent.graph as graph
    from langchain_core.messages import AIMessage

    with TestClient(app) as client:
        tok = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 300},
        ).raise_for_status().json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # Find a veg, peanut-free dish in Chennai priced between 160 and 300 (so 2x exceeds 300)
        rests = client.get("/api/restaurants?city=Chennai&is_open_only=true&limit=30", headers=headers).json()
        chosen = None
        for r in rests:
            menu = client.get(f"/api/restaurants/{r['id']}/menu", headers=headers).json()
            for d in menu["dishes"]:
                if 160 <= d["price"] <= 300:
                    chosen = d
                    break
            if chosen:
                break
        assert chosen is not None

        # Scripted initial add + preview (1 LLM turn)
        step = {"n": 0}

        class Scripted:
            def __init__(self, **kwargs):
                pass

            def bind_tools(self, tools):
                return self

            async def ainvoke(self, messages):
                step["n"] += 1
                if step["n"] == 1:
                    return AIMessage(
                        content="",
                        tool_calls=[{"name": "add_to_cart", "args": {"dish_id": chosen["id"], "quantity": 1}, "id": "a1"}],
                    )
                if step["n"] == 2:
                    return AIMessage(
                        content="",
                        tool_calls=[{"name": "preview_order", "args": {}, "id": "p1"}],
                    )
                raise AssertionError("Deterministic follow-ups must not call LLM")

        monkeypatch.setenv("GEMINI_API_KEY", "test-double")
        monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Scripted)

        # Turn 1: Add & preview
        t1 = client.post(
            "/api/chat",
            headers=headers,
            json={"message": f"Order {chosen['name']}", "stream": False},
        ).json()
        cid = t1["conversation_id"]
        assert "Reply yes or no" in t1["reply"]
        assert t1["cart"]["total"] == chosen["price"]

        # Turn 2: "Make it two" -> rejected for > 300 budget, keeps qty 1, 0 LLM calls
        t2 = client.post(
            "/api/chat",
            headers=headers,
            json={"conversation_id": cid, "message": "Make it two", "stream": False},
        ).json()
        assert t2["cart"]["items"][0]["quantity"] == 1
        assert t2["cart"]["total"] == chosen["price"]
        assert "kept 1" in t2["reply"].lower()
        assert t2["usage"]["execution_mode"] == "deterministic"

        # Turn 3: "Keep it as one" -> fresh preview for 1 item, 0 LLM calls
        t3 = client.post(
            "/api/chat",
            headers=headers,
            json={"conversation_id": cid, "message": "Keep it as one", "stream": False},
        ).json()
        assert "Reply yes or no" in t3["reply"]
        assert t3["usage"]["execution_mode"] == "deterministic"

        # Turn 4: "Yes" -> places exactly 1 simulated order
        t4 = client.post(
            "/api/chat",
            headers=headers,
            json={"conversation_id": cid, "message": "Yes", "stream": False},
        ).json()
        assert "placed" in t4["reply"].lower()
        orders = client.get("/api/orders", headers=headers).json()
        assert len(orders) == 1
