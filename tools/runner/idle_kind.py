"""#3373 (epic #3309, part of #3319): ONE answer to "why is no worker running?" and ONE idle alarm. Pure: no file, no network.
classify() -> {kind, code, reason}. kind: working | A | B | C | E | unknown
  A lanes allowed and startable work waiting, nothing running (the main gap)      code "no start"
  B the governor allowed 0 lanes                                                  code "governor"
  C nothing startable (no ready work, or only items that wait on the owner)       code "none ready"
  E one refused cloud start pauses all cloud starts                               code "paused"
The lane line (lane_count.factor, which the journal sample and the console timeline card read) and the scoreboard (#3334) call this one function. The scoreboard's kind D
(PC silent) is a gap between lane lines, so it is counted there, not here.
The ONE idle alarm is check(): startable work and a free lane (running < allowed) for STARVE_MIN minutes. It replaces the old starve and nowork alarms and the lane-count
under-use warning. C is never an alarm (items that wait on the owner stay quiet, #3022); B and E have their own owners (#3289, #3334)."""
STARVE_MIN = 10      # #3206: was 15
START_QUIET_S = 360  # #3273: a start in the last 6 min: the lane count lags, stay quiet
KINDS = "ABCDE"

def classify(workers, allowed, startable, paused="", blocker="", gov_why=""):
    """workers = running now (None = the count could not be read); allowed = the governor's lanes (stop = 0); startable = issues that can start now;
    paused = why cloud starts are paused ('' = not paused); blocker = the runner pass's own reason (reason.alarm_why); gov_why = the governor's own words. First match wins."""
    def out(kind, code, reason): return {"kind": kind, "code": code, "reason": reason}
    if workers is None: return out("unknown", "unknown", "the number of workers could not be read")
    if workers > 0: return out("working", "working", f"{workers} worker(s) running")
    if not startable:
        return out("C", "none ready", "no ready work")
    if paused: return out("E", "paused", f"cloud starts are paused: {paused}")
    if allowed <= 0: return out("B", "governor", "the governor allows 0 lanes" + (f": {gov_why}" if gov_why else ""))
    return out("A", "no start", f"{allowed} lane(s) allowed, {startable} startable, nothing running: " + (blocker or "no refusal recorded, yet nothing started (check the start path)"))

def check(st, running, allowed, ready, now, why="", minutes=STARVE_MIN, blocking=None, last_start=None, full_at=None, names=()):
    """The ONE idle alarm. st = a dict the caller keeps; -> the message (once per episode) or None. Quiet while nothing is startable (kind C, owner-waiting items
    never raise it), while the governor allows no free lane (B) and right after a start (#3273).
    Deliberately wider than kind A: it also speaks for PARTIAL idle (1 of 3 running, a free lane, startable work for 10 min, #2438): the lane line says 'working' then,
    but a lane that stays free while work waits is lost capacity. The words of both come from the same inputs (running, allowed, startable)."""
    if not (running < allowed and ready > 0):
        st.clear(); return None                       # recovered, or nothing to start: a new episode starts from zero
    st.setdefault("since", now)
    if full_at and full_at > st["since"]: st["since"] = full_at      # #3626, #5263: every lane was busy, or nothing was startable, after the episode began (a sample between two ticks): the clock restarts, a 76 s gap is not "19 min"
    if last_start is not None and now - last_start < START_QUIET_S: return None
    if st.get("alarmed") or now - st["since"] < minutes * 60: return None
    st["alarmed"] = True
    return (f"LANES IDLE: {running} running, {allowed} allowed, {ready} startable for {int((now - st['since']) // 60)} min"
            + (" (" + ", ".join(f"#{n}" for n in names) + ")" if names else "")      # #5263: the tasks counted as startable
            + (f" · reason: {why}" if why else " · reason: unknown (check runner.log for refused reads)")
            + (f" · blocking issue #{blocking}" if blocking and running == 0 else ""))      # #2543: 0 running + startable: name the issue whose start failed
