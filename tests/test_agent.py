import os; os.environ["DB"] = ":memory:"
import core, agent
def test_place_blocked_until_user_says_yes():
    u = core.auth(core.create_user({"diet": "veg", "allergens": [], "city": "Pune"}))
    st = {"cid": None, "yes": 0, "hv": False}
    agent.act(u, st, "add_to_cart", {"dish_id": core.search(u)[0]["id"]})
    cid = agent.act(u, st, "preview_order", {})["confirmation_id"]
    assert "error" in agent.act(u, st, "place_order", {"confirmation_id": cid})
    st["yes"] = 1
    assert agent.act(u, st, "place_order", {"confirmation_id": cid})["status"] == "PLACED"

def test_profile_change_clears_cart_and_usual_is_remembered():
    u = core.auth(core.create_user({"diet": "veg", "allergens": [], "city": "Pune"}))
    d = core.search(u)[0]; core.add(u, d["id"])
    core.place(u, core.preview(u)["confirmation_id"])
    assert core.usual(u)["restaurant"] == d["restaurant"]
    core.add(u, d["id"]); core.update_profile(u, {"allergens": ["milk"]})
    assert core.cart(u) == {}
