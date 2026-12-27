"""One live Groq tool call using synthetic data. No cart access."""
import asyncio
import httpx
from backend.app.config import get_settings
from genie_agent.graph import _build_mcp_tools, HumanMessage
from genie_agent.groq_backup import complete

async def check():
    cfg=get_settings()
    if not cfg.GROQ_API_KEY or not cfg.GROQ_FALLBACK:
        raise SystemExit("Run python setup_groq.py first.")
    try:
        answer=await complete(cfg.GROQ_API_KEY,cfg.GROQ_MODEL,
            [HumanMessage(content="Use the search_restaurants tool for Bengaluru now.")],
            _build_mcp_tools(None,500)[:1])
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"Groq HTTP {exc.response.status_code}. Check your key, model access and quota.") from None
    except Exception as exc:
        raise SystemExit("Groq check failed: "+type(exc).__name__) from None
    if not answer.tool_calls:
        raise SystemExit("Groq responded but did not select a tool.")
    print("Groq tool selection OK:",answer.tool_calls[0]["name"])

if __name__=="__main__":
    asyncio.run(check())
