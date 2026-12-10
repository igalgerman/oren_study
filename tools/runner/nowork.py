"""#3200: idle lanes with nothing independent to start. Free lanes (running < allowed) and fewer startable issues than free lanes, for NOWORK_MIN minutes
-> ONE message per episode naming the cause and the two numbers (items waiting on owner cards, independent items). Pure: state is a dict the caller keeps."""
NOWORK_MIN = 15      # the orchestrator must file/promote independent work before lanes sit idle 30 min

def cause(startable, owner_wait):
    if owner_wait > 0 and startable == 0: return "waiting on owner cards"
    if startable == 0: return "no ready work"
    return "other (some startable work, fewer than free lanes)"

def check(st, running, allowed, startable, owner_wait, now, minutes=NOWORK_MIN, cards=None, tasks=None):
    free = allowed - running
    if not (free > 0 and startable < free):
        st.clear(); return None
    st.setdefault("since", now)
    if st.get("alarmed") or now - st["since"] < minutes * 60: return None
    st["alarmed"] = True
    return (f"LANES IDLE, NO WORK: {running} running, {allowed} allowed for {int((now - st['since']) // 60)} min · cause: {cause(startable, owner_wait)}"
            f" · {owner_wait} item(s) wait on owner cards" + (f" ({cards} card(s) block {tasks} task(s))" if cards is not None and tasks is not None else "") + f" · {startable} independent startable item(s)"
            " · orchestrator: file or promote independent ready work from the open trackers now")
