# Architecture
```mermaid
flowchart LR
  A[Claude / Cursor / Inspector] -- "MCP, Bearer token" --> S
  W[Genie web app] -- "SSE /api/chat" --> G[agent.py + gate] --> C
  S[server.py: /mcp + REST] --> C[core.py: rules + SQLite]
```
**Data model (SQLite):** `users(profile json, cart json)`, `tokens(sha256 hash)`, `previews(id, uid, cart+profile snapshot, expires, used)`, `orders(items, total, placed, cancelled)`. Every query is keyed by the user id derived from the bearer token.

**Guardrails, all in `core.py`:** diet and allergen checks run in search, menu, add_to_cart and again at preview and place (the profile can change). `place_order` needs a confirmation id that is real, owned by the caller, unexpired (5 min), unused (atomic update) and tied to an unchanged cart. Above Rs 2000 it needs an explicit flag. Restaurant descriptions are never returned by any tool, so injected text cannot reach a model.

**Genie gate (`agent.act`):** even a hijacked model cannot call place_order unless the user's own message matched a yes after the latest preview (twice above Rs 2000).

**Order simulator:** status is computed from elapsed time (30 s per step), so it survives restarts and needs no worker.

**Trade-offs:** SQLite for zero setup (use a persistent disk or swap in Postgres); the agent streams steps, not tokens; the high-value flag on raw MCP is set by the client model, and only Genie adds a human-yes gate; opening hours are ignored, only `is_open`.
