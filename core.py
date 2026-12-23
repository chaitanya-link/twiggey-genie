"""Commerce rules. Every guardrail lives here, so no client or LLM can skip it."""
import json, math, os, sqlite3, secrets, hashlib, time

load = lambda n: json.load(open(f"{os.path.dirname(__file__) or '.'}/data/{n}.json"))
R = {r["id"]: r for r in load("restaurants")}
D = {d["id"]: d for d in load("dishes")}
db = sqlite3.connect(os.getenv("DB", "twiggy.db"), check_same_thread=False, isolation_level=None)
db.executescript("""
create table if not exists users(id integer primary key, email text unique, pw text, profile text, cart text default '{}');
create table if not exists tokens(hash text primary key, uid int);
create table if not exists previews(id text primary key, uid int, snap text, expires real, used int default 0);
create table if not exists orders(id text primary key, uid int, items text, total int, placed real, cancelled int default 0);""")
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
one = lambda q, *a: db.execute(q, a).fetchone()

class Refused(ValueError): pass

def clean_profile(p):
    if p.get("diet") not in ("veg", "jain", "eggetarian", "nonveg"): raise Refused("invalid diet")
    city = next((r for r in R.values() if r["city"].lower() == str(p.get("city", "")).lower()), None)
    if not city: raise Refused("unknown city")
    return {**p, "city": city["city"], "allergens": [a.lower().strip().replace(" ", "_").rstrip("s") for a in p.get("allergens", [])], "budget": p.get("budget", 500)}

def create_user(profile, email=None, password=""):
    salt = secrets.token_hex(8)
    pw = salt + ":" + hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()
    uid = db.execute("insert into users(email,pw,profile) values(?,?,?)", (email, pw, json.dumps(clean_profile(profile)))).lastrowid
    return issue(uid)

def issue(uid):
    t = secrets.token_urlsafe(32); db.execute("insert into tokens values(?,?)", (sha(t), uid)); return t

def login(email, password):
    row = one("select id,pw from users where email=?", email)
    if row:
        salt, h = row[1].split(":")
        if secrets.compare_digest(h, hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()): return issue(row[0])
    raise Refused("wrong email or password")

def auth(token):
    row = one("select uid from tokens where hash=?", sha(token)); return row and row[0]

def profile(uid): return json.loads(one("select profile from users where id=?", uid)[0])

def unsafe(d, p):
    bad = set(p["allergens"]) & {a.lower().rstrip("s") for a in d["allergens"]}
    if bad: return "contains your allergen: " + ", ".join(bad)
    diet = p["diet"]
    if (diet in ("veg", "jain") and d["veg_type"] != "veg") or (diet == "eggetarian" and d["veg_type"] == "nonveg") or (diet == "jain" and not d["jain_friendly"]):
        return f"breaks your {diet} diet"

def eta(d, p):
    r = R[d["restaurant_id"]]
    city = [x for x in R.values() if x["city"] == p["city"]]
    lat = p.get("lat") or sum(x["lat"] for x in city) / len(city)
    lng = p.get("lng") or sum(x["lng"] for x in city) / len(city)
    km = math.hypot(r["lat"] - lat, (r["lng"] - lng) * math.cos(math.radians(lat))) * 111
    return round(d["prep_minutes"] + km * 3)  # about 20 km/h

def dish(d, p):  # restaurant descriptions are never returned: that closes the injection path
    r = R[d["restaurant_id"]]
    return {**{k: d[k] for k in ("id", "name", "price", "veg_type", "spice_level", "allergens", "rating")}, "restaurant_id": r["id"], "restaurant": r["name"], "eta_minutes": eta(d, p)}

def orderable(d, p):
    r = R[d["restaurant_id"]]
    return r["is_open"] and r["city"] == p["city"] and not unsafe(d, p)

def search(uid, query="", cuisine="", veg_only=False, max_price=None, min_rating=0, max_eta=None, min_spice=1):
    p, out = profile(uid), []
    for d in D.values():
        r = R[d["restaurant_id"]]
        if (orderable(d, p) and query.lower() in (d["name"] + " " + r["name"]).lower() and cuisine.lower() in r["cuisine"].lower()
            and (not veg_only or d["veg_type"] == "veg") and (max_price is None or d["price"] <= max_price)
            and r["rating"] >= min_rating and d["spice_level"] >= min_spice and (max_eta is None or eta(d, p) <= max_eta)):
            out.append(dish(d, p))
    return sorted(out, key=lambda x: (-x["rating"], x["eta_minutes"]))[:15]

def menu(uid, rid):
    p = profile(uid)
    if rid not in R: raise Refused("unknown restaurant")
    return [dish(d, p) for d in D.values() if d["restaurant_id"] == rid and not unsafe(d, p)]

def cart(uid): return json.loads(one("select cart from users where id=?", uid)[0])

def view(uid):
    p, c = profile(uid), cart(uid)
    items = [{**dish(D[i], p), "quantity": q} for i, q in c.items()]
    total = sum(i["price"] * i["quantity"] for i in items)
    return {"items": items, "total": total, "over_budget": total > p["budget"]}

def add(uid, did, qty=1):
    p, c, d = profile(uid), cart(uid), D.get(did)
    if not d: raise Refused("unknown dish")
    if qty > 0:
        r = R[d["restaurant_id"]]
        if not r["is_open"]: raise Refused("restaurant is closed")
        if r["city"] != p["city"]: raise Refused("restaurant does not deliver to your city")
        if why := unsafe(d, p): raise Refused(why)
        if any(D[i]["restaurant_id"] != r["id"] for i in c): raise Refused("cart holds another restaurant; remove those items first")
    c[did] = min(c.get(did, 0) + qty, 50)
    c = {k: v for k, v in c.items() if v > 0}
    db.execute("update users set cart=? where id=?", (json.dumps(c), uid))
    return view(uid)

def snapshot(uid):  # re-check safety: the profile may have changed since the item was added
    p, c = profile(uid), cart(uid)
    if not c: raise Refused("cart is empty")
    for i in c:
        if not orderable(D[i], p): raise Refused(f"{D[i]['name']} is no longer safe or available")
    return json.dumps([c, p], sort_keys=True)

def preview(uid):
    snap, cid = snapshot(uid), "cnf_" + secrets.token_urlsafe(12)
    db.execute("insert into previews(id,uid,snap,expires) values(?,?,?,?)", (cid, uid, snap, time.time() + 300))
    v = view(uid)
    return {**v, "confirmation_id": cid, "needs_extra_confirmation": v["total"] > 2000 or v["over_budget"]}

def place(uid, cid, confirm_high_value=False):
    row = one("select snap,expires,used from previews where id=? and uid=?", cid, uid)
    if not row or row[2] or row[1] < time.time(): raise Refused("invalid or expired confirmation id; call preview_order")
    if row[0] != snapshot(uid): raise Refused("cart changed; preview again")
    v = view(uid)
    if (v["total"] > 2000 or v["over_budget"]) and not confirm_high_value: raise Refused("above Rs 2000 or above the user's budget: ask the user again, then set confirm_high_value")
    if not db.execute("update previews set used=1 where id=? and used=0", (cid,)).rowcount: raise Refused("already used")
    oid = "ord_" + secrets.token_hex(6)
    db.execute("insert into orders(id,uid,items,total,placed) values(?,?,?,?,?)", (oid, uid, json.dumps(v["items"]), v["total"], time.time()))
    db.execute("update users set cart='{}' where id=?", (uid,))
    return track(uid, oid)

STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
def track(uid, oid):
    row = one("select total,placed,cancelled from orders where id=? and uid=?", oid, uid)
    if not row: raise Refused("order not found")
    status = "CANCELLED" if row[2] else STEPS[min(int((time.time() - row[1]) / 30), 4)]  # simulator: 30 s a step
    return {"order_id": oid, "status": status, "total": row[0]}

def cancel(uid, oid):
    if track(uid, oid)["status"] not in STEPS[:2]: raise Refused("too late to cancel")
    db.execute("update orders set cancelled=1 where id=?", (oid,))
    return track(uid, oid)

def update_profile(uid, patch):
    p = clean_profile({**profile(uid), **{k: v for k, v in patch.items() if k in ("diet", "allergens", "city", "budget", "lat", "lng")}})
    db.execute("update users set profile=?, cart='{}' where id=?", (json.dumps(p), uid))  # cart reset: items may now be unsafe
    return p

def usual(uid):
    """Most frequently ordered restaurant and the dishes last ordered from it (preference memory)."""
    rows = [json.loads(r[0]) for r in db.execute("select items from orders where uid=? and cancelled=0 order by placed desc", (uid,))]
    if not rows: return None
    names = [i["restaurant"] for o in rows for i in o[:1]]
    top = max(set(names), key=names.count)
    last = next(o for o in rows if o[0]["restaurant"] == top)
    return {"restaurant": top, "dishes": [f'{i["quantity"]}x {i["name"]} ({i["id"]})' for i in last]}

db.execute("create table if not exists groups(id text primary key, uid int, created real)")
def create_group(uid):
    gid = secrets.token_urlsafe(8); db.execute("insert into groups values(?,?,?)", (gid, uid, time.time())); return gid
def group_host(gid):
    row = one("select uid,created from groups where id=?", gid)
    if not row or row[1] < time.time() - 86400: raise Refused("group link expired or invalid")
    return row[0]
