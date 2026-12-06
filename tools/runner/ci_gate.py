"""#2358 the governor reads CI health and the merge backlog, and a manual lane cap expires by itself.
Signals (.runs/ci_signals.json, written every 5 min by the watchdog's ci_gate_tick from GitHub): `waiting` = open PRs not merged yet, `cancelled` = main
push runs cancelled or queued (last 10), `merges_h` / `finishes_h` = merges and finished worker runs per hour (stats events, last 3 h).
Rule (pure `decide`, one step of 1 lane per STEP_S = 5 min, so a change shows in the lane number within 10 min): backlog up (waiting >= WAIT_HI, or
main runs cancelled/queued >= CANCEL_HI, or finishes outrun merges 2:1 with a waiting backlog) -> one lane fewer; backlog clear (waiting <= WAIT_LO, no
cancelled run) -> one lane more, up to what the other rules allow. It only LOWERS the count the core plan gave (budget first); the floor and the owner override still run after it.
Manual cap: the override record may carry `until_merged: [issue numbers]`; it expires when all of them are closed (`merged_done`), not by a note. A cap older than
CAP_ALARM_S, or lanes running far below allowed while ready work exists, is an alarm (no owner tag). Hourly line: lanes running, allowed, reason.
State: .runs/ci_gate.json {allowed, at}. Pure functions, never raise."""
import json

STEP_S = 300
WAIT_HI, WAIT_LO, CANCEL_HI = 6, 2, 2
CAP_ALARM_S = 6 * 3600
FAR_BELOW = 3                      # lanes running this far below allowed (with ready work) = alarm
IDLE_S = 900                       # ... for this long

def signals(waiting, cancelled, merges_h, finishes_h, owner_wait=0):
    return {"waiting": int(waiting or 0), "cancelled": int(cancelled or 0), "merges_h": float(merges_h or 0), "finishes_h": float(finishes_h or 0), "owner_wait": int(owner_wait or 0)}

def pressure(sig):
    """-> 'up' (backlog up), 'clear', or 'hold', and the reason words (#2586: with how many owner-wait PRs were left out)."""
    p, why = _pressure(sig)
    ow = sig.get("owner_wait", 0) if isinstance(sig, dict) else 0
    return p, why + (f" ({ow} owner-wait left out)" if ow else "")

def _pressure(sig):
    if not isinstance(sig, dict): return "hold", "no CI signals"
    w, c = sig.get("waiting", 0), sig.get("cancelled", 0)
    mh, fh = sig.get("merges_h", 0), sig.get("finishes_h", 0)
    if c >= CANCEL_HI: return "up", f"{c} main runs cancelled/queued"
    if w >= WAIT_HI: return "up", f"{w} PRs waiting for CI/merge"
    if w >= 3 and fh > 2 * mh: return "up", f"finishes {fh:.1f}/h outrun merges {mh:.1f}/h with {w} PRs waiting"
    if w <= WAIT_LO and c == 0: return "clear", f"backlog clear ({w} PRs waiting)"
    return "hold", f"{w} PRs waiting"

def decide(state, sig, cap, lo, now):
    """state {allowed, at} (or {}) , cap = the lane count the other rules gave, lo = the floor -> (allowed, reason, new state). allowed is never above cap."""
    try:
        st = state if isinstance(state, dict) else {}
        allowed = st.get("allowed"); at = st.get("at")
        allowed = cap if not isinstance(allowed, int) else min(allowed, cap) if allowed < cap else allowed
        p, why = pressure(sig)
        if at is not None and now - at < STEP_S: p = "hold"
        if p == "up" and allowed > lo: allowed -= 1
        elif p == "clear" and allowed < cap: allowed += 1
        else: p = "hold"
        allowed = max(lo, min(cap, allowed))
        return allowed, why, {"allowed": allowed, "at": now if p != "hold" else at, "reason": why}
    except Exception: return cap, "error", state or {}

def apply(gv, state, sig, now):
    """-> (gv, new state). Only lowers the lane count; a stop or an unknown count is left alone."""
    try:
        if gv.get("stop") or gv.get("lanes") is None: return gv, state
        lo = 1 if gv.get("ready") else 0
        allowed, why, st = decide(state, sig, int(gv["lanes"]), min(lo, int(gv["lanes"])), now)
        out = {**gv, "ci_gate": {"allowed": allowed, "reason": why}}
        if allowed < gv["lanes"]:
            out["why"] = f"CI gate {gv['lanes']} -> {allowed} lanes ({why}); " + str(gv.get("why", ""))
            out["lanes"] = allowed
        return out, st
    except Exception: return gv, state

def merged_done(ov, state_of):
    """Pure: the manual cap's `until_merged` issues are all closed (state_of(n) -> 'CLOSED'/'OPEN'/None). No condition = False."""
    try:
        nums = (ov or {}).get("until_merged") or []
        return bool(nums) and all(str(state_of(n)).upper() == "CLOSED" for n in nums)
    except Exception: return False

def cap_text(ov, now):
    """The governor status line for a cap with a condition ('' when none)."""
    try:
        nums = (ov or {}).get("until_merged") or []
        return "manual cap %s ends when %s are merged" % (ov.get("n") if ov.get("mode") == "lanes" else ov.get("mode"), ", ".join("#%s" % n for n in nums)) if nums else ""
    except Exception: return ""

def expired_text(ov): return "manual cap ended by itself: " + ", ".join("#%s" % n for n in (ov or {}).get("until_merged") or []) + " merged"

def alarms(ov, running, allowed, ready, idle_since, now):
    """-> list of (rule, text). idle_since = when running first fell far below allowed (None = not now)."""
    out = []
    try:
        if ov and ov.get("set") is not None and now - ov["set"] > CAP_ALARM_S:
            out.append(("lane-cap-old", f"manual lane cap is {(now - ov['set']) / 3600:.0f} h old"))
        if ready and allowed - running >= FAR_BELOW and idle_since is not None and now - idle_since >= IDLE_S:
            out.append(("lanes-below-allowed", f"{running} lanes running, {allowed} allowed, {ready} ready"))
    except Exception: pass
    return out

def hourly_line(running, allowed, gv_why):
    return f"lanes {running} running, {allowed} allowed: {gv_why}"

def rates(events, now, span_s=3 * 3600):
    """Pure: stats events -> (merges per hour, finished worker runs per hour) over the last span_s."""
    ev = [e for e in events or [] if isinstance(e, dict) and e.get("ts", 0) > now - span_s]
    h = span_s / 3600
    return sum(e.get("event") == "merged" for e in ev) / h, sum(e.get("event") == "worker_done" for e in ev) / h

OWNER_LABELS = ("owner-merge", "no-automerge")

def owner_wait(p, get, has_merge_ok):
    """#2586 Pure-ish: True for a PR that waits only for the owner's merge-OK: an owner label, all CI checks of its head green, and no merge-OK for that head.
    It adds no CI load, so the gate does not count it. has_merge_ok(pr, head) -> bool (None = unknown: not left out). Never raises."""
    try:
        if has_merge_ok is None or not isinstance(p, dict): return False
        if not any((l.get("name") if isinstance(l, dict) else l) in OWNER_LABELS for l in p.get("labels") or []): return False
        head = (p.get("head") or {}).get("sha") or ""
        runs = (get(f"commits/{head}/check-runs?per_page=100") or {}).get("check_runs") or []
        if not runs or not all(r.get("status") == "completed" and r.get("conclusion") in ("success", "skipped", "neutral") for r in runs): return False
        return not has_merge_ok(p.get("number"), head)
    except Exception: return False

def read(now, get, events, cap_numbers=(), has_merge_ok=None):
    """-> the .runs/ci_signals.json record. get(path) -> parsed JSON from the GitHub REST API (or None); injectable. Never raises."""
    try:
        prs = get("pulls?state=open&per_page=100")
        ow = sum(owner_wait(p, get, has_merge_ok) for p in prs) if isinstance(prs, list) else 0
        runs = (get("actions/runs?branch=main&event=push&per_page=10") or {}).get("workflow_runs") or []
        cancelled = sum(r.get("conclusion") == "cancelled" or r.get("status") in ("queued", "waiting") for r in runs)
        closed = {}
        for n in cap_numbers:
            i = get(f"issues/{n}")
            closed[str(n)] = bool(i) and i.get("state") == "closed"
        mh, fh = rates(events, now)
        return {**signals((len(prs) if isinstance(prs, list) else 0) - ow, cancelled, mh, fh, ow), "closed": closed, "at": now, "ok": prs is not None}
    except Exception: return {"at": now, "ok": False}
