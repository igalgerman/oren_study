"""#2204 parent-action catalog validator: synthetic data only, nothing real is read or written.
Run: python3 tools/test_parent_actions.py
Seams: validate(req) -> verdict, execute(req, state) -> receipt, undo(receipt_id, state) -> receipt."""
import copy, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import parent_actions as PA

OWNER, KID = PA.SYNTH_OWNER, PA.SYNTH_TARGET
DAY = "2000-01-01"
GAME = Path(__file__).resolve().parent.parent / PA.GAME_DIR
if not (GAME / "parent_actions.json").is_file():       # INFRA-only checkout (CI job `tools` deletes the game tree): no catalog to test
    assert PA.check() == [] and PA.catalog() == {}
    print("ok no game tree: catalog tests skipped"); sys.exit(0)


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
assert cat["pause_today"]["enabled"] and cat["change_plan"]["enabled"] is False
assert any(e["tier"] == "confirm" for e in cat.values()) and all("undo" in e for e in cat.values())
s = fresh()
rc = PA.execute(req("change_plan", {"op": "drop", "mission": "m1"}), s, day=DAY, now=1)
assert rc["ok"] is False and rc["reason"] == "not_enabled" and s["set"]["lim"]["today"] is None
print("ok tiers")

# 7. the catalog holds no secret / name / key (a design-time guard on the diff)
blob = repr(cat).lower()
for w in ("token", "secret", "password", "key=", "@"):
    assert w not in blob, w
# 8. #2399 timed pause: resumes by itself at the set time (synthetic clock), exact undo ends it early
T0 = 10000
s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 99}      # a value that exists before: undo must put it back
rc = PA.execute(req("pause_timed", {"minutes": 30}), s, day=DAY, now=T0)
assert rc["ok"] is True and rc["undo"] == "resume_today", rc
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7} and s["set"]["lim"]["resume_at"] == T0 + 1800
PA.tick(s, day=DAY, now=T0 + 1799)
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7}, "still paused one second before the time"
PA.tick(s, day=DAY, now=T0 + 1800)
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 99} and "resume_at" not in s["set"]["lim"], "resumed by itself"
s = fresh()
PA.execute(req("pause_timed", {"minutes": 30}), s, day=DAY, now=T0)
ur = PA.undo("r1", s, day=DAY, now=T0 + 60)
assert ur["ok"] is True and s["set"]["lim"]["today"] is None and "resume_at" not in s["set"]["lim"], ur
PA.tick(s, day=DAY, now=T0 + 9999)
assert s["set"]["lim"]["today"] is None            # the timer is gone: nothing fires later
for bad in [0, 241, "30", None, 1.5, True]:
    s = fresh(); assert PA.execute(req("pause_timed", {"minutes": bad}), s, day=DAY, now=T0)["ok"] is False
    assert s["set"]["lim"]["today"] is None
print("ok timed pause")

# 9. #2399 next by topic: picks a mission of that topic; an unknown topic is refused with a reason
def plan_state():
    s = fresh()
    s["topics"] = {"add": ["a1", "a2"], "shapes": ["s1"]}
    s["set"]["plan"] = ["x1", "a1", "x2"]
    s["set"]["done"] = ["a1"]
    return s
s = plan_state()
assert PA.execute(req("next_by_topic", {"topic": "add"}), s, day=DAY, now=1)["reason"] == "confirm_required"
assert s["set"]["plan"] == ["x1", "a1", "x2"]
s = plan_state()
rc = PA.execute(req("next_by_topic", {"topic": "add"}), s, day=DAY, now=2, confirmed=True)
assert rc["ok"] is True and s["set"]["plan"][0] == "a2", s["set"]["plan"]      # a1 is done, so a2
assert PA.undo("r1", s, day=DAY, now=3)["ok"] is True and s["set"]["plan"] == ["x1", "a1", "x2"]
s = plan_state(); before = snap(s)
rc = PA.execute(req("next_by_topic", {"topic": "music"}), s, day=DAY, now=2, confirmed=True)
assert rc["ok"] is False and rc["reason"] == "unknown_topic" and s["set"]["plan"] == before["set"]["plan"]
s = plan_state(); s["set"]["done"] = ["a1", "a2"]
rc = PA.execute(req("next_by_topic", {"topic": "add"}), s, day=DAY, now=2, confirmed=True)
assert rc["ok"] is False and rc["reason"] == "no_mission_left"
print("ok next by topic")

# 10. #2399 plan preview changes nothing; applying gives the same plan as the preview
s = plan_state(); before = snap(s)
pv = PA.preview(req("next_by_topic", {"topic": "shapes"}), s, day=DAY, now=5)
assert pv["ok"] is True and pv["plan"][0] == "s1" and s == before, "preview must not touch the state (audit included)"
rc = PA.execute(req("next_by_topic", {"topic": "shapes"}), s, day=DAY, now=5, confirmed=True)
assert rc["ok"] is True and s["set"]["plan"] == pv["plan"]
pv = PA.preview(req("next_by_topic", {"topic": "music"}), plan_state(), day=DAY, now=5)
assert pv["ok"] is False and pv["reason"] == "unknown_topic"
assert PA.preview(req("pause_timed", {"minutes": 5}), fresh(), day=DAY, now=5)["ok"] is False   # preview is for plan changes only
print("ok plan preview")

# 11. nothing else got enabled by accident
assert sorted(k for k, e in PA.catalog().items() if e["enabled"]) == ["next_by_topic", "pause_timed", "pause_today"]

# 9. #2397 one typed catalog: every MCP tool is a catalog entry and the reverse; every maps_to is an MCP tool or a real panel action
bad = PA.check()
assert bad == [], "catalog mismatches: " + "; ".join(bad)
import shutil, tempfile
with tempfile.TemporaryDirectory() as td:       # the check really fails (with the list) when a tool or a panel action drifts
    for rel in ("oren2/parent_actions.json", "oren2/cf/tools/mcp_part.js", "oren2/health.js", "oren2/pday.js", "oren2/talents.js"):
        dst = Path(td) / rel; dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(GAME.parent / rel, dst)
    assert PA.check(td) == []
    m = Path(td) / "oren2/cf/tools/mcp_part.js"
    m.write_text(m.read_text(encoding="utf-8") + "\nif(name==='send_secret'){}\n", encoding="utf-8")
    t = Path(td) / "oren2/pday.js"; t.write_text("// emptied", encoding="utf-8")
    bad = PA.check(td)
    assert any("send_secret" in b for b in bad) and any("panel action" in b for b in bad), bad
sys.path.insert(0, str(GAME))
import pa_catalog
names = [t["name"] for t in pa_catalog.mcp_tools()]
assert sorted(names) == sorted(["get_day_summary", "get_play_log", "get_progress", "send_message", "send_reminder", "change_plan", "pause_today", "resume_today"]), names
assert pa_catalog.panel_labels()["pause_today"] == "עצירה להיום"
print("ok one catalog (MCP tools, panel labels, maps_to)")

# 12. #2398 device receipts: sent -> seen -> applied (only after the effect), expired offline, exact undo once, no params in audit
s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 99}
r = PA.send(req("pause_today", id="c1"), s, now=100)
assert r["state"] == "sent" and PA.receipt(s, "c1")["state"] == "sent"
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 99}, "sent changes nothing yet"
seen = []
orig = PA.execute
def spy(*a, **k):
    seen.append(PA.receipt(s, "c1")["state"]); return orig(*a, **k)
PA.execute = spy
PA.kid_pull(s, DAY, now=200)
PA.execute = orig
assert seen == ["seen"], "marked seen BEFORE it runs"
assert PA.receipt(s, "c1") == {"id": "c1", "action": "pause_today", "state": "applied"}
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7}
# exact undo: previous value back, second undo refused
assert PA.undo("c1", s, DAY, 300)["ok"] is True and s["set"]["lim"]["today"] == {"d": DAY, "min": 99}
assert PA.undo("c1", s, DAY, 301)["ok"] is False
# applied only after the effect is visible: a command whose effect does not show stays out of 'applied'
s = fresh(); s["topics"] = {"add": ["a1"]}; s["set"]["plan"] = ["x"]; s["set"]["done"] = ["a1"]
PA.send(req("next_by_topic", {"topic": "add"}, id="c2"), s, now=1, confirmed=True)
PA.kid_pull(s, DAY, now=2)
assert PA.receipt(s, "c2")["state"] == "failed" and s["set"]["plan"] == ["x"]
assert PA.undo("c2", s, DAY, 3)["reason"] == "not_applied"
# a run that reports ok while the save stays unchanged is 'failed', never 'applied'
for r_ in (req("pause_today", id="c9"), req("pause_timed", {"minutes": 5}, id="c9")):
    s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 99}; before = snap(s)
    PA.send(r_, s, now=1)
    orig = PA.execute
    PA.execute = lambda *a, **k: {"id": "c9", "action": r_["action"], "ok": True, "reason": "ok", "undo": "x"}
    PA.kid_pull(s, DAY, now=2)
    PA.execute = orig
    assert PA.receipt(s, "c9")["state"] == "failed" and s["set"]["lim"] == before["set"]["lim"], PA.receipt(s, "c9")
s = plan_state(); PA.send(req("next_by_topic", {"topic": "add"}, id="c9"), s, now=1, confirmed=True)
PA.execute = lambda *a, **k: {"id": "c9", "action": "next_by_topic", "ok": True, "reason": "ok", "undo": "x"}
PA.kid_pull(s, DAY, now=2); PA.execute = orig
assert PA.receipt(s, "c9")["state"] == "failed"
# offline device: the window passes, state expired, nothing changed, and a late pull never runs it
s = fresh(); before = snap(s)
PA.send(req("pause_today", id="c3"), s, now=0)
PA.sweep(s, now=PA.CMD_TTL - 1); assert PA.receipt(s, "c3")["state"] == "sent"
PA.sweep(s, now=PA.CMD_TTL); assert PA.receipt(s, "c3")["state"] == "expired"
PA.kid_pull(s, DAY, now=PA.CMD_TTL + 5)
assert PA.receipt(s, "c3")["state"] == "expired" and s["set"]["lim"] == before["set"]["lim"] and not s["set"]["cmd"]
assert PA.undo("c3", s, DAY, PA.CMD_TTL + 6)["reason"] == "not_applied"
# a refused send (confirm tier without confirm, replay, bad owner) queues nothing
s = fresh()
assert PA.send(req("next_by_topic", {"topic": "add"}, id="c4"), s, now=1)["reason"] == "confirm_required"
PA.send(req("pause_today", id="c5"), s, now=1)
assert PA.send(req("pause_today", id="c5"), s, now=2)["reason"] == "replay"
assert PA.send(req("pause_today", id="c6", owner="x"), s, now=2)["state"] == "refused" and len(s["set"]["cmd"]) == 1
# audit and receipts hold no params and no kid data
s = fresh(); s["topics"] = {"secret-topic-zz": ["m-private-1"]}; s["set"]["plan"] = ["x"]
PA.send(req("pause_timed", {"minutes": 37}, id="c7"), s, now=1)
PA.send(req("next_by_topic", {"topic": "secret-topic-zz"}, id="c8"), s, now=1, confirmed=True)
PA.kid_pull(s, DAY, now=2)
for line in s["set"]["audit"]:
    assert set(line) <= {"kind", "id", "action", "ok", "reason", "t"}, line
    assert "37" not in repr(line) and "secret-topic-zz" not in repr(line), line
for rid in ("c7", "c8"):
    assert set(PA.receipt(s, rid)) == {"id", "action", "state"}
    assert "secret-topic-zz" not in repr(s["set"]["rcpt"][rid]) and "37" not in repr(s["set"]["rcpt"][rid])
print("ok device receipts")

print("ALL OK")
