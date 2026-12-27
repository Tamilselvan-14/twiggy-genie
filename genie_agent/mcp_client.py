import json
import time
from typing import Any, Dict, Optional

from mcp.server.mcpserver import Context

from mcp_server.authentication import bearer_token_ctx
from mcp_server.server import mcp_server


class GenieMCPClient:
    """
    Executes Twiggy Genie MCP tools with the authenticated user's Bearer token.
    Uses the exact same MCPServer tool registry and Context headers as external MCP clients.
    """

    def __init__(self, bearer_token: str):
        self.bearer_token = bearer_token

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        started = time.perf_counter()
        token_reset = bearer_token_ctx.set(f"Bearer {self.bearer_token}")
        try:
            result = await mcp_server.call_tool(tool_name, arguments, context=Context())
            if result.is_error:
                return {"ok": False, "message": "MCP input or execution error"}
            parsed = json.loads(result.content[0].text)
            parsed["_duration_ms"] = round((time.perf_counter() - started) * 1000, 2)
            return parsed
        except Exception as exc:
            return {
                "ok": False,
                "error_code": "tool_execution_error",
                "message": "Tool unavailable. Please retry.",
                "_duration_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        finally:
            bearer_token_ctx.reset(token_reset)
