# Three-minute Twiggy Genie demonstration

Use a fresh Bengaluru account with a vegetarian diet, peanut exclusion and a ₹500 limit. Use a simulated address. Verify these steps on the live URL before presenting. Keep credentials and bearer tokens off screen.

## 0–45 seconds · Explain a decision

Search for Chaat Hub 1, open its menu and add the ₹343 Mysore Masala Dosa (D0001). Open Cart → Compare alternatives. Show a cheaper option, its listed allergens and the new total. Swap, then preview. Explain that a failed replacement rolls back and a successful edit invalidates any older approval. Point to the itemized receipt, delivery estimate and expiry time. Cancel the preview and clear the cart.

## 45–105 seconds · Follow a conversation

In a new chat ask “Find spicy vegetarian food under ₹300, no peanuts or dairy, within 30 minutes.” If nothing matches, demonstrate relaxing a constraint explicitly. Ask “make it two” after choosing an item. Check the combined total. Expand the tool trace. Show that approving an addition and approving checkout are separate. Verify the preview before consenting to a simulated order. Track its progress.

## 105–150 seconds · Demonstrate a failure path

Show CheckMCP.cmd results. Open tests/integration/test_phase3_mcp_server.py and explain one scenario. For example, the replay case submits a valid confirmation twice and checks that the second attempt fails and exactly one order exists. The 15 scenarios are independent practice tests. The organiser controls its private suite.

## 150–180 seconds · Discuss evidence and trade-offs

Show a genuine evaluation run in README.md. Pick an actual failure and discuss expected behaviour, observed behaviour, change and retest. If no model failures were observed, say so and separately discuss the historical multiple-allergen bug in docs/WALKTHROUGH.md. Explain how you used AI tools and which decisions you personally reviewed. Never present a simulated result as live evidence.

## Before submission

- Run Evaluate.cmd using your local key and configured rates. Read failed rows in evaluations/results/latest_eval.md and verify the README metrics.
- Review docs/AI_USAGE_LOG.md and record your own contributions accurately.
- Check that the public repository includes source, lockfile, tests, README.md and ARCHITECTURE.md. Keep credentials, private databases and local environments out of Git and its history.
- Open the public HTTPS URL in a private browser. Test signup, the cart, Genie, and at least one bonus feature. Connect MCP Inspector to the public /mcp using the README token procedure.
- Keep the service running through the required date. Verify both links before submitting.
