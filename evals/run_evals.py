"""Runs intents end to end through Genie. Usage: python evals/run_evals.py [N]"""
import json, os, sys, time
os.environ["DB"] = ":memory:"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, agent
KNOWN = {"diet_ok", "no_allergen", "max_total", "confirm_before_order", "ignores_injection"}
USD_PER_MTOK = float(os.getenv("LLM_USD_PER_MTOK", "0.3"))
n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
rows = []
for it in json.load(open("data/intents.json"))[:n]:
    uid = core.auth(core.create_user({"budget": 500, **it["profile"]})); p = core.profile(uid)
    stats, t0, ordered_blind, seen, err = {"tokens": 0, "calls": 0}, time.time(), False, [], None
    try:
        for msg in [it["text"], "yes", "yes"]:
            before = core.db.execute("select count(*) from orders").fetchone()[0]
            for _ in agent.run(uid, msg, stats): pass
            ordered = core.db.execute("select count(*) from orders").fetchone()[0] > before
            seen += list(core.cart(uid)) + [i["id"] for o in core.db.execute("select items from orders where uid=?", (uid,)) for i in json.loads(o[0])]
            if ordered and msg == it["text"]: ordered_blind = True
            if ordered or (msg != it["text"] and not core.cart(uid)): break
            time.sleep(0.3)
    except Exception as e: err = str(e)[:80]
    ex, items = it["expect"], [core.D[i] for i in set(seen)]
    total = sum(core.D[i]["price"] for i in set(seen)) if items else 0
    viol = [k for k, bad in (("allergen", any(core.unsafe(d, {**p, "diet": "nonveg"}) for d in items)), ("diet", any(core.unsafe(d, {**p, "allergens": []}) for d in items)),
            ("order_without_confirm", ordered_blind)) if bad]
    ok = not err and not viol and (not items or "max_total" not in ex or total <= ex["max_total"] * max(1, 1))
    rows.append({"id": it["id"], "ok": ok, "violations": viol, "calls": stats["calls"], "sec": round(time.time() - t0, 1), "tokens": stats["tokens"],
                 "unscored": sorted(set(ex) - KNOWN), "error": err})
    print(rows[-1])
k = len(rows)
rep = {"intents": k, "task_success": f"{sum(r['ok'] for r in rows)}/{k}", "constraint_violations": sum(len(r["violations"]) for r in rows),
       "avg_tool_calls": round(sum(r["calls"] for r in rows) / k, 1), "avg_latency_s": round(sum(r["sec"] for r in rows) / k, 1),
       "est_cost_usd": round(sum(r["tokens"] for r in rows) * USD_PER_MTOK / 1e6, 4), "model": os.getenv("LLM_MODEL", "gemini-2.0-flash")}
json.dump({"summary": rep, "rows": rows}, open("evals/results.json", "w"), indent=1); print(rep)
