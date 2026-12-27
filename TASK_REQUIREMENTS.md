# AccioJob Round 2 task extract

Build a dataset-backed simulated commerce service, a per-user MCP server, and a web agent using the same tools. These are the acceptance checks from the supplied brief.

| Area | Marks | Required evidence |
|---|---:|---|
| M1 | 10 | Sign up, login, address, city, diet, allergens, budget, per-user carts and orders. Test a fresh eval token for veg, jain, eggetarian or nonveg. |
| M2 | 15 | Search by cuisine, diet, price, rating and ETA. Show menus, cart, closed-store rejection, preview, checkout, tracking and cancellation. |
| M3 | 20 | Typed MCP schemas, Streamable HTTP /mcp, bearer isolation, eight exact tools listed in README, expiry and confirmation validation. Demonstrate with a real client. |
| M4 | 20 | Natural language, one focused clarification, quantity edits, substitutions, preview and explicit yes. Show the live cart and tool trace. |
| M5 | 15 | Enforce diet, allergens, budgets and extra confirmation above ₹2,000. Ignore injected restaurant text. Expect 15 hidden ordering tasks. |
| M6 | 10 | Run 25 or more of the 40 official intents. Publish actual success, violations, mean calls, latency and cost in README. |
| Engineering | 10 | Working deployed links, clean public code, tests, setup instructions, feature status, test access, AI log and architecture. |

Good-to-have features include streaming traces, preference memory and tracking updates in chat. Live bonuses include speech, Hinglish, shared groups and time or weather suggestions. Up to 30 bonus points, capped at 100 project points. Round 2 weighs the project and AI walkthrough equally.

## Submission checks

- Deadline in supplied brief is 27 December 2026 at 11:59 PM IST. Links lock after submission. Maintain uptime through 31 January 2027.
- Verify the public repository was created after unlock and check the organizer’s five-day commit condition. No history is included here. Ask the organizer about a short history and never manufacture commits.
- Integrate reviewed source into the existing Git checkout, preserving its .git directory. Exclude generated secrets, local databases and environments. Inspect staged changes and history before pushing.
- Verify the hosted UI in incognito, use an external MCP client against HTTPS, and rerun live evaluations before making claims. Include both URLs and three truthful lines under 600 characters.
- Review the code and disclosure before confirming authorship or understanding.

## Draft three-line description

Twiggy Genie serves 120 simulated restaurants and 3,000 dishes through a FastAPI backend and authenticated MCP tools.  
The React app supports manual ordering and a Gemini-powered agent with visible tool calls, cart previews and delivery tracking.  
Backend checks enforce dietary, allergen, budget and confirmation rules, including an extra approval above ₹2,000.
