# Twiggy Genie architecture

```mermaid
flowchart TD
    Web[React UI] --> API[FastAPI routes]
    API --> Agent[LangGraph and Gemini]
    Agent --> SDK[In-process MCP SDK client]
    SDK --> Tools[Typed MCP tools]
    Remote[External MCP client] --> HTTP[Bearer authenticated /mcp]
    HTTP --> Tools
    Tools --> Commerce[Commerce services]
    API --> Commerce
    Commerce --> Validate[Diet, allergens, budget and confirmation]
    Commerce --> Store[(SQLite or PostgreSQL)]
    Store --> Status[Timestamp simulator]
    Status --> Events[Authenticated order SSE]
    Events --> Web
```

## Identity and data

The FastAPI lifespan and seed script initialize the schema. initialize_schema applies additive column upgrades to the original carts and conversations tables. Back up any existing database before use. Restaurant and dish IDs remain the original strings. The seed script inserts missing IDs. It does not overwrite existing catalogue data.

- users owns user_profiles, carts, conversations, orders and guardrail_events. Argon2 verifies passwords. JWT subject determines identity. The evaluation route issues a fresh user for each request.
- restaurants owns dishes. carts owns cart_items referencing dishes. Monetary amounts are whole rupees. One restaurant per cart. ETA uses maximum prep plus travel from Haversine distance, a configurable speed and a five-minute minimum. Missing coordinates use a city centroid.
- order_confirmations stores a user, cart version, item and constraint hash, snapshot, expiry and consumption time. orders has a unique confirmation reference. order_items preserves prices. order_status_history records elapsed-time transitions.
- conversations holds the current budget and pending approval. messages retains text and sanitized tool traces. The agent receives recent history and learned preferences. Group orders have members and contributions. Evaluation runs store aggregate metrics and scenario results.

## Checkout

```mermaid
sequenceDiagram
    participant U as User
    participant G as Genie
    participant M as MCP
    participant D as Commerce
    G->>M: preview_order
    M->>D: Validate current cart and issue ID
    D-->>G: Preview and expiring ID
    G-->>U: Items, total and ETA
    U->>G: Yes
    G->>M: place_order with saved ID
    opt Total exceeds ₹2,000
        M-->>G: Additional confirmation required
        G-->>U: Show warning
        U->>G: Yes again
        G->>M: Retry with same ID and approval flag
    end
    M->>D: Revalidate and claim cart version
    D-->>G: Order ID and status
```

Genie withholds placement from the model. Its authenticated approval handler consumes a pending preview on a separate turn. The external client must collect human approval. A server can validate call order and IDs but cannot see an external client's human interaction. Direct and group checkout use the owner's normal cart. Transfer freezes group selections, checks participants and the owner, then requires normal preview and approval. Group splits are estimates, with no payment processing.

## Trade-offs

An in-process MCP registry avoids internal HTTP cost while remote SDK tests exercise Streamable HTTP separately. Raw restaurant descriptions stay in the seed database. The public summary uses cuisine and city, so a description cannot direct the agent. Profile checks are deterministic. Additional free-text constraints use limited phrase recognition alongside the LLM. Store important restrictions in Profile.

SQLite and a bundled React build simplify local startup. Prefer PostgreSQL and controlled migrations before multiple production replicas. The simulator derives state on reads and SSE polls without a background queue. The chat UI uses bearer-authenticated fetch streams. Browser local storage makes tokens accessible to page scripts. Restrict scripts, use HTTPS and avoid shared devices. Logout clears the local session. Tokens expire rather than being revoked immediately.

## Delivery and temporary constraints

Home uses the saved delivery city. Profile edits invalidate previews, and commerce checks each restaurant against the saved city. Shared orders are intended for members in the same city. Saved dietary restrictions apply alongside recognized temporary exclusions. The parser covers common list patterns and cannot understand every natural-language expression. Store important exclusions in Profile.

An explicit budget phrase in the authenticated chat request can update the per-order limit up to the profile ceiling. A model tool argument alone cannot increase it. Changes increment the cart version and require another preview. The evaluator compares cited dish IDs with retrieved menus or cart items, checks refusals for a relevant reason and counts provider errors as failures. This heuristic still requires review.

## Replacing a cart line

The comparison panel requests compatible dishes from the current restaurant. It excludes items already in the cart and estimates the new total for the existing quantity. The server receives only a choice, a line ID and the cart version. POST /api/cart/items/{item_id}/swap resolves ownership and dish price, updates the line and version in a transaction, then validates the entire cart. A violation rolls back the change. The new version prevents checkout with a preview of the original items. The eight required MCP tools retain their original names.

The preview receipt combines profile exclusions with temporary chat exclusions. Its countdown is informational. The server checks expiry, identity, cart state and high-value approval independently.

## Recommendation validation and provider fallback

- **Programmatic recommendation validation**: `genie_agent/validator.py` checks every `Dxxxx` dish ID in the model's final text against `get_menu` and cart tool outputs from the current turn, verifying dish name pairing, price, diet, allergens, and active budget. Unverified or mismatched IDs are stripped and replaced with verified safe menu options (or a clear explanation if none exist).
- **Provider fallback and rate-limit intelligence**: `genie_agent/provider_manager.py` centralizes `LLM_PROVIDER` selection (`gemini` or `groq`), concurrency semaphores, request pacing, `Retry-After` parsing (numeric and HTTP-date), error classification (permanent `401`/`403`/`404`/`400` vs. recoverable `429`/`5xx`/timeouts), and temporary cooldowns. When Gemini enters cooldown or fails pre-write, `genie_agent/graph.py` switches to `genie_agent/groq_backup.py` (`qwen/qwen3.8-27b`) while preserving conversation history, profile constraints, budget, retrieved menus, and cart state without replaying write calls. No OpenAI key is required.
- **Deterministic cart & weather caching**: Unambiguous cart/quantity/preview commands (`make it two`, `keep it as one`, `show my cart`, `preview my cart`, `remove this item`) execute directly via MCP tools without LLM round-trips, preserving `conv.pending` when a budget-violating edit is rejected. `backend/app/api/features.py` caches Open-Meteo weather responses per city for 10 minutes with a single transient retry and stale-cache fallback.
- **Production deployment (Render + Neon PostgreSQL)**: `backend/app/database/session.py` bounds non-SQLite connection pools (`pool_size=5`, `max_overflow=5`, `pool_recycle=300`, `pool_pre_ping=True`) for Render's 512 MB free tier and Neon serverless PostgreSQL. Free-tier instances may experience cold starts and external provider rate limits.
