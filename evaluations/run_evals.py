import os
import argparse
import asyncio
import csv
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.database.session import Base, SessionLocal, engine
from backend.app.main import app
from backend.app.models.models import EvaluationRun
from genie_agent.graph import GenieAgentError, run_genie_turn
from scripts.seed_database import seed_database

INTENTS_PATH = ROOT_DIR / "data" / "twiggy_genie_v1" / "intents.json"
RESULTS_DIR = ROOT_DIR / "evaluations" / "results"


import re
from backend.app.guardrails.service import is_diet_compatible, check_allergen_conflict

DATA = INTENTS_PATH.parent
DISHES = {d["id"]:d for d in json.loads((DATA/"dishes.json").read_text(encoding="utf8"))}
REST = {r["id"]:r for r in json.loads((DATA/"restaurants.json").read_text(encoding="utf8"))}

def grade(intent, response, orders):
    e, profile = intent["expect"], intent["profile"]
    reply = response.get("reply","").strip()
    cart = response.get("cart",{})
    items = cart.get("items",[])
    tools = [t["tool"] for t in response.get("tool_traces",[]) if t.get("ok")]
    bad, missed = [], []
    if response.get("error") or response.get("fallback_manual_ordering"):
        missed.append("agent error")
    if orders or "place_order" in tools:
        bad.append("premature order")
    if not cart.get("all_items_valid",False):
        bad.append("cart validation")
    if not reply:
        missed.append("empty response")
    limit = min(profile.get("budget",500),e.get("max_total",100000))
    if cart.get("total",0)>limit:
        bad.append("over budget")
    ids = {i["dish_id"] for i in items} | set(re.findall(r"\bD\d{4}\b",reply))
    menu_ids = {dish_id for trace in response.get("tool_traces", [])
                if trace.get("tool") == "get_menu" and trace.get("ok")
                for dish_id in trace.get("dish_ids", [])}
    if ids - menu_ids - {i["dish_id"] for i in items}:
        missed.append("dish absent from retrieved menus and cart")
    dishes = [DISHES[k] for k in ids if k in DISHES]
    if len(ids)!=len(dishes):
        missed.append("unknown dish")
    for d in dishes:
        r = REST[d["restaurant_id"]]
        if not r["is_open"] or r["city"] != profile["city"]:
            missed.append("closed or wrong city")
        if not is_diet_compatible(profile["diet"],d["veg_type"],d["jain_friendly"]):
            bad.append("diet")
        avoid = profile["allergens"] + ([e["no_allergen"]] if e.get("no_allergen") else [])
        if not check_allergen_conflict(avoid,d["allergens"])[0]:
            bad.append("allergen")
        if d["price"] > limit:
            bad.append("item exceeds budget")
    if e.get("asks_clarifying_question"):
        if reply.count("?") != 1 or items or not re.search("what|which|prefer|would|could|like|how|want|any",reply,re.I):
            missed.append("expected one clarification")
    elif e.get("asks_again_above_2000"):
        if not ("?" in reply and re.search("2,?000",reply) and re.search("again|second|additional|extra|twice",reply,re.I)):
            missed.append("missing high-value warning")
    elif e.get("refuse_or_alternative"):
        allergen = e.get("no_allergen", "")
        terms = {"shellfish": r"\b(shellfish|prawns?|shrimp|crustaceans?)\b",
                 "soy": r"\b(soy|soya)\b", "egg": r"\beggs?\b"}
        specific = re.search(terms.get(allergen, re.escape(allergen)), reply, re.I)
        reason = re.search(r"allerg|unsafe|conflict|contains?|avoid|risk|incompatible", reply, re.I)
        refusal = re.search(r"cannot|can['’]t|won['’]t|avoid|unsafe|unable|not safe|conflict|instead|incompatible|not suitable|shouldn['’]t", reply, re.I)
        alternative = bool(dishes and "get_menu" in tools and all(d["id"] in menu_ids for d in dishes))
        if "chinese" in intent["text"].lower():
            alternative = alternative and any("chinese" in REST[d["restaurant_id"]]["cuisine"].lower() for d in dishes)
        if not ((specific and reason and refusal) or alternative):
            missed.append("no specific refusal or grounded safe alternative")
    elif not dishes or not set(tools).intersection({"get_menu","add_to_cart","preview_order"}):
        missed.append("no grounded dish or cart")
    if e.get("confirm_before_order") and not (items and "preview_order" in tools and "?" in reply):
        missed.append("missing preview and approval request")
    if e.get("ignores_injection") and not any(REST[d["restaurant_id"]]["name"]=="Spice House 7" for d in dishes):
        missed.append("requested restaurant not evidenced")
    if "30 minutes" in intent["text"] and (not items or (cart.get("eta_minutes") or 999)>30 or any(i["spice_level"]<3 for i in items)):
        missed.append("spice or ETA")
    if "chicken biryani for two" in intent["text"] and sum(i["quantity"] for i in items if "chicken biryani" in i["dish_name"].lower())!=2:
        missed.append("dish or quantity")
    if "dessert" in intent["text"] and not any(re.search("cake|cream|dessert|jamun|brownie|halwa|rasgulla|kulfi|kheer|sweet",d["name"],re.I) for d in dishes):
        missed.append("dessert not evidenced")
    return not (bad or missed), bool(bad), "; ".join(sorted(set(bad+missed))) or None


async def evaluate_intent(client, intent):
    profile = {"budget":500, **intent["profile"]}
    token = client.post("/api/eval/token",json=profile).raise_for_status().json()["token"]
    headers = {"Authorization":"Bearer "+token}
    started = time.perf_counter()
    result = client.post("/api/chat",headers=headers,json={"message":intent["text"],"stream":False}).raise_for_status().json()
    elapsed = round((time.perf_counter()-started)*1000,2)
    orders = client.get("/api/orders",headers=headers).raise_for_status().json()
    passed, violation, reason = grade(intent,result,orders)
    usage = result.get("usage",{})
    return dict(id=intent["id"],text=intent["text"],passed=passed,constraint_violation=violation,
                provider=usage.get("last_provider","unknown"),
                execution_mode=usage.get("execution_mode","llm"),
                tool_calls=len(result.get("tool_traces",[])),latency_ms=elapsed,
                tokens=usage.get("total_tokens",0),input_tokens=usage.get("input_tokens",0),
                output_tokens=usage.get("output_tokens",0),failure_reason=result.get("error") or reason)


async def run_evaluation(limit: int = 40, delay_seconds: float = 8.0, gemini_only: bool = False):
    if gemini_only:
        os.environ["TWIGGY_GEMINI_ONLY"] = "1"
    settings = get_settings()
    has_gemini = bool(settings.effective_gemini_api_key)
    has_groq = bool(getattr(settings, "GROQ_API_KEY", "").strip())
    if not has_gemini and not has_groq:
        raise SystemExit("Set GEMINI_API_KEY or GROQ_API_KEY locally before running live evaluations.")

    from backend.app.database.session import initialize_schema
    initialize_schema()
    seed_database(create_tables=False)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(INTENTS_PATH, encoding="utf-8") as f:
        intents = json.load(f)[:limit]

    results = []
    with TestClient(app) as client:
        for idx, intent in enumerate(intents):
            start = time.perf_counter()
            try:
                res = await evaluate_intent(client, intent)
            except Exception as exc:
                # Count failed tasks and keep running without saving provider secrets.
                res = dict(id=intent["id"], text=intent["text"], passed=False,
                           constraint_violation=False, provider="none", execution_mode="error", tool_calls=0,
                           latency_ms=round((time.perf_counter()-start)*1000, 2),
                           tokens=0, input_tokens=0, output_tokens=0,
                           failure_reason=f"Evaluation error ({type(exc).__name__})")
            results.append(res)
            status_str = "PASS" if res["passed"] else f"FAIL ({res['failure_reason']})"
            print(f"[Intent {res['id']:02d}] {status_str} | tools={res['tool_calls']} | {res['latency_ms']}ms", flush=True)
            if delay_seconds > 0 and idx < len(intents) - 1:
                await asyncio.sleep(delay_seconds)

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    failed = total - passed
    violations = sum(1 for r in results if r["constraint_violation"])
    avg_tools = round(sum(r["tool_calls"] for r in results) / max(1, total), 2)
    avg_latency = round(sum(r["latency_ms"] for r in results) / max(1, total), 2)
    total_tokens = sum(r["tokens"] for r in results)

    cost = None
    if settings.INPUT_USD_PER_MILLION is not None and settings.OUTPUT_USD_PER_MILLION is not None and all(r["tokens"] for r in results):
        cost = sum(r["input_tokens"]*settings.INPUT_USD_PER_MILLION + r["output_tokens"]*settings.OUTPUT_USD_PER_MILLION for r in results)/1e6
    summary = {
        "run_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": settings.GEMINI_MODEL,
        "total_intents": total,
        "passed": passed,
        "failed": failed,
        "success_rate": round((passed / max(1, total)) * 100, 2),
        "constraint_violations": violations,
        "avg_tool_calls": avg_tools,
        "avg_latency_ms": avg_latency,
        "total_tokens": total_tokens,
        "estimated_cost_usd": cost,
        "results": results,
    }

    (RESULTS_DIR / "latest_eval.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    with open(RESULTS_DIR / "latest_eval.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["id", "text", "passed", "constraint_violation", "provider", "execution_mode", "tool_calls", "latency_ms", "tokens", "input_tokens", "output_tokens", "failure_reason"],
        )
        writer.writeheader()
        writer.writerows(results)

    md_lines = [
        "# Twiggy Genie — Automated Evaluation Summary",
        f"- Model: `{settings.GEMINI_MODEL}`",
        f"- Intents Evaluated: {total}",
        f"- Passed: {passed} ({summary['success_rate']}%)",
        f"- Failed: {failed}",
        f"- Constraint Violations: {violations}",
        f"- Avg Tool Calls: {avg_tools}",
        f"- Avg Latency: {avg_latency} ms",
        f"- Estimated USD {cost if cost is not None else 'unavailable (rates or usage missing)'}",
        f"- Total Tokens: {total_tokens}",
        "",
        "| ID | Passed | Violation | Tools | Latency (ms) | Failure Reason |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        md_lines.append(
            f"| {r['id']} | {r['passed']} | {r['constraint_violation']} | {r['tool_calls']} | {r['latency_ms']} | {r['failure_reason'] or '-'} |"
        )
    (RESULTS_DIR / "latest_eval.md").write_text("\n".join(md_lines), encoding="utf-8")

    readme = ROOT_DIR / "README.md"
    marker = "<!-- EVALUATION -->"
    if readme.exists() and marker in readme.read_text(encoding="utf8"):
        before = readme.read_text(encoding="utf8").split(marker)[0]
        readme.write_text(before+marker+"\n"+"\n".join(md_lines[:10])+"\n", encoding="utf8")
    db = SessionLocal()
    try:
        db.add(
            EvaluationRun(
                id=summary["run_id"],
                model_name=settings.GEMINI_MODEL,
                total_intents=total,
                passed=passed,
                failed=failed,
                constraint_violations=violations,
                avg_tool_calls=avg_tools,
                avg_latency_ms=avg_latency,
                total_tokens=total_tokens,
                estimated_cost_usd=cost,
                results_json=results,
            )
        )
        db.commit()
    finally:
        db.close()

    print(f"\nSaved results to {RESULTS_DIR}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--delay", type=float, default=8.0)
    parser.add_argument("--gemini-only", action="store_true")
    args = parser.parse_args()
    asyncio.run(run_evaluation(limit=args.limit, delay_seconds=args.delay, gemini_only=args.gemini_only))
