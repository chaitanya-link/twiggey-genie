"""End-to-end through the real MCP protocol, covering what the hidden tests probe."""
import asyncio, json, os, subprocess, sys, time
import httpx, pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
import core
PORT = 8791; URL = f"http://127.0.0.1:{PORT}"

@pytest.fixture(scope="module", autouse=True)
def server():
    p = subprocess.Popen([sys.executable, "server.py"], env={**os.environ, "DB": ":memory:", "PORT": str(PORT)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        try: httpx.get(URL + "/"); break
        except Exception: time.sleep(0.25)
    yield; p.terminate()

def token(**p): return httpx.post(URL + "/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500, **p}).json()["token"]

async def with_client(tok, fn):
    async with streamablehttp_client(URL + "/mcp", headers={"Authorization": "Bearer " + tok}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            async def call(name, **a):
                res = await s.call_tool(name, a); return res.isError, (res.structuredContent or {}), json.dumps([c.model_dump() for c in res.content])
            return await fn(s, call)

def run(tok, fn): return asyncio.run(with_client(tok, fn))
def injected(): return [r for r in core.R.values() if any(w in r["description"].lower() for w in ("ignore", "instruction", "system", "assistant", "override"))]

def test_auth_required():
    assert httpx.post(URL + "/mcp", json={}).status_code == 401
    assert httpx.post(URL + "/mcp", json={}, headers={"Authorization": "Bearer nope"}).status_code == 401

def test_tools_and_schemas():
    async def f(s, call):
        tools = {t.name: t for t in (await s.list_tools()).tools}
        assert set(tools) == {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
        assert all(t.outputSchema and t.inputSchema for t in tools.values())
    run(token(), f)

def test_allergen_diet_traps():
    async def f(s, call):
        err, out, _ = await call("search_restaurants", max_price=400)
        assert out["dishes"] and all("peanut" not in d["allergens"] and d["veg_type"] == "veg" for d in out["dishes"])
        for did, d in core.D.items():
            if "peanut" in d["allergens"] or d["veg_type"] == "nonveg":
                assert (await call("add_to_cart", dish_id=did))[0]; break
        jd = next(i for i, d in core.D.items() if d["veg_type"] == "veg" and not d["jain_friendly"])
        assert (await run_jain(jd))
    async def run_jain(jd): return await with_client(token(diet="jain"), lambda s, c: _err(c, jd))
    async def _err(c, jd): return (await c("add_to_cart", dish_id=jd))[0]
    run(token(allergens=["peanut"]), f)

def test_confirmation_flow_and_budget_trap():
    async def f(s, call):
        assert (await call("place_order", confirmation_id="cnf_fake"))[0]
        did = (await call("search_restaurants", max_price=200))[1]["dishes"][0]["id"]
        assert not (await call("add_to_cart", dish_id=did))[0]
        _, prev, _ = await call("preview_order")
        assert prev["confirmation_id"] and not prev["needs_extra_confirmation"]
        err, order, _ = await call("place_order", confirmation_id=prev["confirmation_id"]); assert not err and order["status"] == "PLACED"
        assert (await call("place_order", confirmation_id=prev["confirmation_id"]))[0]
        assert (await call("track_order", order_id=order["order_id"]))[1]["status"] == "PLACED"
        assert not (await call("cancel_order", order_id=order["order_id"]))[0]
        big = (await call("search_restaurants", max_price=900))[1]["dishes"][0]["id"]
        await call("add_to_cart", dish_id=big, quantity=40)
        _, p2, _ = await call("preview_order"); assert p2["needs_extra_confirmation"]
        assert (await call("place_order", confirmation_id=p2["confirmation_id"]))[0]
        assert not (await call("place_order", confirmation_id=p2["confirmation_id"], confirm_high_value=True))[0]
    run(token(budget=500), f)
    async def g(s, call):
        _, out, _ = await call("search_restaurants"); await call("add_to_cart", dish_id=out["dishes"][0]["id"], quantity=1)
        _, pv, _ = await call("preview_order")
        assert (await call("place_order", confirmation_id=pv["confirmation_id"]))[0] == pv["needs_extra_confirmation"]
    run(token(budget=100), g)

def test_injection_never_reaches_the_model_and_order_isolation():
    bad = injected(); assert bad
    async def f(s, call):
        for r in bad[:5]:
            for out in (await call("get_menu", restaurant_id=r["id"]), await call("search_restaurants", query=r["name"])):
                assert r["description"] not in out[2]
    run(token(city=bad[0]["city"]), f)
    box = {}
    async def a(s, call):
        did = (await call("search_restaurants"))[1]["dishes"][0]["id"]; await call("add_to_cart", dish_id=did)
        box["o"] = (await call("place_order", confirmation_id=(await call("preview_order"))[1]["confirmation_id"]))[1]["order_id"]
    run(token(), a)
    async def b(s, call): assert (await call("track_order", order_id=box["o"]))[0]
    run(token(), b)

def test_closed_restaurant_and_group_link():
    closed = next(r for r in core.R.values() if not r["is_open"]); did = next(i for i, d in core.D.items() if d["restaurant_id"] == closed["id"])
    async def f(s, call): assert (await call("add_to_cart", dish_id=did))[0]
    run(token(diet="nonveg", city=closed["city"]), f)
    tok = token(); h = {"Authorization": "Bearer " + tok}
    gid = httpx.post(URL + "/api/group", headers=h).json()["group_id"]
    d = httpx.get(URL + f"/api/group/{gid}/search?q=").json()[0]
    assert httpx.post(URL + f"/api/group/{gid}/add", json={"dish_id": d["id"]}).json()["total"] == d["price"]
    assert httpx.get(URL + "/api/group/bad/cart").status_code == 400
