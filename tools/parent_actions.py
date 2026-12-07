"""#2204 first safe slice: a typed catalog of parent actions + a validator that executes nothing unknown.

Design: docs/design/2204-parent-actions.md. Local and SYNTHETIC only: no network, no key; it reads only the one catalog file the game's parent_actions.json catalog file (#2397); the "state" is a plain dict shaped like a family save (set.lim, time, set.audit).
It is NOT wired to the Dot or to production. A future Dot write is a separately reviewed owner-only allow-list.

#2330 Dot write path (first step, still synthetic): dot_run(req, state, day, now, approvals) runs ONLY pause_today / resume_today and ONLY after the owner
one-time code (#2087 / #2197, tools/runner/dot_approve.py, kind `parent_action`) was counted for that request id and that exact action. No live route, no key.

Public seams:
  catalog()                      -> a copy of the typed catalog
  validate(req)                  -> {ok, reason, tier, reversible}   (pure; executes nothing)
  execute(req, state, day, now)  -> receipt {id, action, ok, reason, undo}   (also appends one audit line)
  undo(receipt_id, state, day, now) -> receipt
  dot_run(req, state, day, now, approvals) -> receipt (+ status sent|applied|expired|refused); the only entry the Dot route may use
  receipt_status(audit, id)      -> applied | refused | unknown
A request is {id, action, params, owner, target}. Anything else (extra field, wrong type, unknown action, unverified owner or
target, a repeated id, an action that is not enabled in this slice) is refused with a reason and changes nothing but the audit.
"""
import copy
import json
import re
from pathlib import Path

SYNTH_OWNER = "synthetic-owner"     # the verified parent id of the test (a real run would read it from an owner-only allow-list)
SYNTH_TARGET = "synthetic-kid"      # the one child profile the action may touch
REQ_KEYS = {"id", "action", "params", "owner", "target"}
ID_RE = re.compile(r"^[\w.:-]{1,40}$")

# tier: safe = reversible with an exact undo, no words to the child, no data loss -> may run on the allow-list alone
#       confirm = child-facing words or plan changes -> needs the owner's one-time-code confirm (#2087 route) before it runs
#       owner_only = never through the Dot (money, secrets, deletes ...): not in this catalog at all
# enabled: only what the first slice runs; the rest is the typed design, refused as not_enabled until a reviewed issue turns it on.
# maps_to: the existing parent command it reuses (inventory in the design note).
GAME_DIR = "oren2"  # game-tree-optional: the catalog file lives in the game; without the game tree the catalog is empty and check() has nothing to compare
_CAT_FILE = Path(__file__).resolve().parent.parent / GAME_DIR / "parent_actions.json"
_DATA = json.loads(_CAT_FILE.read_text(encoding="utf-8")) if _CAT_FILE.is_file() else {"actions": {}, "panel_actions": {}}
_CATALOG = _DATA["actions"]            # #2397: ONE catalog file; the panel labels and the MCP tools/list are built from it too
PANEL_ACTIONS = _DATA["panel_actions"]  # panel action key -> {file, needle, label}: where the panel does it (checked by check())


def catalog():
    return {k: {**v, "params": dict(v["params"])} for k, v in _CATALOG.items()}


def check(root=None):
    """#2397: the list of mismatches (empty = fine). Every MCP tool the worker lists is a catalog entry (and the reverse);
    every entry's maps_to is an MCP tool of the catalog or a panel action whose code really exists in its file."""
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    bad = []
    if not (root / GAME_DIR / "parent_actions.json").is_file():
        return bad                      # no game tree (INFRA only): nothing to compare
    tools = {k for k, e in _CATALOG.items() if e.get("mcp")}
    src = (root / GAME_DIR / "cf" / "tools" / "mcp_part.js").read_text(encoding="utf-8")
    if "/*PA_TOOLS*/" not in src:
        bad.append("mcp_part.js does not read the catalog (no /*PA_TOOLS*/)")
    if re.search(r"\{name:'[a-z_]+',description:", src):
        bad.append("mcp_part.js still lists a tool by hand")
    for t in sorted(tools):
        if not re.search(r"case '%s'|name==='%s'|'%s'" % (t, t, t), src):
            bad.append("catalog MCP tool %s has no handler in mcp_part.js" % t)
    for m in set(re.findall(r"name==='([a-z_]+)'", src)) | set(re.findall(r"case '([a-z_]+)'", src)):
        if re.match(r"(get|send|change|pause|resume)_", m) and m not in tools:
            bad.append("MCP handler %s is not a catalog entry" % m)
    # the values the worker checks a call against must be the catalog's enums
    for const, tool, par in (("MCP_REM", "send_reminder", "kind"), ("MCP_PLAN", "change_plan", "op")):
        mm = re.search(const + r"=\[([^\]]*)\]", src)
        have = re.findall(r"'([^']+)'", mm.group(1)) if mm else []
        want = _CATALOG.get(tool, {}).get("params", {}).get(par, {}).get("values")
        if have != want:
            bad.append("%s in mcp_part.js %s differs from the catalog %s.%s %s" % (const, have, tool, par, want))
    for k, e in _CATALOG.items():
        m = e.get("maps_to")
        if not m:
            continue
        if m in PANEL_ACTIONS:
            pa = PANEL_ACTIONS[m]
            f = root / pa["file"]
            if not f.is_file() or pa["needle"] not in f.read_text(encoding="utf-8"):
                bad.append("%s: panel action %s not found in %s" % (k, m, pa["file"]))
        elif m not in tools:
            bad.append("%s: maps_to %s is neither an MCP tool nor a panel action" % (k, m))
    lab = (root / GAME_DIR / "health.js").read_text(encoding="utf-8")
    if "/*PA_LABELS*/" not in lab:
        bad.append("health.js panel log does not read the catalog labels (no /*PA_LABELS*/)")
    return bad


def _param_ok(spec, v):
    t = spec["type"]
    if t == "str":
        return isinstance(v, str) and 1 <= len(v.strip()) <= spec["max"]
    if t == "enum":
        return isinstance(v, str) and v in spec["values"]
    if t == "int":
        return isinstance(v, int) and not isinstance(v, bool) and spec["min"] <= v <= spec["max"]
    if t == "id":
        return isinstance(v, str) and re.fullmatch(r"[\w:.-]{1,40}", v) is not None
    return False


def validate(req):
    """Pure check. ok=True only for a known, well-formed, verified, enabled request."""
    def no(reason, **kw):
        return {"ok": False, "reason": reason, "tier": kw.get("tier"), "reversible": kw.get("reversible")}
    if not isinstance(req, dict) or set(req) - REQ_KEYS or not REQ_KEYS - {"params"} <= set(req):
        return no("bad_request")
    if not isinstance(req["id"], str) or not ID_RE.match(req["id"]):
        return no("bad_request")
    a = req["action"]
    if not isinstance(a, str) or a not in _CATALOG:
        return no("unknown_action")
    e = _CATALOG[a]
    if req["owner"] != SYNTH_OWNER:
        return no("owner_not_verified")
    if req["target"] != SYNTH_TARGET:
        return no("target_not_verified")
    if not e["enabled"]:
        return no("not_enabled", tier=e["tier"], reversible=e["reversible"])
    p = req.get("params", {})
    if not isinstance(p, dict) or set(p) - set(e["params"]):
        return no("bad_params")
    for k, spec in e["params"].items():
        if k not in p:
            if spec.get("optional"):
                continue
            return no("bad_params")
        if not _param_ok(spec, p[k]):
            return no("bad_params")
    return {"ok": True, "reason": "ok", "tier": e["tier"], "reversible": e["reversible"]}


def _audit(state, kind, req_id, action, ok, reason, now):
    # no params in the audit: a message text or a mission id is private; who/what/when/result is enough
    state["set"].setdefault("audit", []).append({"kind": kind, "id": req_id, "action": action, "ok": ok, "reason": reason, "t": now})


def _receipt(req_id, action, ok, reason, undo="none", status=None):
    return {"id": req_id, "action": action, "ok": ok, "reason": reason, "undo": undo, "status": status or ("applied" if ok else "refused")}


def receipt_status(audit, req_id):
    """applied / refused from the audit alone (the sent / expired states are only in the receipt of a request still waiting for its code)."""
    rows = [x for x in audit if x.get("id") == req_id and x.get("kind") == "run"]
    return "unknown" if not rows else ("applied" if rows[-1].get("ok") else "refused")


def tick(state, day, now):
    """The synthetic clock: a timed pause ends by itself once `now` reaches its resume time."""
    lim = state["set"].get("lim", {})
    if "resume_at" in lim and now >= lim["resume_at"]:
        lim["today"] = lim.pop("resume_to", None)
        del lim["resume_at"]


def execute(req, state, day, now, confirmed=False):
    """confirmed=True stands for the owner's one-time-code confirm (#2087); a confirm-tier action never runs without it."""
    rid = req.get("id") if isinstance(req, dict) and isinstance(req.get("id"), str) else "?"
    act = req.get("action") if isinstance(req, dict) and isinstance(req.get("action"), str) else "?"
    v = validate(req)
    if v["ok"] and any(x.get("id") == rid and x.get("kind") == "run" and x.get("ok") for x in state["set"].get("audit", [])):
        v = {"ok": False, "reason": "replay"}
    if not v["ok"]:
        _audit(state, "run", rid, act, False, v["reason"], now)
        return _receipt(rid, act, False, v["reason"])
    if v["tier"] != "safe" and not (v["tier"] == "confirm" and confirmed):
        _audit(state, "run", rid, act, False, "confirm_required", now)
        return _receipt(rid, act, False, "confirm_required")
    if act == "resume_today":
        return _resume(rid, state, now)
    lim = state["set"].setdefault("lim", {"daily": 0, "bed": 0, "today": None})
    prev = {}
    if act == "next_by_topic":
        topic = req["params"]["topic"]
        ids = state.get("topics", {}).get(topic)
        if not ids:
            _audit(state, "run", rid, act, False, "unknown_topic", now)
            return _receipt(rid, act, False, "unknown_topic")
        done = set(state["set"].get("done", []))
        pick = next((m for m in ids if m not in done), None)
        if pick is None:
            _audit(state, "run", rid, act, False, "no_mission_left", now)
            return _receipt(rid, act, False, "no_mission_left")
        plan = state["set"].setdefault("plan", [])
        prev = {"plan": list(plan)}
        state["set"]["plan"] = [pick] + [m for m in plan if m != pick]
    else:
        prev = {"lim": lim.get("today")}
        lim["today"] = {"d": day, "min": int(state.get("time", {}).get(day, 0)) // 60}   # today's limit = what he already played
        if act == "pause_timed":
            lim["resume_to"] = prev["lim"]
            lim["resume_at"] = now + req["params"]["minutes"] * 60
    state["set"].setdefault("pa_prev", {})[rid] = prev                                  # what undo puts back: exact value, kept OUT of the audit line
    _audit(state, "run", rid, act, True, "ok", now)
    return _receipt(rid, act, True, "ok", undo=_CATALOG[act]["undo"])


def _undone(aud, rid):
    return any(x.get("id") == rid and x.get("kind") == "undo" for x in aud)


def _open_pauses(aud):
    """ids of the successful pause runs not undone yet (oldest first)."""
    return [x["id"] for x in aud if x.get("kind") == "run" and x.get("ok") and x.get("action") in ("pause_today", "pause_timed") and not _undone(aud, x["id"])]


def _resume(rid, state, now):
    """resume_today = undo of every pause_today run not undone yet: puts back the value that was there before the first of them; a further resume is already_undone."""
    aud = state["set"].get("audit", [])
    open_ = _open_pauses(aud)
    if not open_:
        why = "already_undone" if any(x.get("kind") == "run" and x.get("ok") and x.get("action") in ("pause_today", "pause_timed") for x in aud) else "nothing_to_resume"
        _audit(state, "run", rid, "resume_today", False, why, now)
        return _receipt(rid, "resume_today", False, why)
    for i in reversed(open_):          # newest first, so the oldest open pause is applied last: the limit goes back to the value from before the FIRST pause (as MCP set.mcpPrev)
        undo(i, state, None, now)
    _audit(state, "run", rid, "resume_today", True, "ok", now)
    return _receipt(rid, "resume_today", True, "ok", undo=_CATALOG["resume_today"]["undo"])


def preview(req, state, day, now):
    """What today's plan will be after a plan change, before it is applied. Runs on a copy: `state` is never touched."""
    v = validate(req)
    if not v["ok"]:
        return {"ok": False, "reason": v["reason"], "plan": None}
    if not _CATALOG[req["action"]].get("plan"):
        return {"ok": False, "reason": "not_a_plan_change", "plan": None}
    cp = copy.deepcopy(state)
    rc = execute(req, cp, day, now, confirmed=True)
    return {"ok": rc["ok"], "reason": rc["reason"], "plan": cp["set"].get("plan") if rc["ok"] else None}


# ---- #2398 device receipts: sent -> seen -> applied | expired (the parent sees action id and state only; the stored record also keeps the expiry time) ----
CMD_TTL = 2 * 3600          # validity window (the old reminder 2 h rule): a command not taken by then is expired, never run late


def _rc(state):
    return state["set"].setdefault("rcpt", {})


def send(req, state, now, confirmed=False, ttl=CMD_TTL):
    """The parent side: validate, then queue the command for the kid's play device. Nothing changes yet: receipt state 'sent'."""
    rid = req.get("id") if isinstance(req, dict) and isinstance(req.get("id"), str) else "?"
    act = req.get("action") if isinstance(req, dict) and isinstance(req.get("action"), str) else "?"
    v = validate(req)
    if v["ok"] and rid in _rc(state):
        v = {"ok": False, "reason": "replay"}
    if v["ok"] and v["tier"] != "safe" and not (v["tier"] == "confirm" and confirmed):
        v = {"ok": False, "reason": "confirm_required"}
    if not v["ok"]:
        _audit(state, "send", rid, act, False, v["reason"], now)
        return {"id": rid, "action": act, "state": "refused", "reason": v["reason"]}
    state["set"].setdefault("cmd", []).append({"id": rid, "req": copy.deepcopy(req), "exp": now + ttl, "confirmed": bool(confirmed)})
    _rc(state)[rid] = {"id": rid, "action": act, "state": "sent", "exp": now + ttl}
    _audit(state, "send", rid, act, True, "sent", now)
    return {"id": rid, "action": act, "state": "sent", "reason": "ok"}


def _effect_visible(act, state, req, day, now):
    """Observed effect: read the save back and compare it with the value the command must have written."""
    lim, plan = state["set"].get("lim", {}), state["set"].get("plan", [])
    if act == "resume_today":               # #2799: effect visible = no pause is left open
        return not _open_pauses(state["set"].get("audit", []))
    if act in ("pause_today", "pause_timed"):
        want = {"d": day, "min": int(state.get("time", {}).get(day, 0)) // 60}
        if lim.get("today") != want:
            return False
        return act == "pause_today" or lim.get("resume_at") == now + req["params"]["minutes"] * 60
    if act == "next_by_topic":
        done = set(state["set"].get("done", []))
        pick = next((m for m in state.get("topics", {}).get(req["params"]["topic"], []) if m not in done), None)
        return pick is not None and bool(plan) and plan[0] == pick
    return False


def sweep(state, now):
    """Expire every command whose window passed without the kid's device taking it. Changes nothing else."""
    rc = _rc(state)
    for c in list(state["set"].get("cmd", [])):
        r = rc.get(c["id"])
        if r and r["state"] == "sent" and now >= c["exp"]:
            r["state"] = "expired"
            state["set"]["cmd"].remove(c)
            _audit(state, "expire", c["id"], r["action"], False, "expired", now)


def kid_pull(state, day, now):
    """The kid's play device (online): mark 'seen' BEFORE running, run, mark 'applied' only when the effect is visible in the save."""
    sweep(state, now)
    rc = _rc(state)
    for c in list(state["set"].get("cmd", [])):
        r = rc[c["id"]]
        if r["state"] != "sent":
            continue
        r["state"] = "seen"
        out = execute(c["req"], state, day, now, confirmed=c["confirmed"])
        state["set"]["cmd"].remove(c)
        if out["ok"] and _effect_visible(r["action"], state, c["req"], day, now):
            r["state"] = "applied"
        else:
            r["state"] = "failed"


def receipt(state, rid):
    """What the parent sees: {id, action, state}. Never params, never kid data."""
    r = _rc(state).get(rid)
    return None if r is None else {"id": r["id"], "action": r["action"], "state": r["state"]}


def undo(receipt_id, state, day, now):
    r = _rc(state).get(receipt_id)
    if r is not None and r["state"] != "applied":
        return _receipt(receipt_id, r["action"], False, "not_applied")     # nothing ran (or already undone): nothing to put back
    out = _undo(receipt_id, state, day, now)
    if r is not None and out["ok"]:
        r["state"] = "undone"
    return out


def _undo(receipt_id, state, day, now):
    aud = state["set"].get("audit", [])
    run = next((x for x in aud if x.get("id") == receipt_id and x.get("kind") == "run" and x.get("ok")), None)
    if run is None:
        return _receipt(receipt_id, "?", False, "no_such_receipt")
    if _undone(aud, receipt_id):
        return _receipt(receipt_id, run["action"], False, "already_undone")
    prev = state["set"].get("pa_prev", {}).pop(receipt_id, None) or {}
    if "plan" in prev:
        state["set"]["plan"] = prev["plan"]
    else:
        lim = state["set"].setdefault("lim", {"daily": 0, "bed": 0, "today": None})
        lim["today"] = prev.get("lim")
        lim.pop("resume_at", None)
        lim.pop("resume_to", None)
    _audit(state, "undo", receipt_id, run["action"], True, "ok", now)
    return _receipt(receipt_id, run["action"], True, "ok")


DOT_ACTIONS = ("pause_today", "resume_today")      # #2330: the ONLY actions the Dot route runs; a later entry (timed pause, next by topic ...) needs its own reviewed issue


def dot_run(req, state, day, now, approvals):
    """The Dot route (#2330). Static checks first (unknown / malformed / confirm tier / unverified owner or target change nothing), then the code gate:
    the request id must have a counted one-time code (approvals = Approvals state: state done, dot_ok, owner_ok, kind parent_action, answer = this exact action).
    Receipt status: sent (code asked, not typed yet), applied, expired (code not used in time or the question closed), refused. Every call appends one audit line."""
    rid = req.get("id") if isinstance(req, dict) and isinstance(req.get("id"), str) else "?"
    act = req.get("action") if isinstance(req, dict) and isinstance(req.get("action"), str) else "?"
    v = validate(req)
    if v["ok"] and any(x.get("id") == rid and x.get("kind") == "run" and x.get("ok") for x in state["set"].get("audit", [])):
        v = {"ok": False, "reason": "replay"}
    if v["ok"] and act not in DOT_ACTIONS:
        v = {"ok": False, "reason": "not_enabled"}
    if v["ok"] and v["tier"] != "safe":
        v = {"ok": False, "reason": "confirm_required"}
    if not v["ok"]:
        _audit(state, "run", rid, act, False, v["reason"], now)
        return _receipt(rid, act, False, v["reason"])
    rec = (approvals or {}).get(rid) if isinstance(approvals, dict) else None
    why, status = "code_required", "refused"
    if isinstance(rec, dict) and rec.get("kind") == "parent_action" and rec.get("cls") == "A":
        st = rec.get("state")
        if st == "done" and rec.get("dot_ok") is True and rec.get("owner_ok") is True:
            why, status = ("ok", "applied") if rec.get("answer") == act else ("code_mismatch", "refused")
        elif st == "waiting":
            late = all(now > c.get("exp", 0) for c in rec.get("codes") or [{"exp": 0}])
            why, status = ("expired", "expired") if late else ("awaiting_code", "sent")
        elif st in ("closed", "failed"):
            why, status = "expired", "expired"
    if why != "ok":
        _audit(state, "run", rid, act, False, why, now)
        return _receipt(rid, act, False, why, status=status)
    return execute(req, state, day, now)


# ---- #2799 TEST-only Dot entry: the factory-side model of the worker's real TEST route (oren2/cf/tools/mcp_part.js, header x-test-profile: test) ----
TEST_PROFILE = "test"      # the isolated TEST profile (the worker's `x-test-profile: test` save); never the family save


def dot_test_grant(state):
    state["set"]["dot_test_on"] = True


def dot_test_revoke(state):
    """Revoke: both actions are refused from now on. Revoked is also the default of a TEST save that was never granted (the worker's switch is MCP_TEST_OFF)."""
    state["set"]["dot_test_on"] = False


def dot_test_call(req, profile, state, day, now):
    """pause_today / resume_today ONLY, on the TEST profile's save ONLY, with NO one-time code (owner decision 7 Dec). Queues the command (receipt 'sent'; the
    device's kid_pull makes it seen -> applied | failed, sweep makes it expired; resume puts the exact previous value back). Audit: one `dot_test` line per call that
    reaches the TEST save (an accepted call also gets the `send` line of the queue); a wrong profile or a non-TEST save is refused and touches nothing.
    Every other route (dot_run with its code, execute, send with confirm) keeps its rules."""
    rid = req.get("id") if isinstance(req, dict) and isinstance(req.get("id"), str) else "?"
    act = req.get("action") if isinstance(req, dict) and isinstance(req.get("action"), str) else "?"
    def no(reason):
        _audit(state, "dot_test", rid, act, False, reason, now)
        return {"id": rid, "action": act, "state": "refused", "reason": reason}
    if not isinstance(profile, str) or profile != TEST_PROFILE:
        return {"id": rid, "action": act, "state": "refused", "reason": "profile_not_test"}
    if state.get("profile") != TEST_PROFILE:
        return {"id": rid, "action": act, "state": "refused", "reason": "not_test_save"}
    if not state["set"].get("dot_test_on"):
        return no("access_revoked")
    if act not in DOT_ACTIONS:
        return no("not_enabled" if act in _CATALOG else validate(req)["reason"])      # unknown_action / bad_request come from the one validator
    v = validate(req)
    if not v["ok"]:
        return no(v["reason"])
    out = send(req, state, now)                 # same replay check and queue as every route; the safe tier needs no confirm
    _audit(state, "dot_test", rid, act, out["state"] != "refused", out["reason"] if out["state"] == "refused" else "sent", now)
    return out
