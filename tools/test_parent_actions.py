"""#2204 parent-action catalog validator: synthetic data only, nothing real is read or written.
Run: python3 tools/test_parent_actions.py
Seams: validate(req) -> verdict, execute(req, state) -> receipt, undo(receipt_id, state) -> receipt."""
import copy, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import parent_actions as PA

OWNER, KID = PA.SYNTH_OWNER, PA.SYNTH_TARGET
DAY = "2000-01-01"


def req(action, params=None, **kw):
    r = {"id": "r1", "action": action, "params": params or {}, "owner": OWNER, "target": KID}
    r.update(kw)
    return r


def fresh():
    """A synthetic family save: 7 minutes played today, a daily limit of 60, no pause, an empty audit."""
    return {"set": {"lim": {"daily": 60, "bed": 0, "today": None}, "audit": []}, "time": {DAY: 420}}


def snap(s):
    return copy.deepcopy(s)


# 1. unknown / unsupported actions execute nothing (state byte-identical, receipt says why)
for bad in ["", "rm_all", "grant_minutes", "send_message", "PAUSE_TODAY", None, 5, ["pause_today"]]:
    s = fresh(); before = snap(s)
    rc = PA.execute(req(bad), s, day=DAY, now=1)
    assert rc["ok"] is False and rc["reason"] in ("unknown_action", "not_enabled"), (bad, rc)
    assert s["time"] == before["time"]
    assert s["set"]["lim"] == before["set"]["lim"], bad          # nothing executed
    assert s["set"]["audit"][-1]["ok"] is False                   # but the refusal is audited
print("ok unknown/unsupported refused")

# 2. verified owner and target
for kw in [{"owner": "someone-else"}, {"owner": None}, {"target": "other-kid"}, {"target": None}]:
    s = fresh()
    rc = PA.execute(req("pause_today", **kw), s, day=DAY, now=1)
    assert rc["ok"] is False and rc["reason"] in ("owner_not_verified", "target_not_verified"), (kw, rc)
    assert s["set"]["lim"]["today"] is None
print("ok owner/target")

# 3. unexpected fields and bad params are refused
for r in [req("pause_today", {"min": 5}), req("pause_today", extra=1), {"action": "pause_today"}]:
    s = fresh()
    rc = PA.execute(r, s, day=DAY, now=1)
    assert rc["ok"] is False and s["set"]["lim"]["today"] is None, r
print("ok schema")

# 4. the one reversible command runs, with a receipt, an audit line, and undoes
s = fresh()
v = PA.validate(req("pause_today"))
assert v["ok"] is True and v["tier"] == "safe" and v["reversible"] is True, v
rc = PA.execute(req("pause_today"), s, day=DAY, now=1000)
assert rc["ok"] is True and rc["action"] == "pause_today" and rc["undo"] == "resume_today", rc
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7}, s["set"]["lim"]      # today's limit = what he already played
assert len(s["set"]["audit"]) == 1 and s["set"]["audit"][0]["id"] == "r1" and s["set"]["audit"][0]["ok"] is True
ur = PA.undo("r1", s, day=DAY, now=2000)
assert ur["ok"] is True and s["set"]["lim"]["today"] is None and s["set"]["lim"]["daily"] == 60, ur
assert [a["kind"] for a in s["set"]["audit"]] == ["run", "undo"]
assert PA.undo("r1", s, day=DAY, now=3000)["reason"] == "already_undone"   # no double undo
assert PA.undo("nope", s, day=DAY, now=3000)["reason"] == "no_such_receipt"
print("ok run + undo")

# 5. a repeated request id is a replay: refused, state unchanged
s = fresh()
assert PA.execute(req("pause_today"), s, day=DAY, now=1)["ok"] is True
cp = snap(s)
rc = PA.execute(req("pause_today"), s, day=DAY, now=2)
assert rc["ok"] is False and rc["reason"] == "replay" and s["set"]["lim"] == cp["set"]["lim"]
print("ok replay")

# 6. higher-impact actions need an explicit confirm and are not executable in this slice
cat = PA.catalog()
assert cat["pause_today"]["tier"] == "safe" and cat["pause_today"]["enabled"] is True
assert [k for k, e in cat.items() if e["enabled"]] == ["pause_today"], "only one command is enabled in the first slice"
assert any(e["tier"] == "confirm" for e in cat.values()) and all("undo" in e for e in cat.values())
s = fresh()
rc = PA.execute(req("change_plan", {"op": "drop", "mission": "m1"}), s, day=DAY, now=1)
assert rc["ok"] is False and rc["reason"] == "not_enabled" and s["set"]["lim"]["today"] is None
print("ok tiers")

# 7. the catalog holds no secret / name / key (a design-time guard on the diff)
blob = repr(cat).lower()
for w in ("token", "secret", "password", "key=", "@"):
    assert w not in blob, w
print("ALL OK")
