# Showcase verification

62 automated tests passed locally on Linux, including 15 independently written scenarios through an HTTP MCP client. These cover allergen aliases, dietary exclusions, wrong city, closed kitchens, budget limits, injected catalogue text, stale confirmations, high-value approval and replay. The remaining tests include the catalogue, group flow, transactional replacements, menu pricing, scripted chat and confirmation rules.

The React build succeeded. Headless Chromium used a fresh test account at each of 390px and 1280px widths. Both runs compared replacements, swapped an item, previewed the total and created exactly one simulated order. No JavaScript page errors were observed. The UI tests ran against localhost.

Run python run.py --test for the suite. CheckMCP.cmd selects the 15 additional cases. The test files and commands are included. This report does not claim any official hidden test result, live provider result, deployed availability, or Windows execution. Voice testing used a simulated microphone and stub response in the previous review.

## Earlier revision history

# Reviewed package verification

The revised code passed 40 local tests on Linux. Twelve additional cases in tests/security/test_delivery_constraints.py cover list parsing, eligibility, menu and cart filtering, delivery city, budget edits, invalidation of previews, MCP checks and evaluation evidence. No private API key was used.

| Reproduction | Revised behaviour |
|---|---|
| Bengaluru user tries Chennai dish D0126 | Add and empty preview rejected |
| No peanuts or dairy, then add dairy dish D0151 | Rejected by commerce |
| ₹250 followed by a new explicit cap of ₹300 | Active limit becomes ₹300 within the profile ceiling |
| Generic refusal for prawn curry | Grader records failure |

A separate local check examined 720 dish results from 24 combinations of city and diet, with peanut excluded. The updated frontend built successfully. Headless Chromium covered registration, changing city to Chennai, checking the budget display, simulated microphone input with a mocked response and chat widths of 320, 390 and 768 pixels.

Still pending are actual provider evaluations, live voice verification, Windows launcher verification, public hosting and the external client check. These local tests do not predict hidden test scores.

## Earlier package checks


- Built the React and TypeScript app with Node 24 and included its production assets.
- Ran the isolated Python test suite on Linux with Python 3.12. All 28 tests passed.
- Opened the app in headless Chromium, registered a new local account, loaded restaurant listings and opened Genie. Checked chat widths of 320, 390 and 768 pixels without horizontal page overflow.
- Verified the Chromium checkout path from the restaurant menu through add, preview, simulated placement and the order events connection.
- Chromium captured simulated microphone audio. The client submitted a WAV file to a mocked transcription endpoint and placed its reply in the input for review. This does not verify the provider, a real microphone or playback.
- A live model evaluation, Windows execution and public deployment remain unverified. See README for evaluation and startup steps.

## Previous baseline checks



Reviewed against [the supplied task](TASK_REQUIREMENTS.md). No numerical competition score is claimed.

| Check | Evidence and outcome |
|---|---|
| Clean dependencies | Linux Python 3.12 virtual environment installed root requirements. Removed unconditional pywin32, converted the list to UTF-8 and added missing email-validator. |
| Backend and MCP | 28 passed in a clean environment. Tests use fresh temporary SQLite and isolated variables. The original suite includes a real local HTTP MCP client with bearer authentication, discovery, all eight tools and cancellation. The revised test also checks output schemas and the exact /mcp URL. |
| Regression tests | tests/security/test_revision.py covers budget ceilings, stale profile, approval, double approval, group transfer and limits, streaming, production secret validation and rejecting empty evaluation evidence. Scripted model responses in tests isolate orchestration from Gemini. |
| Catalogue | 120 restaurants, 3,000 dishes and 40 intents. Existing seed tests check idempotence. |
| Web build | npm ci and npm run build succeeded with Node 24. Vite warned about a JavaScript bundle larger than 500 kB. Consider lazy-loading analytics later. |
| Browser | Headless Chromium against the Python launcher. Registered an isolated test user, added a dish, previewed, placed and observed PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED using five-second simulator stages. Orders page width checked at 390 pixels. |
| Live Gemini and M6 | Pending. No private key was used. A unit test verified that a generic empty-cart reply fails all 40 sample tasks. This negative control is not a live evaluation. |
| Remote | No public deployment, Inspector session, Windows execution, Docker engine or PostgreSQL test was performed. GitHub history and uptime were not verified. |

## Changes to try

- Compare up to three dishes in one restaurant menu. Category filters now use actual catalogue cuisines. The meal builder looks for a complete set of distinct dishes and reports when the requested quantity is unavailable.
- Use Profile to access the evaluation dashboard, your own guardrail events and MCP connection guide. The evaluation panel is empty before a run in that database.
- Open chat history, view streamed text and tool events, and resume a conversation. The cart is shared across chats. Only the current valid preview can be consumed.
- Create a group, share the link and have a second authenticated account join. Members use IDs shown on dish cards from one restaurant. Refresh, review individual contributions, then transfer to the owner's empty cart and checkout. Transferring closes that group. Create a new group for further edits.
- Test microphone permissions, Hinglish, Tamil, Tanglish, voice playback, real Gemini tool selection and weather on your target browser. These integrations depend on browser, model or network support. Weather shows Unavailable on request failure.

## Remaining gates

Run at least 25 real evaluation tasks and review the resulting README metrics, inspect a real failure and retest it, check HTTPS with a remote MCP client, verify login and streaming in incognito, and confirm repository eligibility. No live score is inferred from local tests. See README for commands.
