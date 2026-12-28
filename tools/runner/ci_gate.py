"""#2358 the governor reads CI health and the merge backlog, and a manual lane cap expires by itself.
Signals (.runs/ci_signals.json, written every 5 min by the watchdog's ci_gate_tick from GitHub): `waiting` = open PRs not merged yet, `cancelled` = main
push runs queued (last 10; #5915: a superseded waiting run is cancelled on purpose and does not count), `merges_h` / `finishes_h` = merges and finished worker runs per hour (stats events, last 3 h).
Rule (pure `decide`, one step of 1 lane per STEP_S = 5 min, so a change shows in the lane number within 10 min): backlog up (waiting >= WAIT_HI, or
main runs queued >= CANCEL_HI, or finishes outrun merges 2:1 with a waiting backlog) -> one lane fewer; backlog clear (waiting <= WAIT_LO, no
cancelled run) -> one lane more, up to what the other rules allow. #2606: the gate no longer lowers lanes: it only warns (log and panel); the PR/merge path handles busy or red CI.
Manual cap: the override record may carry `until_merged: [issue numbers]`; it expires when all of them are closed (`merged_done`), not by a note. A cap older than
CAP_ALARM_S, or lanes running far below allowed while ready work exists, is an alarm (no owner tag). Hourly line: lanes running, allowed, reason.
State: .runs/ci_gate.json {allowed, at}. Pure functions, never raise."""
import json

STEP_S = 300
WAIT_HI, WAIT_LO, CANCEL_HI = 6, 2, 2
CAP_ALARM_S = 6 * 3600
FAR_BELOW = 3                      # lanes running this far below allowed (with ready work) = alarm
IDLE_S = 900                       # ... for this long

def signals(waiting, cancelled, merges_h, finishes_h):
    return {"waiting": int(waiting or 0), "cancelled": int(cancelled or 0), "merges_h": float(merges_h or 0), "finishes_h": float(finishes_h or 0)}

def pressure(sig):
    """-> 'up' (backlog up), 'clear', or 'hold', and the reason words."""
    if not isinstance(sig, dict): return "hold", "no CI signals"
    w, c = sig.get("waiting", 0), sig.get("cancelled", 0)
    mh, fh = sig.get("merges_h", 0), sig.get("finishes_h", 0)
    if c >= CANCEL_HI: return "up", f"{c} main runs queued"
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
    """#2606: never changes the lane count. Busy or red CI is only a warning: gv["ci_gate"] = {allowed (= lanes), reason, warning}. State is passed through."""
    try:
        if gv.get("stop") or gv.get("lanes") is None: return gv, state
        p, why = pressure(sig)
        return {**gv, "ci_gate": {"allowed": int(gv["lanes"]), "reason": ("warning: " + why) if p == "up" else why, "warning": p == "up"}}, state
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

def cap_in_force(ov, now, obeyed=True):
    """#3003 pure: is this override.json a manual cap that holds now? Not for mode normal/none, not after its end time, not when the governor ignores it
    (`obeyed` = governor.obeyed). A cap that ends when issues are merged (`until_merged`) is in force until merged_done says otherwise."""
    try:
        if not isinstance(ov, dict) or ov.get("mode") in (None, "", "normal") or not obeyed: return False
        if ov.get("until") and now > float(ov["until"]): return False
        return True
    except Exception: return False

def alarms(ov, running, allowed, ready, idle_since, now, obeyed=True):
    """-> list of (rule, text). idle_since = when running first fell far below allowed (None = not now). `obeyed`: the governor acts on the record (#3003)."""
    out = []
    try:
        if cap_in_force(ov, now, obeyed) and ov.get("set") is not None and now - ov["set"] > CAP_ALARM_S:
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

def read(now, get, events, cap_numbers=()):
    """-> the .runs/ci_signals.json record. get(path) -> parsed JSON from the GitHub REST API (or None); injectable. Never raises."""
    try:
        prs = get("pulls?state=open&per_page=100")
        runs = (get("actions/runs?branch=main&event=push&per_page=10") or {}).get("workflow_runs") or []
        cancelled = sum(r.get("status") in ("queued", "waiting", "pending") for r in runs)
        closed = {}
        for n in cap_numbers:
            i = get(f"issues/{n}")
            closed[str(n)] = bool(i) and i.get("state") == "closed"
        mh, fh = rates(events, now)
        return {**signals(len(prs) if isinstance(prs, list) else 0, cancelled, mh, fh), "closed": closed, "at": now, "ok": prs is not None}
    except Exception: return {"at": now, "ok": False}
