# Twiggy Genie
Order food from any MCP assistant or from Genie, Twiggy's own chat. Live: _add URL_.

## Run
```
cp .env.example .env     # add LLM_API_KEY
pip install -r requirements.txt && python server.py   # http://localhost:8000
pip install pytest && python -m pytest                # unit tests, no LLM needed
python evals/run_evals.py 30                          # needs LLM_API_KEY
```
## Test token and MCP
`curl -X POST localhost:8000/api/eval/token -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'` returns `{"token": "..."}`.
Use it as `Authorization: Bearer <token>` at `/mcp` (Streamable HTTP). MCP Inspector: `npx @modelcontextprotocol/inspector`.
Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.

## Feature status
Done: M1-M6, G1, G2 (usual order from past orders), G3 (polling), profile editing, Hinglish replies, time-of-day suggestions. Bonus: voice in and out (browser speech, use Chrome), group orders (button gives a /group/<id> link friends use to add dishes), weather-aware suggestions (open-meteo).

## Eval results
_Paste the summary printed by `python evals/run_evals.py` (also in evals/results.json)._

## AI usage log
Claude wrote the first draft of all code and docs. I reviewed it and run the tests and evals myself. Edit this honestly.
