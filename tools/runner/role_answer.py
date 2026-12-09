"""#3205: every role answers a direct message at once. Pure helpers: the first answer is due within FIRST_S (2 min, measured: `lat`),
an alarm is due when a message has no answer for ALARM_S (5 min). State is a plain dict {"open": {role: sent_ts}, "lat": [(role, secs)]}."""
FIRST_S = 120
ALARM_S = 300

def ask(st, role, now):
    st.setdefault("open", {}).setdefault(role, now)

def answer(st, role, now):
    t = st.get("open", {}).pop(role, None)
    if t is not None: st.setdefault("lat", []).append((role, now - t))

def late(open_asks, now):
    """-> roles whose message is unanswered for ALARM_S or more."""
    return sorted(r for r, t in open_asks.items() if now - t >= ALARM_S)

def slow(lat):
    """-> roles whose first answer took longer than FIRST_S."""
    return sorted({r for r, s in lat if s > FIRST_S})
