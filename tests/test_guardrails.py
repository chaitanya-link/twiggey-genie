import os; os.environ["DB"] = ":memory:"
import pytest, core

def user(**p): return core.auth(core.create_user({"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", **p}))
def safe(u): return core.search(u)[0]["id"]

def test_allergen_and_diet_blocked():
    u = user()
    for bad in (lambda d: "peanut" in d["allergens"], lambda d: d["veg_type"] == "nonveg"):
        with pytest.raises(core.Refused): core.add(u, next(i for i, d in core.D.items() if bad(d)))

def test_confirmation_is_required_single_use_and_private():
    u, other = user(), user()
    core.add(u, safe(u))
    with pytest.raises(core.Refused): core.place(u, "made_up")
    cid = core.preview(u)["confirmation_id"]
    with pytest.raises(core.Refused): core.place(other, cid)
    core.place(u, cid)
    with pytest.raises(core.Refused): core.place(u, cid)

def test_changed_cart_and_high_value():
    u = user(); d = safe(u); core.add(u, d)
    cid = core.preview(u)["confirmation_id"]; core.add(u, d, 30)
    with pytest.raises(core.Refused): core.place(u, cid)
    with pytest.raises(core.Refused): core.place(u, core.preview(u)["confirmation_id"])
