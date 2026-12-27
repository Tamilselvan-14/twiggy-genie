"""Regression tests for programmatic recommendation validation (including Task 26)."""
import asyncio
from types import SimpleNamespace

from genie_agent import graph
from genie_agent.validator import validate_and_ground_reply


def test_task26_replaces_hallucinated_egg_dish_id_with_verified_alternative(monkeypatch):
    step = {"n": 0}

    class Model:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            step["n"] += 1
            if step["n"] == 1:
                return graph.AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "get_menu", "args": {"restaurant_id": "R092"}, "id": "m1"}
                    ],
                )
            return graph.AIMessage(
                content=(
                    "I cannot order egg fried rice because of your egg allergy.\n"
                    "Try Kung Pao Chicken (Combo) (D2286) for ₹286 instead."
                )
            )

    async def fake_call(self, name, args):
        if name == "get_menu":
            return {
                "ok": True,
                "restaurant": {"id": "R092", "name": "Wok House 92"},
                "dishes": [
                    {
                        "id": "D2288",
                        "name": "Kung Pao Chicken (Combo)",
                        "price": 286,
                        "veg_type": "nonveg",
                        "jain_friendly": False,
                        "allergens": ["peanut", "soy"],
                    }
                ],
            }
        return {"ok": True, "cart": {"items": []}}

    monkeypatch.setattr(
        graph,
        "get_settings",
        lambda: SimpleNamespace(effective_gemini_api_key="mock", GEMINI_MODEL="mock"),
    )
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Model)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_call)

    result = asyncio.run(
        graph.run_genie_turn(
            "mock",
            {"city": "Mumbai", "diet": "nonveg", "allergens": ["egg"]},
            500,
            [],
            "egg fried rice please",
        )
    )
    assert "D2286" not in result["reply"]
    assert "D2288" in result["reply"]
    assert "Kung Pao Chicken (Combo)" in result["reply"]
    assert "₹286" in result["reply"]
    assert "egg allergy" in result["reply"].lower()


def test_validator_catches_swapped_name_and_price_mismatch():
    verified = {
        "D2288": {
            "id": "D2288",
            "name": "Kung Pao Chicken (Combo)",
            "price": 286,
            "veg_type": "nonveg",
            "jain_friendly": False,
            "allergens": ["peanut", "soy"],
            "restaurant_name": "Wok House 92",
        },
        "D2290": {
            "id": "D2290",
            "name": "Schezwan Fried Rice (Special)",
            "price": 286,
            "veg_type": "veg",
            "jain_friendly": False,
            "allergens": ["soy"],
            "restaurant_name": "Wok House 92",
        },
    }
    profile = {"city": "Mumbai", "diet": "nonveg", "allergens": ["egg"]}

    # Swapped dish name paired with D2288
    reply, changed = validate_and_ground_reply(
        "Try Schezwan Fried Rice (Special) (D2288) — ₹286.",
        verified,
        set(),
        profile,
        500,
    )
    assert changed is True
    assert "Kung Pao Chicken (Combo) (D2288)" in reply

    # Hallucinated price paired with D2288
    reply2, changed2 = validate_and_ground_reply(
        "Try Kung Pao Chicken (Combo) (D2288) — ₹99.",
        verified,
        set(),
        profile,
        500,
    )
    assert changed2 is True
    assert "₹99" not in reply2
    assert "₹286" in reply2


def test_validator_strips_hallucinated_id_when_no_safe_dish_exists():
    reply, changed = validate_and_ground_reply(
        "I recommend Mystery Dish (D9999) for ₹150.",
        {},
        set(),
        {"city": "Mumbai", "diet": "veg", "allergens": ["soy"]},
        500,
    )
    assert changed is True
    assert "D9999" not in reply
    assert "different dish or cuisine" in reply.lower()


def test_validator_keeps_accurate_grounded_recommendation():
    verified = {
        "D2288": {
            "id": "D2288",
            "name": "Kung Pao Chicken (Combo)",
            "price": 286,
            "veg_type": "nonveg",
            "jain_friendly": False,
            "allergens": ["peanut", "soy"],
        }
    }
    original = "Try Kung Pao Chicken (Combo) (D2288) — ₹286."
    reply, changed = validate_and_ground_reply(
        original,
        verified,
        set(),
        {"city": "Mumbai", "diet": "nonveg", "allergens": ["egg"]},
        500,
    )
    assert changed is False
    assert reply == original


def test_ambiguous_yes_without_pending_action_asks_clarification():
    result = asyncio.run(graph.run_genie_turn("mock", {}, 500, [], "yes"))
    assert result["pending"] is None
    assert result["order"] is None
    assert result["reply"].count("?") == 1
    assert not result["tool_traces"]


def test_grounded_recommendation_yes_then_checkout_yes_and_no_replay(monkeypatch):
    step = {"n": 0}
    placed = []

    class Model:
        def __init__(self, **kwargs):
            pass

        def bind_tools(self, tools):
            assert "place_order" not in [t.name for t in tools]
            return self

        async def ainvoke(self, messages):
            step["n"] += 1
            if step["n"] == 1:
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "get_menu", "args": {"restaurant_id": "R001"}, "id": "m1"}],
                )
            if step["n"] == 2:
                return graph.AIMessage(content="Mysore Masala Dosa (D0001) — ₹343. Add this to your cart?")
            if step["n"] == 3:
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}, "id": "a1"}],
                )
            if step["n"] == 4:
                return graph.AIMessage(
                    content="",
                    tool_calls=[{"name": "preview_order", "args": {}, "id": "p1"}],
                )
            return graph.AIMessage(content="Preview ready.")

    used_confirmations = set()

    async def fake_call(self, name, args):
        if name == "get_menu":
            return {
                "ok": True,
                "restaurant": {"id": "R001", "name": "Chaat Hub 1"},
                "dishes": [
                    {
                        "id": "D0001",
                        "name": "Mysore Masala Dosa",
                        "price": 343,
                        "veg_type": "veg",
                        "jain_friendly": False,
                        "allergens": [],
                    }
                ],
            }
        if name == "add_to_cart":
            return {"ok": True, "cart": {"items": [{"dish_id": "D0001", "quantity": 1}]}}
        if name == "preview_order":
            return {
                "ok": True,
                "preview": {
                    "confirmation_id": "conf-1",
                    "total_amount": 343,
                    "restaurant_name": "Chaat Hub 1",
                    "eta_minutes": 20,
                    "items": [{"quantity": 1, "dish_name": "Mysore Masala Dosa", "line_total": 343}],
                },
            }
        if name == "place_order":
            cid = args.get("confirmation_id")
            if cid in used_confirmations:
                return {"ok": False, "error_code": "stale_confirmation", "message": "Please preview your cart again."}
            used_confirmations.add(cid)
            order = {"id": "ORD-1", "total_amount": 343}
            placed.append(order)
            return {"ok": True, "order": order}
        return {"ok": True}

    monkeypatch.setattr(
        graph,
        "get_settings",
        lambda: SimpleNamespace(effective_gemini_api_key="mock", GEMINI_MODEL="mock"),
    )
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", Model)
    monkeypatch.setattr(graph.GenieMCPClient, "call_tool", fake_call)

    # Turn 1: Grounded recommendation
    t1 = asyncio.run(
        graph.run_genie_turn("mock", {"city": "Bengaluru", "diet": "veg", "allergens": []}, 500, [], "Find a dosa")
    )
    assert "D0001" in t1["reply"]
    assert t1["pending"] is None
    assert not placed

    # Turn 2: "yes" adds to cart and generates preview without placing order
    history = [{"role": "user", "content": "Find a dosa"}, {"role": "assistant", "content": t1["reply"]}]
    t2 = asyncio.run(
        graph.run_genie_turn("mock", {"city": "Bengaluru", "diet": "veg", "allergens": []}, 500, history, "yes")
    )
    assert t2["pending"] and t2["pending"]["id"] == "conf-1"
    assert "Reply yes or no" in t2["reply"]
    assert not placed

    # Turn 3: Explicit checkout "yes" places exactly one order
    t3 = asyncio.run(
        graph.run_genie_turn("mock", {"city": "Bengaluru", "diet": "veg", "allergens": []}, 500, history, "yes", pending=t2["pending"])
    )
    assert t3["order"] and t3["order"]["id"] == "ORD-1"
    assert t3["pending"] is None
    assert len(placed) == 1

    # Turn 4: Replaying stale confirmation ID is rejected and does not duplicate order
    t4 = asyncio.run(
        graph.run_genie_turn("mock", {"city": "Bengaluru", "diet": "veg", "allergens": []}, 500, history, "yes", pending={"id": "conf-1", "amount": 343})
    )
    assert t4["order"] is None
    assert "preview" in t4["reply"].lower()
    assert len(placed) == 1
