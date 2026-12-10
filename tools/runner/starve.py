"""#2438: lane starvation alarm. Fewer lanes running than the governor allows while ready work waits, for STARVE_MIN minutes -> ONE message
per episode (with the reason). Pure: state is a dict the caller keeps; check() -> message text or None."""
STARVE_MIN = 10      # #3206: was 15

def check(st, running, allowed, ready, now, why="", minutes=STARVE_MIN, blocking=None, last_start=None):
    if not (running < allowed and ready > 0):
        st.clear(); return None                       # recovered, or nothing to start: a new episode starts from zero
    st.setdefault("since", now)
    if last_start is not None and now - last_start < 360: return None      # #3273: a start in the last 6 min: the lane count lags, stay quiet
    if st.get("alarmed") or now - st["since"] < minutes * 60: return None
    st["alarmed"] = True
    return (f"LANES STARVED: {running} running, {allowed} allowed, {ready} ready for {int((now - st['since']) // 60)} min"
            + (f" · reason: {why}" if why else " · reason: unknown (check runner.log for refused reads)")
            + (f" · blocking issue #{blocking}" if blocking and running == 0 else ""))      # #2543: 0 running + ready: name the issue whose start failed
