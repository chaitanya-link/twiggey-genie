import json, os, uvicorn, agent
from pydantic import BaseModel
from mcp.server.fastmcp import FastMCP, Context
from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, FileResponse, StreamingResponse
import core

class Dish(BaseModel):
    id: str; name: str; price: int; veg_type: str; spice_level: int; allergens: list[str]
    rating: float; restaurant_id: str; restaurant: str; eta_minutes: int
class Line(Dish): quantity: int
class Rest(BaseModel): id: str; name: str; cuisine: str; rating: float; city: str
class Dishes(BaseModel): dishes: list[Dish]; restaurants: list[Rest] = []
def pack(ds):
    ids = dict.fromkeys(d["restaurant_id"] for d in ds)
    return Dishes(dishes=ds, restaurants=[Rest(**{k: core.R[i][k] for k in ("id", "name", "cuisine", "rating", "city")}) for i in ids])
class Cart(BaseModel): items: list[Line]; total: int; over_budget: bool
class Preview(Cart): confirmation_id: str; needs_extra_confirmation: bool
class Order(BaseModel): order_id: str; status: str; total: int

mcp = FastMCP("twiggy", stateless_http=True, json_response=True,
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
bearer = lambda req: req.headers.get("authorization", "").removeprefix("Bearer ")
me = lambda ctx: core.auth(bearer(ctx.request_context.request))

@mcp.tool()
def search_restaurants(ctx: Context, query: str = "", cuisine: str = "", veg_only: bool = False, max_price: int | None = None, min_rating: float = 0, max_eta: int | None = None, min_spice: int = 1) -> Dishes:
    """Find safe dishes from open restaurants. query matches a dish or restaurant name."""
    return pack(core.search(me(ctx), query, cuisine, veg_only, max_price, min_rating, max_eta, min_spice))
@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> Dishes:
    """Menu of one restaurant, filtered to the user's diet and allergens."""
    return pack(core.menu(me(ctx), restaurant_id))
@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> Cart:
    """Change a dish quantity by this amount; negative removes."""
    return Cart(**core.add(me(ctx), dish_id, quantity))
@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Show the cart."""
    return Cart(**core.view(me(ctx)))
@mcp.tool()
def preview_order(ctx: Context) -> Preview:
    """Show this to the user and wait for an explicit yes before place_order."""
    return Preview(**core.preview(me(ctx)))
@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, confirm_high_value: bool = False) -> Order:
    """Only after the user says yes. Above Rs 2000, ask a second time."""
    return Order(**core.place(me(ctx), confirmation_id, confirm_high_value))
@mcp.tool()
def track_order(ctx: Context, order_id: str) -> Order:
    """Order status."""
    return Order(**core.track(me(ctx), order_id))
@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> Order:
    """Cancel before preparation starts."""
    return Order(**core.cancel(me(ctx), order_id))

def api(path, fn):
    async def handler(req):
        try: return JSONResponse({"token": fn(await req.json())})
        except (ValueError, KeyError) as e: return JSONResponse({"error": str(e)}, 400)
        except core.sqlite3.IntegrityError: return JSONResponse({"error": "email taken"}, 409)
    mcp.custom_route(path, ["POST"])(handler)
api("/api/eval/token", core.create_user)
api("/api/signup", lambda b: core.create_user(b["profile"], b["email"], b["password"]))
api("/api/login", lambda b: core.login(b["email"], b["password"]))

def route(path, method):
    def deco(h):
        async def w(req):
            uid = core.auth(bearer(req))
            if not uid: return JSONResponse({"error": "unauthorized"}, 401)
            try: return await h(req, uid)
            except core.Refused as e: return JSONResponse({"error": str(e)}, 400)
        mcp.custom_route(path, [method])(w); return h
    return deco
@route("/api/me", "GET")
async def _me(req, uid): return JSONResponse(core.profile(uid))
@route("/api/profile", "PATCH")
async def _profile(req, uid):
    p = core.update_profile(uid, await req.json()); agent.SESS.pop(uid, None); return JSONResponse(p)
@route("/api/group", "POST")
async def _group(req, uid): return JSONResponse({"group_id": core.create_group(uid)})
def public(path, method):
    def deco(h):
        async def w(req):
            try: return await h(req, core.group_host(req.path_params["gid"]))
            except (core.Refused, KeyError) as e: return JSONResponse({"error": str(e)}, 400)
        mcp.custom_route(path, [method])(w); return h
    return deco
@public("/api/group/{gid}/search", "GET")
async def _gsearch(req, host): return JSONResponse(core.search(host, req.query_params.get("q", ""))[:12])
@public("/api/group/{gid}/cart", "GET")
async def _gcart(req, host): return JSONResponse(core.view(host))
@public("/api/group/{gid}/add", "POST")
async def _gadd(req, host):
    b = await req.json(); return JSONResponse(core.add(host, b["dish_id"], max(1, min(int(b.get("quantity", 1)), 5))))
@mcp.custom_route("/group/{gid}", ["GET"])
async def group_page(req): return FileResponse(os.path.join(os.path.dirname(__file__), "web", "group.html"))
@route("/api/cart", "GET")
async def _cart(req, uid): return JSONResponse(core.view(uid))
@route("/api/track/{oid}", "GET")
async def _track(req, uid): return JSONResponse(core.track(uid, req.path_params["oid"]))
@route("/api/chat", "POST")
async def _chat(req, uid):
    text = (await req.json())["message"][:1000]
    def gen():
        try:
            for ev in agent.run(uid, text): yield f"data: {json.dumps(ev)}\n\n"
        except Exception as e:
            yield "data: " + json.dumps({"type": "error", "text": "Genie hit a problem: " + str(e)[:200]}) + "\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")
@mcp.custom_route("/", ["GET"])
async def home(req): return FileResponse(os.path.join(os.path.dirname(__file__), "web", "index.html"))

app = mcp.streamable_http_app()
async def guard(req, call_next):
    if req.url.path.startswith("/mcp") and not core.auth(bearer(req)):
        return JSONResponse({"error": "unauthorized"}, 401)
    return await call_next(req)
app.add_middleware(BaseHTTPMiddleware, dispatch=guard)
if __name__ == "__main__": uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
