# Walkthrough rehearsal

1. Show how a fresh profile becomes a bearer token. Explain why the server uses its authenticated identity for every cart, confirmation and order.
2. Search for a vegetarian meal under ₹300 and inspect the tool trace. Check the catalogue ID, total and ETA. Ask “make it two” and check that total constraints still hold.
3. Ask “something nice” in a fresh chat. The model should ask one focused question when information is insufficient. This is model behavior, so verify it live.
4. Show the cart preview. Explain that the model cannot call place_order directly in Genie. A separate approval turn uses the stored ID. Edit a cart after preview to demonstrate rejection. Show the additional warning for totals above ₹2,000 on an appropriately budgeted profile.
5. Explain why raw descriptions stay out of the agent's tool results. Point to diet and allergen enforcement in backend/app/guardrails/service.py.
6. Walk through one real evaluation failure. A verified problem in the old evaluator was accepting a generic answer when no constraint was violated. The new negative-control test rejects this for every supplied intent. That is an evaluator regression, not a Gemini result. Capture one actual live model failure, expected outcome, observed behavior, correction and rerun evidence before the interview.

## Concrete local regression to reproduce

With a Bengaluru vegetarian test account without saved allergens, try “No peanuts or dairy please”. Previously D0151 could be added because the parser only recognized the first exclusion. The list parser now records both exclusions. Filtering happens during discovery and again in the server during cart edits, preview and placement. An existing conflicting item blocks checkout. See tests/security/test_delivery_constraints.py. This is a local regression, separate from the live evaluation failure the interview asks about.

For the live run, choose a failed row from evaluations/results/latest_eval.md, then repeat that prompt with its profile from data/twiggy_genie_v1/intents.json. Record the observed tool calls and reply, explain the underlying cause, and compare results after a correction. If no failures are observed, report that honestly.
