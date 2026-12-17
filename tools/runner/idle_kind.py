"""#3373 (epic #3309, part of #3319): ONE answer to "why is no worker running?" and ONE idle alarm. Pure: no file, no network.
classify() -> {kind, code, reason, until}. kind: working | A | B | C | D | E | unknown
  A lanes allowed and startable work waiting, nothing running (the main gap)      code "no start"
  B the governor allowed 0 lanes                                                  code "governor"
  C nothing startable (no ready work, or only items that wait on the owner)       code "none ready"
  D the whole PC side silent, nothing logged                                      code "pc silent"
  E one refused cloud start pauses all cloud starts                               code "paused"
The lane line (lane_count.factor), the journal sample (journal_events.why_kind), the console timeline card and the scoreboard (#3334) read this one function.
The ONE idle alarm is kind A (work startable, fewer workers than allowed) for STARVE_MIN minutes: check(). It replaces starve.py, nowork.py and the lane-count
under-use warning. C is never an alarm (items that wait on the owner stay quiet, #3022); B and E have their own owners (#3289, #3334)."""
STARVE_MIN = 10      # #3206: was 15
START_QUIET_S = 360  # #3273: a start in the last 6 min: the lane count lags, stay quiet
KINDS = "ABCDE"

def classify(workers, allowed, startable, paused="", silent_s=0, owner_wait=0, blocker="", gov_why="", until=None):
    """workers = running now (None = the count could not be read); allowed = the governor's lanes (stop = 0); startable = issues that can start now;
    paused = why cloud starts are paused ('' = not paused); silent_s = seconds since the last lane line (the PC side); owner_wait = items that wait on the owner;
    blocker = the runner pass's own reason (reason.alarm_why); gov_why = the governor's own words; until = epoch the cause ends when known. First match wins."""
    def out(kind, code, reason, u=None): return {"kind": kind, "code": code, "reason": reason, "until": u}
    if silent_s and silent_s >= 600: return out("D", "pc silent", f"the watchdog on the PC logged nothing for {int(silent_s // 60)} min")
    if workers is None: return out("unknown", "unknown", "the number of workers could not be read")
    if workers > 0: return out("working", "working", f"{workers} worker(s) running")
    if not startable:
        return out("C", "none ready", "no ready work" if not owner_wait else f"nothing can start: {owner_wait} item(s) wait on the owner")
    if paused: return out("E", "paused", f"cloud starts are paused: {paused}", until)
    if allowed <= 0: return out("B", "governor", "the governor allows 0 lanes" + (f": {gov_why}" if gov_why else ""), until)
    return out("A", "no start", f"{allowed} lane(s) allowed, {startable} startable, nothing running: " + (blocker or "no refusal recorded, yet nothing started (check the start path)"))

def check(st, running, allowed, ready, now, why="", minutes=STARVE_MIN, blocking=None, last_start=None):
    """The ONE idle alarm. st = a dict the caller keeps; -> the message (once per episode) or None. Quiet while nothing is startable (kind C, owner-waiting items
    never raise it), while the governor allows no free lane (B) and right after a start (#3273)."""
    if not (running < allowed and ready > 0):
        st.clear(); return None                       # recovered, or nothing to start: a new episode starts from zero
    st.setdefault("since", now)
    if last_start is not None and now - last_start < START_QUIET_S: return None
    if st.get("alarmed") or now - st["since"] < minutes * 60: return None
    st["alarmed"] = True
    return (f"LANES IDLE: {running} running, {allowed} allowed, {ready} startable for {int((now - st['since']) // 60)} min"
            + (f" · reason: {why}" if why else " · reason: unknown (check runner.log for refused reads)")
            + (f" · blocking issue #{blocking}" if blocking and running == 0 else ""))      # #2543: 0 running + startable: name the issue whose start failed
