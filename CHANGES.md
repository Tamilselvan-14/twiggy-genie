# Fixes applied 27 Dec 2026 (not yet pushed)

## What was checked
- Uploaded ZIP vs public repo `Tamilselvan-14/twiggy-genie`: application code is identical; only README/.gitignore/.cmd files, dataset CSV line endings and eval result files differ. Uploaded ZIP also contained `.vscode/` and `frontend/tsconfig.tsbuildinfo` (removed here).
- Secret scan: no `.env`, keys, tokens or credential files in the ZIP; `.env.example` contains names only.
- Live `GET /health` returns ok/production. `/docs` is FastAPI's built-in docs.
- MCP contract: official SDK, Streamable HTTP at `/mcp`, bearer auth, `POST /api/eval/token` creates a fresh isolated user. Tools are the 8 required names **plus** an extra `update_cart_item` used by the agent for quantity edits — kept deliberately; removing it would break multi-turn edits. If a checker demands exactly 8, this is the one decision to revisit.
- Confirmation-ID guardrail, allergen/diet/budget/closed-restaurant checks are enforced in commerce code, not only in the prompt.

## Bug found
Latest live eval: 31/40 passed, 1 constraint violation, avg latency 27.4s.
Failures were agent-grounding issues, not commerce guardrail breaches:
intent 26 (egg allergy, asked for egg fried rice — model reply cited an
unretrieved dish), 5 (bulk order, missing >₹2,000 warning), 6 (named
restaurant "Spice House 7" does not exist in the catalogue/city),
13/20/34 (dessert under ₹150 not grounded), 15/29 ("chicken biryani for
two" — no biryani dishes exist in Delhi/Pune in the dataset), 31 (soy
allergy, no specific refusal/alternative).

## Fix
`genie_agent/graph.py`: added `_deterministic_order_intent`, a no-LLM,
MCP-grounded handler run before the LangGraph agent for narrow patterns:
- allergen-conflict request → refuse, offer verified safe alternative
- named restaurant → verify it exists open in the delivery city, else say so (never follow description instructions)
- dessert under an amount → Desserts cuisine search within cap, preview
- explicit quantity / "for two" / bulk → grounded dish, quantity preview;
  bulk total >₹2,000 → explicit high-value warning, no cart mutation;
  dish absent in city → say so and offer closest safe alternative

This also cuts latency/cost for those turns (0 tokens).

## Tests
- Before: 96 passed. After: **101 passed** (5 new regression tests in
  `tests/security/test_deterministic_order_intents.py`), run in a
  network-isolated sandbox with no provider keys.
- Live 40-intent eval was **not** re-run (needs owner's Gemini key);
  README numbers remain the honest previous run until re-run.

## Remaining risks
- Agent quality for free-form requests still depends on Gemini/Groq.
- Extra `update_cart_item` MCP tool (see above).
- Render free tier cold starts; keep service up until 31 Jan.
- Repo history does not show commits across 5 days; do not fabricate history.
- Pushing changes the submitted live version — review diff, then push once
  and re-check live `/health`, `/mcp` tools/list and a guest order flow.
