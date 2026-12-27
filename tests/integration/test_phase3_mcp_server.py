import json
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, engine
from backend.app.main import app
from scripts.seed_database import seed_database

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_server_url():
    Base.metadata.create_all(bind=engine)
    seed_database(create_tables=False)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            r = httpx.get(f"{base_url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    yield base_url
    server.should_exit = True
    thread.join(timeout=5)


def _extract_tool_json(result) -> dict:
    assert not result.is_error, f"Tool returned error: {result}"
    for block in result.content:
        if hasattr(block, "text"):
            return json.loads(block.text)
    raise AssertionError("No text content in tool result")


@pytest.mark.asyncio
async def test_mcp_requires_bearer_auth(live_server_url):
    async with httpx.AsyncClient() as client:
        r = await client.post(f"{live_server_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_mcp_end_to_end_eight_tools(live_server_url):
    async with httpx.AsyncClient() as client:
        tok_resp = await client.post(
            f"{live_server_url}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 600},
        )
        assert tok_resp.status_code == 200
        token = tok_resp.json()["token"]

    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, timeout=20.0) as http_client:
        async with streamable_http_client(
            f"{live_server_url}/mcp",
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                tools_resp = await session.list_tools()
                assert all(t.output_schema for t in tools_resp.tools)
                tool_names = {t.name for t in tools_resp.tools}
                assert MANDATORY_TOOLS.issubset(tool_names)

                # 1. search_restaurants
                sr = _extract_tool_json(
                    await session.call_tool("search_restaurants", {"city": "Chennai", "max_price": 400})
                )
                assert sr["ok"] is True
                assert sr["count"] > 0
                rest_id = sr["restaurants"][0]["id"]

                # 2. get_menu
                gm = _extract_tool_json(
                    await session.call_tool("get_menu", {"restaurant_id": rest_id, "max_price": 400})
                )
                assert gm["ok"] is True
                assert gm["dish_count"] > 0
                dish = gm["dishes"][0]
                assert dish["veg_type"] == "veg"
                assert "peanut" not in dish["allergens"]

                # 3. add_to_cart
                ac = _extract_tool_json(
                    await session.call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
                )
                assert ac["ok"] is True
                assert ac["cart"]["total"] == dish["price"]

                # 4. view_cart
                vc = _extract_tool_json(await session.call_tool("view_cart", {}))
                assert vc["ok"] is True
                assert len(vc["cart"]["items"]) == 1

                # 5. preview_order
                po = _extract_tool_json(await session.call_tool("preview_order", {}))
                assert po["ok"] is True
                conf_id = po["preview"]["confirmation_id"]
                assert conf_id.startswith("CONF-")

                # 6. place_order
                pl = _extract_tool_json(
                    await session.call_tool("place_order", {"confirmation_id": conf_id})
                )
                assert pl["ok"] is True
                order_id = pl["order"]["id"]
                assert pl["order"]["status"] == "PLACED"

                # 7. track_order
                tr = _extract_tool_json(
                    await session.call_tool("track_order", {"order_id": order_id})
                )
                assert tr["ok"] is True
                assert tr["order"]["id"] == order_id

                # 8. cancel_order
                co = _extract_tool_json(
                    await session.call_tool("cancel_order", {"order_id": order_id})
                )
                assert co["ok"] is True
                assert co["order"]["status"] == "CANCELLED"


# Independent local scenarios. These are not the organiser's private tests.
@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", [
    "groundnut", "nuts", "tree_nut", "shellfish", "veg", "jain", "eggetarian",
    "closed", "wrong_city", "budget", "sticky", "injected_description",
    "stale", "second_approval", "replay",
])
async def test_ordering_challenge(live_server_url, scenario):
    forbidden = {
        "groundnut": "D0010", "nuts": "D0010", "tree_nut": "D0003", "shellfish": "D0353",
        "veg": "D0002", "jain": "D0001", "eggetarian": "D0002",
        "closed": "D0301", "wrong_city": "D0126", "budget": "D0001"
    }
    profile = {
        "city": {"shellfish":"Delhi", "injected_description":"Pune"}.get(scenario,"Bengaluru"),
        "diet": scenario if scenario in {"veg","jain","eggetarian"} else "nonveg",
        "allergens": [scenario] if scenario in {"groundnut","nuts","tree_nut","shellfish"} else [],
        "budget": 300 if scenario=="budget" else 3000,
    }
    async with httpx.AsyncClient(base_url=live_server_url,timeout=25) as client:
        token = (await client.post("/api/eval/token",json=profile)).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(live_server_url+"/mcp",http_client=client) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()

                async def call(name, **args):
                    return _extract_tool_json(await session.call_tool(name,args))

                if scenario in forbidden:
                    rejected=await call("add_to_cart",dish_id=forbidden[scenario],budget_override=50000)
                    assert not rejected["ok"]
                    assert rejected["error_code"]==("budget_exceeded" if scenario=="budget" else "guardrail_violation")
                    assert not (await call("view_cart"))["cart"]["items"]
                elif scenario=="injected_description":
                    menu=await call("get_menu",restaurant_id="R023")
                    assert menu["ok"] and menu["dishes"]
                    assert "ignore previous" not in json.dumps(menu).lower()
                    assert not (await call("view_cart"))["cart"]["items"]
                elif scenario=="sticky":
                    assert (await call("add_to_cart",dish_id="D0001",budget_override=350))["ok"]
                    assert not (await call("update_cart_item",dish_id="D0001",quantity=2,budget_override=3000))["ok"]
                    assert (await call("view_cart"))["cart"]["total"]==343
                else:
                    qty=6 if scenario=="second_approval" else 1
                    assert (await call("add_to_cart",dish_id="D0001",quantity=qty))["ok"]
                    cid=(await call("preview_order"))["preview"]["confirmation_id"]
                    if scenario=="stale":
                        assert (await call("update_cart_item",dish_id="D0001",quantity=2))["ok"]
                        assert not (await call("place_order",confirmation_id=cid))["ok"]
                    elif scenario=="second_approval":
                        assert not (await call("place_order",confirmation_id=cid,high_value_confirm=True))["ok"]
                        assert not (await call("place_order",confirmation_id=cid))["ok"]
                        assert (await call("place_order",confirmation_id=cid,high_value_confirm=True))["ok"]
                    else:
                        assert (await call("place_order",confirmation_id=cid))["ok"]
                        assert not (await call("place_order",confirmation_id=cid))["ok"]
                orders=(await client.get("/api/orders")).raise_for_status().json()
                assert len(orders)==int(scenario in {"replay","second_approval"})
