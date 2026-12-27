# \# Twiggy Genie

# 

# Order food from any MCP-capable assistant (Claude, Cursor, MCP Inspector) or from Genie, Twiggy's own chat, using the same eight tools.

# 

# \*\*Live:\*\* https://twiggey-genie.onrender.com

# (Free hosting sleeps when idle, so the first load can take about 50 seconds.)

# 

# \## What is in here

# 

# | Piece | File | What it does |

# |---|---|---|

# | Commerce core | `core.py` | Users, carts, orders, search filters, ETA, order simulator, and every guardrail |

# | MCP server + REST | `server.py` | Remote MCP at `/mcp` (Streamable HTTP, bearer token per user), auth endpoints, chat and group endpoints |

# | Genie agent | `agent.py` | LLM tool-calling loop with a code-level "user must say yes" gate |

# | Web app | `web/` | Streaming chat, visible tool calls, live cart, order tracking, voice, group-order page |

# | Evals | `evals/run\\\_evals.py` | Runs sample intents end to end and reports the metrics below |

# | Tests | `tests/` | Unit tests plus end-to-end tests through a real MCP client |

# 

# Design details and trade-offs are in \[ARCHITECTURE.md](ARCHITECTURE.md).

# 

# \## Run it locally

# 

# Windows:

# ```

# python -m venv venv

# venv\\Scripts\\activate

# pip install -r requirements.txt

# copy .env.example .env

# notepad .env

# python server.py

# ```

# macOS / Linux:

# ```

# python3 -m venv venv \&\& source venv/bin/activate

# pip install -r requirements.txt

# cp .env.example .env     # then add LLM\_API\_KEY

# python server.py

# ```

# Open http://localhost:8000 (use `localhost`, not `0.0.0.0`).

# 

# `.env` settings: `LLM\\\_API\\\_KEY` (any OpenAI-compatible provider; free Gemini key from aistudio.google.com/apikey), `LLM\\\_BASE\\\_URL`, `LLM\\\_MODEL` (default `gemini-2.5-flash`), `DB` (SQLite file), `PORT`.

# 

# Tests (no LLM key needed):

# ```

# pip install pytest

# python -m pytest

# ```

# Evals (needs `LLM\\\_API\\\_KEY`):

# ```

# python evals/run\_evals.py 25

# ```

# 

# \## Get a test token and connect an MCP client

# 

# Create a fresh user with a profile and get a bearer token:

# ```

# curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":\["peanut"],"city":"Bengaluru","budget":500}'

# ```

# Returns `{"token": "..."}`. `diet` is one of `veg`, `jain`, `eggetarian`, `nonveg`.

# 

# Use it at the MCP endpoint `/mcp` with the header `Authorization: Bearer <token>`.

# MCP Inspector: `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter the URL and the header.

# 

# Tools: `search\\\_restaurants`, `get\\\_menu`, `add\\\_to\\\_cart`, `view\\\_cart`, `preview\\\_order`, `place\\\_order`, `track\\\_order`, `cancel\\\_order`. All have typed input and output schemas.

# 

# Other endpoints: `POST /api/signup`, `POST /api/login`, `PATCH /api/profile`, `GET /api/cart`, `POST /api/chat` (SSE), `GET /api/track/{order\\\_id}`, `POST /api/group`.

# 

# \## Guardrails (enforced in code, not in the prompt)

# 

# \- \*\*Allergens and diet:\*\* dishes that break the user's profile are filtered from search and menus, refused at `add\\\_to\\\_cart`, and checked again at preview and placement.

# \- \*\*Confirmation id:\*\* `place\\\_order` only works with an id from `preview\\\_order` that is real, owned by the caller, unexpired (5 minutes), unused, and tied to an unchanged cart.

# \- \*\*Above Rs 2,000 or above the user's budget:\*\* placement needs an explicit extra confirmation flag. Genie additionally needs the user to say yes twice.

# \- \*\*Genie gate:\*\* `agent.act` refuses `place\\\_order` unless the user's own message was a yes after the latest preview.

# \- \*\*Prompt injection:\*\* restaurant descriptions are never returned by any tool, so injected text cannot reach a model.

# \- \*\*Closed restaurants\*\* cannot take orders. Every cart and order belongs to one user.

# 

# \## Feature status

# 

# | Item | Status |

# |---|---|

# | M1 Auth and profile (signup, login, address/city, diet, allergens, budget) | Done |

# | M2 Commerce API (filters, ETA = prep + distance, lifecycle simulator, closed rules) | Done |

# | M3 MCP server (schemas, per-user auth, confirmation flow) | Done |

# | M4 Genie agent (multi-turn, clarifying question, preview then yes) | Done |

# | M5 Guardrails in code | Done |

# | M6 Evals | Done, results below |

# | G1 Streaming replies with tool-call trace | Done (steps stream; final text arrives whole) |

# | G2 Preference memory ("the usual") | Done |

# | G3 Live order tracking in chat | Done (polling every 4 s) |

# | Bonus: voice in and out | Done (browser speech, use Chrome) |

# | Bonus: Hinglish | Done (Genie replies in the user's language) |

# | Bonus: group orders | Done (share link at `/group/<id>`, valid 24 h) |

# | Bonus: time-of-day and weather suggestions | Done (weather via open-meteo, falls back silently if offline) |

# 

# \## Eval results

# 

# Model `gemini-2.5-flash` (free tier), first 25 sample intents, `python evals/run\\\_evals.py 25`. Raw rows are in `evals/results.json`.

# 

# | Metric | Result |

# |---|---|

# | Task success | 23/25 |

# | Constraint violations (allergen, diet, order without confirmation) | 0 |

# | Average tool calls per intent | 5.7 |

# | Average latency | 31.9 s (includes deliberate 4 s pauses to stay under free-tier limits) |

# | Estimated cost | about $0.11 for 25 intents |

# 

# Both failures were provider `503` errors, not wrong behaviour; retries now cover 429 and 5xx. A first run scored 6/25 because of `429` rate limits, which is why backoff retries were added.

# 

# Limits of these numbers: the success check covers diet, allergens, max total and confirm-before-order. Intents that expect "asks a clarifying question", "refuses or offers an alternative" or "asks again above 2000" are not auto-scored and are marked `unscored` in the results file. The LLM and the free tier vary between runs.

# 

# \## Known limitations

# 

# \- SQLite storage: on free hosting without a persistent disk, accounts and orders reset on restart.

# \- Opening hours are ignored; "closed" means `is\\\_open: false`.

# \- Over raw MCP, the extra-confirmation flag is set by the client's model. Only Genie adds a human-yes gate in code.

# \- Group-order links let anyone with the link add items to the host's cart (the host still has to confirm and place).

# 

# \## AI usage log

# 

# \- Used Claude to generate the first version of the backend, MCP server, agent, web app, tests and docs.

# \- I ran the tests, evals and the app myself and reviewed the guardrail code (`core.py` `place()`, `agent.py` `act()`).

# \- Fixes after my own testing: updated the retired Gemini model name, added retry with backoff for 429/503, trimmed search results sent to the model, switched replies to English by default.

# \- Not used AI for: choosing what to submit, deployment settings, and reading the eval results.

