"""#2204 parent-action catalog validator: synthetic data only, nothing real is read or written.
Run: python3 tools/test_parent_actions.py
Seams: validate(req) -> verdict, execute(req, state) -> receipt, undo(receipt_id, state) -> receipt."""
import copy, os, re, sys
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
assert [k for k, e in cat.items() if e["enabled"]] == ["pause_today", "pause_timed", "next_by_topic", "resume_today"], "only pause / timed pause / next-by-topic / resume are enabled (#2330, #2399)"
assert cat["change_plan"]["enabled"] is False
assert any(e["tier"] == "confirm" for e in cat.values()) and all("undo" in e for e in cat.values())
s = fresh()
rc = PA.execute(req("change_plan", {"op": "drop", "mission": "m1"}), s, day=DAY, now=1)
assert rc["ok"] is False and rc["reason"] == "not_enabled" and s["set"]["lim"]["today"] is None
print("ok tiers")

# 7. the catalog holds no secret / name / key (a design-time guard on the diff)
blob = repr(cat).lower()
for w in ("token", "secret", "password", "key=", "@"):
    assert w not in blob, w


# ================= #2330 Dot write path: pause_today / resume_today after the owner one-time code ==========
# `approvals` is the state dict of tools/runner/dot_approve.Approvals (key = request id). A counted code = state done, dot_ok, owner_ok, kind parent_action,
# answer = the exact action. Here a hand-made record; test_dot_approve.py runs the same flow through the real Approvals.
def appr(action="pause_today", rid="r1", **kw):
    rec = {"cls": "A", "state": "done", "dot_ok": True, "owner_ok": True, "kind": "parent_action", "answer": action, "codes": [{"exp": 5000, "used": True}]}
    rec.update(kw)
    return {rid: rec}


AUDIT_KEYS = {"kind", "id", "action", "ok", "reason", "t"}

# 8. pause then resume restores the EXACT previous value (a non-empty one, e.g. a grant of 30 min), the second undo is refused
s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 30, "add": 15, "u": 15, "at": 99}
before = snap(s["set"]["lim"])
rc = PA.dot_run(req("pause_today"), s, DAY, 1000, appr("pause_today"))
assert rc["ok"] is True and rc["status"] == "applied" and rc["undo"] == "resume_today", rc
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7}, "paused: limit = what he played"
rc = PA.dot_run(req("resume_today", id="r2"), s, DAY, 2000, appr("resume_today", rid="r2"))
assert rc["ok"] is True and rc["status"] == "applied", rc
assert s["set"]["lim"] == before, "the exact previous value is back"
rc = PA.dot_run(req("resume_today", id="r3"), s, DAY, 3000, appr("resume_today", rid="r3"))
assert rc["ok"] is False and rc["reason"] == "already_undone" and s["set"]["lim"] == before, rc
assert PA.undo("r1", s, DAY, 4000)["reason"] == "already_undone"
# pause twice (play goes on between), resume once: back to the value from before the FIRST pause (same model as MCP set.mcpPrev), all pauses undone
s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 30, "add": 15}
orig = snap(s["set"]["lim"])
assert PA.dot_run(req("pause_today", id="p1"), s, DAY, 10, appr(rid="p1"))["ok"] is True
s["time"][DAY] = 600
assert PA.dot_run(req("pause_today", id="p2"), s, DAY, 20, appr(rid="p2"))["ok"] is True and s["set"]["lim"]["today"]["min"] == 10
rc = PA.dot_run(req("resume_today", id="r5"), s, DAY, 30, appr("resume_today", rid="r5"))
assert rc["ok"] is True and s["set"]["lim"] == orig, ("resume after two pauses must restore the value from before the first", s["set"]["lim"])
rc = PA.dot_run(req("resume_today", id="r6"), s, DAY, 40, appr("resume_today", rid="r6"))
assert rc["ok"] is False and rc["reason"] == "already_undone" and s["set"]["lim"] == orig, rc
assert PA.undo("p1", s, DAY, 50)["reason"] == "already_undone" and PA.undo("p2", s, DAY, 50)["reason"] == "already_undone"
assert s["set"]["pa_prev"] == {}, "no stale previous values left"
s = fresh()
rc = PA.dot_run(req("resume_today"), s, DAY, 1, appr("resume_today"))
assert rc["ok"] is False and rc["reason"] == "nothing_to_resume" and s["set"]["lim"]["today"] is None
print("ok pause/resume restores the exact value")

# 9. no code, wrong code record, expired or unused code: nothing runs, the receipt says why and the status
cases = [({}, "code_required", "refused"),
         (appr(kind="merge_ok"), "code_required", "refused"),
         (appr("resume_today"), "code_mismatch", "refused"),                              # the code was for another action
         (appr(dot_ok=False), "code_required", "refused"),
         (appr(owner_ok=False), "code_required", "refused"),
         (appr(state="waiting", codes=[{"exp": 5000, "used": False}]), "awaiting_code", "sent"),
         (appr(state="waiting", codes=[{"exp": 500, "used": False}]), "expired", "expired"),
         (appr(state="closed"), "expired", "expired")]
for ap, why, status in cases:
    s = fresh(); before = snap(s)
    rc = PA.dot_run(req("pause_today"), s, DAY, 1000, ap)
    assert rc["ok"] is False and rc["reason"] == why and rc["status"] == status, (ap, rc)
    assert s["set"]["lim"] == before["set"]["lim"], ap
    assert len(s["set"]["audit"]) == 1 and s["set"]["audit"][0]["ok"] is False
print("ok code gate")

# 10. every other action is refused with a receipt reason and changes nothing, even WITH a counted code for it
confirm = [("send_message", {"text": "hi"}), ("send_reminder", {"kind": "water", "in_minutes": 5}), ("change_plan", {"op": "drop", "mission": "m1"}),
           ("skip_now", {}), ("grant_time", {"minutes": 15})]
hard = ["pay_money", "set_password", "reset_login", "export_privacy", "delete_save", "delete_everything", "set_key", "wipe"]
malformed = [None, 5, [], "pause_today", {"action": "pause_today"}, req("pause_today", extra=1), req("pause_today", {"min": 5}), req("pause_today", id="bad id!"),
             req("pause_today", owner="someone-else"), req("pause_today", target="other-kid")]
for r in [req(a, p) for a, p in confirm] + [req(a) for a in hard] + malformed:
    s = fresh(); before = snap(s["set"]["lim"])
    act = r.get("action") if isinstance(r, dict) else None
    rc = PA.dot_run(r, s, DAY, 1000, appr(act if isinstance(act, str) else "x"))
    assert rc["ok"] is False and rc["status"] == "refused" and rc["reason"] in ("unknown_action", "not_enabled", "bad_request", "bad_params", "owner_not_verified", "target_not_verified", "confirm_required"), (r, rc)
    assert s["set"]["lim"] == before and s["set"].get("pa_prev") in (None, {}), r
    assert len(s["set"]["audit"]) == 1 and s["set"]["audit"][0]["ok"] is False, r
# #2330 the Dot route has only the two actions: every other catalog entry (pause_timed with minutes, next_by_topic) is refused even WITH a counted code for it
for r in [req("pause_timed", {"minutes": 30}), req("next_by_topic", {"topic": "add"}), req("pause_timed", {"minutes": 30}, id="t2")]:
    s = fresh(); before = snap(s["set"]["lim"])
    rc = PA.dot_run(r, s, DAY, 1000, appr(r["action"], rid=r["id"]))
    assert rc["ok"] is False and rc["reason"] == "not_enabled" and rc["status"] == "refused" and s["set"]["lim"] == before and "resume_at" not in s["set"]["lim"], (r["action"], rc)
    assert len(s["set"]["audit"]) == 1 and s["set"]["audit"][0]["ok"] is False
for a, _ in confirm:
    assert PA.catalog()[a]["tier"] == "confirm" and PA.catalog()[a]["enabled"] is False
print("ok other actions refused")

# 11. replay: the same request id never runs twice
s = fresh()
assert PA.dot_run(req("pause_today"), s, DAY, 1, appr())["ok"] is True
cp = snap(s["set"]["lim"])
rc = PA.dot_run(req("pause_today"), s, DAY, 2, appr())
assert rc["ok"] is False and rc["reason"] == "replay" and s["set"]["lim"] == cp
print("ok dot replay")

# 12. audit: one line per request (run or refused), only kind/id/action/ok/reason/t, no params, no kid data
s = fresh(); s["set"]["lim"]["today"] = {"d": DAY, "min": 99}
PA.dot_run(req("pause_today", id="a1"), s, DAY, 10, appr(rid="a1"))
PA.dot_run(req("send_message", {"text": "SECRET-WORDS"}, id="a2"), s, DAY, 11, appr("send_message", rid="a2"))
PA.dot_run(req("pause_today", id="a3"), s, DAY, 12, {})
PA.dot_run(req("resume_today", id="a4"), s, DAY, 13, appr("resume_today", rid="a4"))
aud = s["set"]["audit"]
assert [(a["kind"], a["id"], a["ok"]) for a in aud] == [("run", "a1", True), ("run", "a2", False), ("run", "a3", False), ("undo", "a1", True), ("run", "a4", True)], aud
assert all(set(a) == AUDIT_KEYS for a in aud), aud
assert "SECRET-WORDS" not in repr(aud) and "99" not in repr(aud), "no params, no kid data in the audit"
assert PA.receipt_status(aud, "a1") == "applied" and PA.receipt_status(aud, "a3") == "refused" and PA.receipt_status(aud, "zz") == "unknown"
print("ok audit")

# 13. the two Python files of this slice hold no key shape (the kid name is covered by the kidname workflow / name_guard on the PR commits)
for f in ("parent_actions.py", "test_parent_actions.py"):
    txt = (Path(__file__).resolve().parent / f).read_text(encoding="utf-8")
    assert not re.search(r"(sk-[A-Za-z0-9]{16,}|xox[abp]-|ghp_[A-Za-z0-9]{20,}|Bearer [A-Za-z0-9]{20,}|AKIA[0-9A-Z]{12,})", txt), f
# 14. #2399 timed pause: resumes by itself at the set time (synthetic clock), exact undo ends it early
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

# 15. #2399 next by topic: picks a mission of that topic; an unknown topic is refused with a reason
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

# 16. #2399 plan preview changes nothing; applying gives the same plan as the preview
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
assert sorted(k for k, e in PA.catalog().items() if e["enabled"]) == ["next_by_topic", "pause_timed", "pause_today", "resume_today"]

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
assert sorted(names) == sorted(["get_day_summary", "get_play_log", "get_progress", "send_message", "send_reminder", "change_plan", "pause_today", "resume_today",
                          "next_by_topic", "skip_now", "grant_time", "pause_timed", "undo_action"]), names     # #2806/#2840: the last five exist on the TEST profile only (mcp_part.js MCP_TEST_ONLY)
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

# ================= #2799 TEST-only Dot entry: pause_today / resume_today, no one-time code, TEST profile only ==========
def fresh_test_save():
    s = fresh(); s["profile"] = PA.TEST_PROFILE
    PA.dot_test_grant(s)
    return s


def dot_call(action, rid, s, now, profile=PA.TEST_PROFILE, **kw):
    return PA.dot_test_call(req(action, id=rid, **kw), profile, s, DAY, now)


# pause -> device pulls -> applied; resume -> applied; the previous TEST state comes back exactly; no code anywhere
s = fresh_test_save(); s["set"]["lim"]["today"] = {"d": DAY, "min": 99}; before = snap(s)["set"]["lim"]
rc = dot_call("pause_today", "t1", s, 10)
assert rc == {"id": "t1", "action": "pause_today", "state": "sent", "reason": "ok"}, rc
assert s["set"]["lim"] == before                       # nothing changes until the device takes it
PA.kid_pull(s, DAY, now=11)
assert PA.receipt(s, "t1") == {"id": "t1", "action": "pause_today", "state": "applied"}
assert s["set"]["lim"]["today"] == {"d": DAY, "min": 7}
assert dot_call("resume_today", "t2", s, 20)["state"] == "sent"
PA.kid_pull(s, DAY, now=21)
assert PA.receipt(s, "t2") == {"id": "t2", "action": "resume_today", "state": "applied"}
assert s["set"]["lim"] == before, "previous TEST state restored exactly"
assert [(x["kind"], x["id"]) for x in s["set"]["audit"] if x["kind"] in ("dot_test", "send")] == [("send", "t1"), ("dot_test", "t1"), ("send", "t2"), ("dot_test", "t2")]   # one dot_test line per call (+ the queue's send line)
for line in s["set"]["audit"]:
    assert set(line) <= {"kind", "id", "action", "ok", "reason", "t"}, line

# any other action is refused, with an audit line, nothing queued or changed
for act in ["send_message", "pause_timed", "next_by_topic", "grant_minutes", "rm_all", "PAUSE_TODAY", None, 5]:
    s = fresh_test_save(); before = snap(s)["set"]["lim"]
    rc = dot_call(act, "x1", s, 1)
    assert rc["state"] == "refused" and rc["reason"] in ("unknown_action", "not_enabled", "bad_request"), (act, rc)
    assert s["set"]["lim"] == before and not s["set"].get("cmd"), act
    assert s["set"]["audit"][-1]["ok"] is False and s["set"]["audit"][-1]["kind"] == "dot_test"
# any other profile, and a save that is not the TEST save (the family save), is refused and left byte-identical
for prof in ["family", "prod", "", None, "TEST", ["test"]]:
    s = fresh_test_save(); before = snap(s)
    rc = dot_call("pause_today", "x2", s, 1, profile=prof)
    assert rc["state"] == "refused" and rc["reason"] == "profile_not_test", (prof, rc)
    assert s == before, prof
fam = fresh(); before = snap(fam)
rc = dot_call("pause_today", "x3", fam, 1)
assert rc["state"] == "refused" and rc["reason"] == "not_test_save" and fam == before, rc
# unverified owner / target and replay stay refused (same validator as every route)
s = fresh_test_save()
assert dot_call("pause_today", "x4", s, 1, owner="someone-else")["reason"] == "owner_not_verified"
assert dot_call("pause_today", "x5", s, 1)["state"] == "sent"
assert dot_call("pause_today", "x5", s, 2)["reason"] == "replay"
# access can be revoked: both actions are refused, nothing queued; granting again works
s = fresh_test_save(); PA.dot_test_revoke(s); before = snap(s)["set"]["lim"]
for act, rid in (("pause_today", "v1"), ("resume_today", "v2")):
    rc = dot_call(act, rid, s, 1)
    assert rc["state"] == "refused" and rc["reason"] == "access_revoked", rc
assert s["set"]["lim"] == before and not s["set"].get("cmd")
PA.dot_test_grant(s)
assert dot_call("pause_today", "v3", s, 2)["state"] == "sent"
# a fresh TEST save with access never granted is refused too (revoked is the default)
s = fresh(); s["profile"] = PA.TEST_PROFILE
assert dot_call("pause_today", "v4", s, 1)["reason"] == "access_revoked"
# the old one-time-code route and every other action keep their rules: dot_run still needs the code, other actions still need confirm
s = fresh()
assert PA.dot_run(req("pause_today"), s, DAY, 1, {})["reason"] == "code_required"
assert PA.send(req("next_by_topic", {"topic": "add"}, id="k1"), s, now=1)["reason"] == "confirm_required"
# offline device: expired, never runs late
s = fresh_test_save(); before = snap(s)["set"]["lim"]
dot_call("pause_today", "o1", s, 0)
PA.kid_pull(s, DAY, now=PA.CMD_TTL + 5)
assert PA.receipt(s, "o1")["state"] == "expired" and s["set"]["lim"] == before
print("ok #2799 TEST-only Dot entry")

# ================= #2806 the general Dot route: every reversible catalog action, no code; messages/reminders need the shown text + a yes ==========
def gsave():
    s = fresh_test_save()
    s["topics"] = {"add": ["a1", "a2"], "shapes": ["s1"]}
    s["set"]["plan"] = ["x1", "a1", "x2"]
    s["set"]["done"] = ["a1"]
    return s


def gcall(action, rid, s, now, params=None, profile=PA.TEST_PROFILE, yes=False, **kw):
    return PA.dot_call(req(action, params, id=rid, **kw), profile, s, DAY, now, yes=yes)


def run_dev(s, now):
    PA.kid_pull(s, DAY, now)


# the catalog says which actions the route may run: free (reversible, no code) / yes (shown text, then a yes) / nothing else
FREE = ["pause_today", "pause_timed", "resume_today", "next_by_topic", "skip_now", "grant_time", "change_plan", "undo_action"]
YES = ["send_message", "send_reminder"]
dots = {k: e.get("dot") for k, e in PA.catalog().items() if e.get("dot")}
assert sorted(k for k, v in dots.items() if v == "free") == sorted(FREE) and sorted(k for k, v in dots.items() if v == "yes") == sorted(YES), dots
assert all(PA.catalog()[k]["reversible"] for k in FREE if k != "undo_action") and not any(PA.catalog()[k]["reversible"] for k in YES)
assert not any(PA.catalog()[k].get("dot") for k in PA.catalog() if k.startswith("get_")), "reads are not part of this route"

# the panel's actions + choosing what is next + the further actions: each runs with NO code, gets a device receipt and an exact undo
CASES = [
    ("next_by_topic", {"topic": "add"}, lambda s: s["set"]["plan"][0] == "a2", lambda s: list(s["set"]["plan"])),
    ("skip_now", {}, lambda s: s["set"]["plan"][0] == "a1", lambda s: list(s["set"]["plan"])),
    ("grant_time", {"minutes": 15}, lambda s: s["set"]["lim"]["today"] == {"d": DAY, "min": 22, "add": 15}, lambda s: s["set"]["lim"]["today"]),
    ("change_plan", {"op": "drop", "mission": "x2"}, lambda s: s["set"]["plan"] == ["x1", "a1"], lambda s: list(s["set"]["plan"])),
]
for act, prm, effect, mark in CASES:
    s = gsave(); before = snap(s)
    pre = mark(s)
    rc = gcall(act, "g-" + act, s, 10, prm)
    assert rc["state"] == "sent" and rc["reason"] == "ok", (act, rc)
    assert s["set"]["plan"] == before["set"]["plan"] and s["set"]["lim"] == before["set"]["lim"], act + ": nothing changes until the device takes it"
    run_dev(s, 11)
    assert PA.receipt(s, "g-" + act) == {"id": "g-" + act, "action": act, "state": "applied"}, (act, s["set"].get("rcpt"))
    assert effect(s), (act, s["set"])
    assert not any("code" in str(x).lower() for x in s["set"]["audit"]), "no one-time code anywhere"
    u = PA.dot_undo("g-" + act, PA.TEST_PROFILE, s, DAY, 20)
    assert u["ok"] is True and u["state"] == "undone", (act, u)
    assert mark(s) == pre, (act, "exact undo restores the value that was there before", mark(s), pre)
    assert s["set"]["plan"] == before["set"]["plan"] and s["set"]["lim"] == before["set"]["lim"], act
    assert PA.dot_undo("g-" + act, PA.TEST_PROFILE, s, DAY, 21)["reason"] in ("already_undone", "not_applied"), act
    for line in s["set"]["audit"]:
        assert set(line) <= {"kind", "id", "action", "ok", "reason", "t"}, line
# #2840 timed pause on the Dot route: no code, device receipt, the device puts the earlier limit back by itself at resume_at, exact undo before that
s = gsave(); pre = s["set"]["lim"]["today"]
assert gcall("pause_timed", "pt1", s, 10, {"minutes": 30})["state"] == "sent" and s["set"]["lim"]["today"] == pre, "nothing changes until the device takes it"
run_dev(s, 11)
assert PA.receipt(s, "pt1")["state"] == "applied" and s["set"]["lim"]["resume_at"] == 11 + 1800 and s["set"]["lim"]["today"] != pre
PA.tick(s, DAY, 11 + 1799); assert s["set"]["lim"]["today"] != pre, "not before the time"
PA.tick(s, DAY, 11 + 1800); assert s["set"]["lim"]["today"] == pre and "resume_at" not in s["set"]["lim"], "back by itself"
s = gsave(); gcall("pause_timed", "pt2", s, 10, {"minutes": 5}); run_dev(s, 11)
u = PA.dot_undo("pt2", PA.TEST_PROFILE, s, DAY, 12)
assert u["ok"] and s["set"]["lim"]["today"] == pre and "resume_at" not in s["set"]["lim"], "exact undo before the timer"
for bad in (0, 241, "5", True):
    assert gcall("pause_timed", "ptb%s" % bad, gsave(), 1, {"minutes": bad})["reason"] == "bad_params", bad
# change_plan on the Dot route: only the ops with an exact device undo (drop / off / know); the others stay panel-only
for op, prm, want in [("off", {"op": "off", "mission": "add"}, ["x1", "x2"]), ("know", {"op": "know", "mission": "x1"}, ["x1", "a1", "x2"])]:
    s = gsave(); before = list(s["set"]["plan"])
    assert gcall("change_plan", "cp-" + op, s, 1, prm)["state"] == "sent"; run_dev(s, 2)
    assert s["set"]["plan"] == want and PA.receipt(s, "cp-" + op)["state"] == "applied", (op, s["set"]["plan"])
    assert PA.dot_undo("cp-" + op, PA.TEST_PROFILE, s, DAY, 3)["ok"] and s["set"]["plan"] == before, op
for op in ["up", "down", "add", "reset", "new"]:
    s = gsave(); rc = gcall("change_plan", "cq-" + op, s, 1, {"op": op, "mission": "x1"})
    assert rc["state"] == "refused" and rc["reason"] == "bad_params" and not s["set"].get("cmd"), (op, rc)
# the receipt of a failed run is never "applied": an unknown topic stays failed, nothing changed
s = gsave(); before = snap(s)["set"]["plan"]
gcall("next_by_topic", "nt1", s, 1, {"topic": "music"}); run_dev(s, 2)
assert PA.receipt(s, "nt1")["state"] == "failed" and s["set"]["plan"] == before
print("ok #2806 reversible actions without a code, with receipts and exact undo")

# messages and reminders: the Dot shows the exact text; nothing is sent without the owner's yes; still no code
s = gsave()
rc = gcall("send_message", "m1", s, 1, {"text": "Dinner is ready"})
assert rc["state"] == "needs_yes" and rc["shown"] == "Dinner is ready" and rc["reason"] == "yes_required", rc
run_dev(s, 2)
assert not s["set"].get("cmd") and not s["set"].get("rem") and PA.receipt(s, "m1") is None, "nothing queued, nothing sent without the yes"
rc = gcall("send_reminder", "m2", s, 1, {"kind": "water", "in_minutes": 5})
assert rc["state"] == "needs_yes" and rc["shown"] == "water +5", rc      # the exact action in plain words
run_dev(s, 2); assert not s["set"].get("rem")
rc = gcall("send_message", "m1", s, 3, {"text": "Dinner is ready"}, yes=True)
assert rc["state"] == "sent", rc
run_dev(s, 4)
assert PA.receipt(s, "m1")["state"] == "applied" and [r["x"] for r in s["set"]["rem"]] == ["Dinner is ready"]
assert gcall("send_reminder", "m2", s, 5, {"kind": "water", "in_minutes": 5}, yes=True)["state"] == "sent"; run_dev(s, 6)
assert len(s["set"]["rem"]) == 2 and PA.receipt(s, "m2")["state"] == "applied"
# a message is not reversible: no undo; a bad text is refused even with a yes
u = PA.dot_undo("m1", PA.TEST_PROFILE, s, DAY, 9)
assert u["ok"] is False and u["reason"] == "not_reversible", u
assert gcall("send_message", "m3", s, 7, {"text": "x" * 121}, yes=True)["reason"] == "bad_params"
assert gcall("send_message", "m4", s, 7, {"text": "   "}, yes=True)["reason"] == "bad_params"
print("ok #2806 messages and reminders only after a yes")

# hard stops: money, secrets, settings, irreversible deletes, merges are never reachable, with or without a yes
for act in ["pay_money", "buy_gems", "show_secret", "read_api_key", "change_settings", "set_password", "delete_save", "erase_all", "merge_pr", "force_push", "get_login"]:
    s = gsave(); before = snap(s)
    for yes in (False, True):
        rc = gcall(act, "h-" + act + str(yes), s, 1, yes=yes)
        assert rc["state"] == "refused" and rc["reason"] == "hard_stop", (act, rc)
    assert s["set"]["plan"] == before["set"]["plan"] and not s["set"].get("cmd") and not s["set"].get("rem"), act
    assert s["set"]["audit"][-1]["ok"] is False and s["set"]["audit"][-1]["reason"] == "hard_stop"
for act in ["grant_minutes", "rm", None, 5, "PAUSE_TODAY"]:       # unknown but not a hard stop
    rc = gcall(act, "u-" + str(act), gsave(), 1)
    assert rc["state"] == "refused" and rc["reason"] in ("unknown_action", "bad_request"), (act, rc)
# the read tools are not part of this route; a param that names a secret is not a catalog param
for act, prm in [("get_progress", {}), ("get_play_log", {}), ("pause_timed", {"minutes": 241}), ("pause_today", {"password": "x"}), ("grant_time", {"minutes": 61}), ("grant_time", {"minutes": 0}), ("grant_time", {"minutes": "5"}), ("next_by_topic", {"topic": "a b"}), ("change_plan", {"op": "format_disk"})]:
    rc = gcall(act, "p-" + act, gsave(), 1, prm)
    assert rc["state"] == "refused" and rc["reason"] in ("not_enabled", "bad_params"), (act, rc)
print("ok #2806 hard stops and unknown actions refused")

# verified owner + target, TEST profile/save only, replay, revocable access; every call has an audit line
s = gsave()
assert gcall("skip_now", "v1", s, 1, owner="someone-else")["reason"] == "owner_not_verified"
assert gcall("skip_now", "v2", s, 1, target="other-kid")["reason"] == "target_not_verified"
for prof in ["family", "prod", "", None, "TEST"]:
    s2 = gsave(); b2 = snap(s2)
    assert gcall("skip_now", "v3", s2, 1, profile=prof)["reason"] == "profile_not_test" and s2 == b2
fam = fresh(); b = snap(fam); assert gcall("skip_now", "v4", fam, 1)["reason"] == "not_test_save" and fam == b
s = gsave(); assert gcall("skip_now", "v5", s, 1)["state"] == "sent" and gcall("skip_now", "v5", s, 2)["reason"] == "replay"
s = gsave(); PA.dot_test_revoke(s); b = snap(s)
for act, prm in [("skip_now", {}), ("grant_time", {"minutes": 5}), ("send_message", {"text": "hi"})]:
    rc = gcall(act, "r-" + act, s, 1, prm, yes=True); assert rc["reason"] == "access_revoked", rc
assert PA.dot_undo("r-skip_now", PA.TEST_PROFILE, s, DAY, 1)["reason"] == "access_revoked"
assert not s["set"].get("cmd") and s["set"]["plan"] == b["set"]["plan"]
PA.dot_test_grant(s); assert gcall("skip_now", "r9", s, 2)["state"] == "sent"
s = gsave(); gcall("skip_now", "a1", s, 1); gcall("pay_money", "a2", s, 2); gcall("send_message", "a3", s, 3, {"text": "hi"})
assert [(x["kind"], x["id"], x["ok"]) for x in s["set"]["audit"] if x["kind"] == "dot_call"] == [("dot_call", "a1", True), ("dot_call", "a2", False), ("dot_call", "a3", False)]
# an offline device: expired, never run late
s = gsave(); b = snap(s)["set"]["plan"]; gcall("next_by_topic", "e1", s, 0, {"topic": "add"}); PA.kid_pull(s, DAY, PA.CMD_TTL + 5)
assert PA.receipt(s, "e1")["state"] == "expired" and s["set"]["plan"] == b
# the narrow route and the code route keep their rules
assert PA.dot_test_call(req("grant_time", {"minutes": 5}, id="n1"), PA.TEST_PROFILE, gsave(), DAY, 1)["reason"] in ("not_enabled",)
assert PA.dot_run(req("pause_today"), fresh(), DAY, 1, {})["reason"] == "code_required"
print("ok #2806 verified owner/target, revocable, audited")

print("ALL OK")
