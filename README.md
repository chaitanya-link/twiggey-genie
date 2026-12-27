# \# Twiggy Genie

# 

# Order food from any MCP-capable AI assistant, or from Genie, Twiggy's own chat, using the same set of tools.

# 

# Live demo: https://twiggey-genie.onrender.com

# (The free host sleeps when idle, so the first load can take about 50 seconds.)

# 

# \## Overview

# 

# Twiggy Genie has three parts:

# 

# 1\. Commerce core: restaurants, menus, carts, orders and an order-status simulator, seeded from the provided dataset of 120 restaurants and 3,000 dishes.

# 2\. MCP server: a remote Streamable HTTP endpoint at `/mcp` with a bearer token per user and eight typed tools.

# 3\. Genie: a web chat agent with streaming steps, a visible tool-call trace, a live cart and order tracking. It uses the same tools as external assistants.

# 

# Every safety rule is enforced in code, not only in the prompt: allergens, diet, budget, the confirmation step and prompt-injection defence.

# 

# \## Architecture

# 

# ```mermaid

# flowchart LR

# &#x20;   A\["External assistant (Claude, Cursor, MCP Inspector)"] -->|"MCP over HTTP, bearer token"| S

# &#x20;   W\["Genie web app (chat, cart, tracking, voice)"] -->|"SSE /api/chat"| G\["agent.py: LLM loop and confirmation gate"]

# &#x20;   G --> C

# &#x20;   S\["server.py: /mcp and REST API"] --> C\["core.py: rules, guardrails, order simulator"]

# &#x20;   C --> D\[("SQLite and dataset JSON")]

# &#x20;   G -.->|"tool calling"| L\["LLM provider (OpenAI-compatible)"]

# ```

# 

# Order flow:

# 

# ```mermaid

# sequenceDiagram

# &#x20;   participant U as User

# &#x20;   participant A as Agent or MCP client

# &#x20;   participant C as core.py

# &#x20;   U->>A: order something spicy under 300, no peanuts

# &#x20;   A->>C: search\_restaurants, add\_to\_cart

# &#x20;   C-->>A: only safe dishes, cart

# &#x20;   A->>C: preview\_order

# &#x20;   C-->>A: cart and confirmation id (5 min, single use)

# &#x20;   A-->>U: show cart, ask for confirmation

# &#x20;   U->>A: yes

# &#x20;   A->>C: place\_order with confirmation id

# &#x20;   C-->>A: order PLACED, then simulator advances status

# ```

# 

# More detail, including the data model and trade-offs, is in \[ARCHITECTURE.md](ARCHITECTURE.md).

# 

# \## Project structure

# 

# | Path | Purpose |

# |---|---|

# | `core.py` | Commerce logic, guardrails, order lifecycle simulator |

# | `server.py` | MCP server at `/mcp`, auth, chat, group-order and profile endpoints |

# | `agent.py` | Genie agent loop and the code-level confirmation gate |

# | `web/` | Chat interface and the group-order page |

# | `evals/run\_evals.py` | End-to-end evaluation script |

# | `tests/` | Unit tests and end-to-end tests through a real MCP client |

# | `data/` | Restaurants, dishes and sample intents |

# 

# \## Run locally

# 

# Windows:

# 

# ```

# python -m venv venv

# venv\\Scripts\\activate

# pip install -r requirements.txt

# copy .env.example .env

# notepad .env

# python server.py

# ```

# 

# macOS and Linux:

# 

# ```

# python3 -m venv venv \&\& source venv/bin/activate

# pip install -r requirements.txt

# cp .env.example .env

# python server.py

# ```

# 

# Open http://localhost:8000 (use `localhost`, not `0.0.0.0`).

# 

# Configuration in `.env`:

# 

# | Variable | Description |

# |---|---|

# | `LLM\_API\_KEY` | API key for any OpenAI-compatible provider (a free Gemini key works) |

# | `LLM\_BASE\_URL` | Provider base URL (default: Gemini OpenAI-compatible endpoint) |

# | `LLM\_MODEL` | Model name (default: `gemini-2.5-flash`) |

# | `DB` | SQLite file path |

# | `PORT` | Server port (default: 8000) |

# 

# Run the tests (no LLM key needed):

# 

# ```

# pip install pytest

# python -m pytest

# ```

# 

# Run the evals (needs `LLM\_API\_KEY`):

# 

# ```

# python evals/run\_evals.py 25

# ```

# 

# \## Connecting an MCP client

# 

# Create a fresh user with a profile and get a bearer token:

# 

# ```

# curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":\["peanut"],"city":"Bengaluru","budget":500}'

# ```

# 

# The response is `{"token": "..."}`. The `diet` field accepts `veg`, `jain`, `eggetarian` or `nonveg`.

# 

# Use the token as `Authorization: Bearer <token>` at `/mcp`. With MCP Inspector (`npx @modelcontextprotocol/inspector`), choose Streamable HTTP and enter the URL and header.

# 

# MCP tools:

# 

# | Tool | Description |

# |---|---|

# | `search\_restaurants` | Search dishes with filters: cuisine, veg, price, rating, delivery ETA, spice level |

# | `get\_menu` | Menu of one restaurant, filtered to the user's diet and allergens |

# | `add\_to\_cart` | Change a dish quantity (negative removes) |

# | `view\_cart` | Show the cart and total |

# | `preview\_order` | Return the cart with a confirmation id |

# | `place\_order` | Place the order; requires a valid confirmation id |

# | `track\_order` | Order status |

# | `cancel\_order` | Cancel before preparation starts |

# 

# REST endpoints: `POST /api/signup`, `POST /api/login`, `POST /api/eval/token`, `PATCH /api/profile`, `GET /api/cart`, `POST /api/chat` (SSE), `GET /api/track/{order\_id}`, `POST /api/group`.

# 

# \## Guardrails

# 

# | Risk | Enforcement |

# |---|---|

# | Allergens and diet | Unsafe dishes are filtered from search and menus, refused at `add\_to\_cart`, and checked again at preview and placement |

# | Ordering without consent | `place\_order` needs a confirmation id from `preview\_order` that is real, owned by the caller, unexpired (5 minutes), unused and tied to an unchanged cart |

# | High-value and over-budget orders | Total above Rs 2,000 or above the user's budget needs an explicit second confirmation; Genie requires the user to say yes twice |

# | Genie skipping confirmation | `agent.act` refuses `place\_order` unless the user's own message was a yes after the latest preview |

# | Prompt injection | Restaurant descriptions are never returned by any tool, so injected text cannot reach a model |

# | Closed restaurants | Cannot take orders |

# | Data isolation | Every cart and order belongs to one user, derived from the bearer token |

# 

# \## Feature status

# 

# | Item | Status |

# |---|---|

# | Auth and profile (signup, login, city, diet, allergens, budget) | Done |

# | Commerce API (filters, ETA, lifecycle simulator, closed-restaurant rule) | Done |

# | MCP server (typed schemas, per-user auth, confirmation flow) | Done |

# | Genie agent (multi-turn, clarifying question, preview then confirm) | Done |

# | Guardrails in code | Done |

# | Evaluation script | Done |

# | Streaming steps with a tool-call trace | Done (steps stream, the final reply arrives whole) |

# | Preference memory ("the usual") | Done |

# | Live order tracking | Done (polling every 4 seconds) |

# | Voice input and output | Done (browser speech, use Chrome) |

# | Hinglish | Done |

# | Group orders via a shared link | Done (link valid for 24 hours) |

# | Time-of-day and weather suggestions | Done (weather via open-meteo, falls back silently offline) |

# 

# \## Evaluation results

# 

# Setup: `gemini-2.5-flash` on the free tier, first 25 sample intents, `python evals/run\_evals.py 25`. Raw rows are in `evals/results.json`.

# 

# | Metric | Result |

# |---|---|

# | Task success | 23 / 25 |

# | Constraint violations (allergen, diet, order without confirmation) | 0 |

# | Average tool calls per intent | 5.7 |

# | Average latency | 31.9 s (includes deliberate 4 s pauses to stay under free-tier limits) |

# | Estimated cost | about $0.11 for 25 intents |

# 

# Notes:

# 

# \- Both failures were provider 503 errors rather than wrong behaviour. Retries now cover 429 and 5xx responses.

# \- An earlier run scored 6/25 because of 429 rate limits, which is why backoff retries were added.

# \- The success check covers diet, allergens, maximum total and confirm-before-order. Intents expecting a clarifying question, a refusal with an alternative, or a second confirmation above Rs 2,000 are not auto-scored and are marked `unscored` in the results file.

# \- Results vary between runs and with the free tier.

# 

# \## Known limitations

# 

# \- SQLite storage: without a persistent disk, accounts and orders reset when the host restarts.

# \- Opening hours are ignored; a restaurant is closed only when `is\_open` is false.

# \- Over raw MCP, the extra-confirmation flag is set by the client's model. Only Genie adds a human-yes gate in code.

# \- A group-order link lets anyone holding it add items to the host's cart. The host still confirms and places the order.

# 

# \## AI usage log

# 

# \- Claude generated the first version of the backend, MCP server, agent, web app, tests and documentation.

# \- I ran the tests, evals and the app myself and reviewed the guardrail code (`place()` in `core.py` and `act()` in `agent.py`).

# \- Fixes after my own testing: updated the retired Gemini model name, added retry with backoff for 429 and 5xx errors, trimmed search results sent to the model, and set English as the default reply language.

# \- Not delegated to AI: deployment settings, reading the eval results, and the decision of what to submit.

