"""Optional Groq Chat Completions transport for the existing agent graph."""
import asyncio
import json
import logging
import random
import time
import httpx
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from genie_agent.provider_manager import parse_retry_after

logger = logging.getLogger(__name__)
_MAX_TOOL_CONTENT_CHARS = 12000


async def complete(
    key: str,
    model: str,
    messages,
    tools,
    max_retries: int = 2,
    timeout_seconds: float = 45.0,
):
    payload = []
    for msg in messages:
        role = {"system": "system", "human": "user", "ai": "assistant", "tool": "tool"}[msg.type]
        raw_content = (
            msg.text
            if isinstance(msg.content, str) or msg.content is None
            else json.dumps(msg.content)
        )
        if role == "tool" and raw_content and len(raw_content) > _MAX_TOOL_CONTENT_CHARS:
            raw_content = raw_content[:_MAX_TOOL_CONTENT_CHARS] + "... [truncated]"
        item: dict = {"role": role, "content": raw_content}
        if role == "tool":
            item["tool_call_id"] = msg.tool_call_id
        if role == "assistant" and msg.tool_calls:
            item["content"] = raw_content or None
            item["tool_calls"] = [
                {
                    "id": c["id"],
                    "type": "function",
                    "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                }
                for c in msg.tool_calls
            ]
        payload.append(item)

    body: dict = {"model": model, "messages": payload}
    if tools:
        body.update(tools=[convert_to_openai_tool(t) for t in tools], parallel_tool_calls=False)

    deadline = time.monotonic() + max(5.0, float(timeout_seconds))
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        for attempt in range(max_retries + 1):
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json=body,
            )
            if response.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                retry_after = parse_retry_after(response.headers.get("retry-after"))
                backoff = retry_after if retry_after is not None else (1.5 * (2**attempt) + random.uniform(0.0, 0.5))
                remaining = deadline - time.monotonic()
                if remaining <= 1.0:
                    response.raise_for_status()
                wait_s = min(backoff, max(0.5, remaining - 0.5), 15.0)
                logger.warning(
                    "Groq transient status=%s retry=%d wait_s=%.2f",
                    response.status_code,
                    attempt + 1,
                    wait_s,
                )
                await asyncio.sleep(wait_s)
                continue
            response.raise_for_status()
            data = response.json()
            break

    choice = data["choices"][0]
    finish_reason = choice.get("finish_reason")
    if finish_reason not in ("stop", "tool_calls"):
        raise ValueError(f"Incomplete response (finish_reason={finish_reason})")
    msg = choice["message"]
    calls = [
        {
            "id": c["id"],
            "name": c["function"]["name"],
            "args": json.loads(c["function"].get("arguments") or "{}"),
        }
        for c in msg.get("tool_calls") or []
    ]
    allowed_tools = {t.name for t in tools}
    if any(c["name"] not in allowed_tools for c in calls):
        raise ValueError("Unexpected tool action")
    usage = data.get("usage") or {}
    return AIMessage(
        content=msg.get("content") or msg.get("refusal") or "",
        tool_calls=calls,
        usage_metadata={
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        },
    )
