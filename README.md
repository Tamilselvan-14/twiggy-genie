# Twiggy Genie

A simulated food-ordering service for the AccioJob India AI Open. One FastAPI application serves React, the commerce API, authenticated Streamable HTTP MCP and a LangGraph agent. The supplied catalogue has 120 restaurants and 3,000 dishes across six cities. Images are illustrative. All orders are simulated.

- **Live Deployment**: https://twiggy-genie-gfdi.onrender.com
- **GitHub Repository**: https://github.com/Tamilselvan-14/twiggy-genie
- **Public MCP Endpoint**: `https://twiggy-genie-gfdi.onrender.com/mcp` (Streamable HTTP + Bearer token from `POST /api/eval/token`)

## Feature status

| Area | Status |
|---|---|
| Auth + profile (diet, allergens, budget, city) | Done |
| Commerce API (search, menu, cart, preview, order lifecycle simulator) | Done |
| MCP server at `/mcp` (official SDK, Streamable HTTP, bearer auth) | Done — 8 required tools plus extra `update_cart_item` for quantity edits |
| `POST /api/eval/token` fresh isolated eval user | Done |
| Genie agent (LangGraph + Gemini, Groq fallback) | Done — needs provider key in env |
| Guardrails in code (allergen/diet/budget/closed/confirmation ID/high-value) | Done |
| Evals (40 intents) | Done — honest latest result below; re-run after changes |
| Streaming chat + tool traces, live tracking | Done |
| Voice, group orders, weather/time suggestions | Bonus, partial |

Test login: there are no shared credentials. Create an account in the UI with a fresh test email, or get an isolated token from `POST /api/eval/token` (see MCP section below).

## What to try

- Open the cart and choose **Compare alternatives**. Review the price difference, spice, rating and allergen labels before replacing the full quantity. Failed replacements leave the original cart intact.
- Inspect the itemized checkout receipt. An expired preview can be refreshed, and a changed cart requires new approval.
- On Windows, CheckMCP.cmd runs 15 original scenarios through the official SDK against an isolated local HTTP server. No provider key is required. Use Evaluate.cmd for the separate live model evaluation.
- Read [the three-minute demo](docs/INTERVIEW_DEMO.md) for a reproducible walkthrough and [the verification report](FINAL_VERIFICATION_REPORT.md) for limitations.

## Run on Windows

1. Extract the entire ZIP into a fresh folder, for example D:\TwiggyGenie-Showcase. Keep the existing Git checkout and private files separate.
2. With Python 3.13 on PATH, double-click **Start.cmd** or open PowerShell in the folder containing run.py and run `python run.py`. First start needs internet for Python packages. Allow installation to finish. The launcher creates .venv and a private .env, seeds SQLite and starts the server. The compiled UI is included.
3. Once startup completes, open http://127.0.0.1:8000 and select **Create Account**. Use a fresh test email such as yourname@example.com and a private password. Use the same details to sign back in. There are no shared test credentials. Choose a city, diet, allergens and budget. Add your address in Profile.
4. Test manual checkout from Home → + ADD → Cart → Preview & Confirm Order → Place Simulated Order. Orders shows the delivery simulation. Above ₹2,000 review the warning and confirm again. Set a higher profile budget first to test that case.
5. Press Ctrl+C to stop. Run Start.cmd again to restart.

For real AI chat, stop the server, open the generated .env (not .env.example), set GEMINI_API_KEY locally and set GEMINI_MODEL to a tool-calling model available on your account. Restart. The default is an example and model availability varies. Never share this file. If previous credentials were exposed, rotate them. Manual browsing and MCP work without Gemini. Optional Groq fallback can be enabled in .env with GROQ_API_KEY, GROQ_MODEL=qwen/qwen3.8-27b, and GROQ_FALLBACK=true (see [Groq backup](docs/GROQ_BACKUP.md)).

Try “Order spicy vegetarian food under ₹300 within 30 minutes, no peanuts”, then “make it two”. Inspect the current preview before replying “yes”. A new request invalidates the pending chat approval. If needed use Cart → Clear & reset limits and New chat. A profile budget is a hard ceiling. An explicit new amount like “under ₹300” revises the temporary cap within the profile budget. Change delivery city and address in Profile before switching cities. Specify diet and allergies in Profile because free-text recognition is limited. Allergen labels reflect the supplied simulation only.

## Voice and chat

Genie has one microphone button. Allow access, speak, then select **Stop & Review**. The browser converts your recording to mono WAV and sends it through the authenticated server to Gemini for transcription. Recording stops at 45 seconds. Cancel discards the active recording. Check the text and press Send. Placing an order still requires a separate preview and approval. The optional speaker uses the device’s voice. Microphone access needs localhost or HTTPS and a supported browser. Both transcription and AI chat need a working key and model. The default gemini-3.5-flash-lite was selected based on the project owner's successful text request. Audio access may differ.

The compiled web app includes formatted assistant messages, a restaurant search button, quick filters, menu comparison, meal planning and group ordering. Profile preferences still apply. For a clean install, use the generated .env and enter only your own settings. The archive excludes private databases and keys. Old accounts and order history remain in the original installation.

## Development and verification

Run these commands from the project root. The first installs and seeds without starting a server. Stop the app before rebuilding.

```powershell
python run.py --setup
python run.py --test
python run.py --build
```

The rebuild uses Node.js 24 and npm ci. For live frontend editing run `npm run dev` in frontend while the backend runs. Open http://localhost:5173 for Vite. The normal launcher needs only port 8000. A Git checkout without frontend/dist triggers an automatic rebuild.

The test suite uses an isolated temporary SQLite database and disables live Gemini calls. See [verification](FINAL_VERIFICATION_REPORT.md) and [requirements](TASK_REQUIREMENTS.md). The project includes a local single-service Dockerfile. Docker Compose runs a local PostgreSQL demo after .env has been generated. Use `docker compose up --build` instead of the local server. Do not reuse the demonstration database password for public hosting.

## Test an external MCP client

Obtain a fresh, isolated test user with PowerShell. Replace the base URL for a deployed installation.

```powershell
$base = "http://127.0.0.1:8000"
$body = @{ diet="veg"; allergens=@("peanut"); city="Chennai"; budget=500 } | ConvertTo-Json
$testUser = Invoke-RestMethod -Uri "$base/api/eval/token" -Method Post -ContentType "application/json" -Body $body
$testUser.token | Set-Clipboard
```

Connect MCP Inspector in Streamable HTTP mode to http://127.0.0.1:8000/mcp. Set the Authorization header to Bearer followed by a space and the clipboard token. Clear the clipboard after use. Initialize, list tools and call them in sequence with actual returned IDs.

- search_restaurants with city and max_price, then get_menu with restaurant_id.
- add_to_cart with dish_id and quantity, then view_cart. Extra tool update_cart_item uses zero to remove an item.
- preview_order returns preview.confirmation_id. Display the preview and obtain explicit approval.
- place_order takes confirmation_id. First call with high_value_confirm false. On high_value_confirmation_required show the warning, obtain a second user approval, then resend with true. The client is responsible for obtaining actual human approval.
- track_order and cancel_order take order_id. Cancellation is limited to PLACED and ACCEPTED.

The web agent invokes the same SDK registry in process. The integration test starts an actual local HTTP server and uses the official SDK client. API documentation is at /docs.

## Run official evaluations

On Windows after setup, double-click Evaluate.cmd and confirm to run all 40 scenarios. The equivalent PowerShell instructions follow. Set GEMINI_API_KEY and GEMINI_MODEL first. Run locally with a separate test database. This contacts Gemini and may incur charges. To estimate cost set INPUT_USD_PER_MILLION and OUTPUT_USD_PER_MILLION to current rates for your account and model. The estimate uses reported token usage and excludes unreported costs. Missing usage or rates appear as unavailable.

```powershell
python run.py --setup
$env:DATABASE_URL = "sqlite:///./evaluation.db"
.\.venv\Scripts\python.exe evaluations\run_evals.py --limit 40 --delay 8
Remove-Item Env:DATABASE_URL
```

Use --limit 25 for the official minimum. Results are saved under evaluations/results as JSON, CSV and Markdown. Each completed run updates the end of this README. To view the dashboard in Profile, launch against the same database as the run. Automated checks include task evidence, approval, profile compatibility, budget, clarification, refusal, high-value warnings and restaurant grounding. Text grading is heuristic. Review failures and ambiguous replies manually. The 40 supplied inputs are single-turn cases. Separate tests cover multi-turn approval. A passing score does not certify hidden-test success.

## Deployment

Use the Dockerfile with persistent PostgreSQL, DATABASE_URL using postgresql+psycopg://, APP_ENV=production, a private random JWT_SECRET of at least 32 characters, model settings, HTTPS and CORS_ORIGINS restricted to the actual site. Start one replica before scaling. Configure proxy streaming without buffering and rate limits for registration, evaluation accounts and model requests. Do not expose the local Compose database. Test /health, /api/eval/token, /mcp, signup, chat, tracking and checkout on the final URL. Document your public URL and test login procedure before submitting.

See [architecture](ARCHITECTURE.md), [AI assistance](docs/AI_USAGE_LOG.md) and [walkthrough](docs/WALKTHROUGH.md).

## Most recent live evaluation
<!-- EVALUATION -->
# Twiggy Genie — Automated Evaluation Summary
- Model: `gemini-3.5-flash-lite`
- Intents Evaluated: 40
- Passed: 31 (77.5%)
- Failed: 9
- Constraint Violations: 1
- Avg Tool Calls: 3.7
- Avg Latency: 27385.54 ms
- Estimated USD unavailable (rates or usage missing)
- Total Tokens: 567051
