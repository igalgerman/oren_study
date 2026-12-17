"""#3344: NO LONGER WIRED (runner.hc and the watchdog use msg.py: replies matched by id). Kept for its pure helpers and tests.
#3205: every role answers a direct message at once. The first answer is due within FIRST_S (2 min, measured: `lat` + the log line),
an alarm is due when a message has no answer for ALARM_S (5 min). Rolled out one role at a time: TRACKED (the orchestrator first).
Live wiring:
 - runner.hc('send', role, ...) -> on_send(): a delivered message to a TRACKED role opens an ask (the oldest unanswered one counts).
 - watchdog tick (answer_tick) -> tick(): the role's transcript shows its first answer (the first assistant line after the message arrived
   as a new turn) -> one log line `<epoch> <YYYY-MM-DD HH:MM> <role> first answer <N>s` in .runs/role_answer.log; an ask unanswered for
   ALARM_S -> ONE alarm per ask (alarm(rule, subject, text) = watchdog.answer_alarm: alerts.raise_alarm with the silent role as unreachable,
   so the owner push + the inspector, and Slack + Dot by dot_digest.slack_post). Only times and role names are kept, never message text.
State: .runs/role_answer.json = {"open": {role: sent_ts}, "lat": [(role, secs)], "alarmed": {role: sent_ts}}. Never raises on the live path."""
import atomic_io as AW
import json, os, re, threading, time
from pathlib import Path

FIRST_S = 120
ALARM_S = 300
TRACKED = ()      # #3344: replaced by msg.py (replies matched by id, for every role); nothing is tracked by the first-line check any more
RULE = "ROLE-SILENT"
STATE, LOG = "role_answer.json", "role_answer.log"
LAT_MAX = 200
_lock = threading.Lock()

# ---------- pure ----------
def ask(st, role, now):
    st.setdefault("open", {}).setdefault(role, now)

def answer(st, role, now):
    t = st.get("open", {}).pop(role, None)
    st.get("alarmed", {}).pop(role, None)
    if t is not None:
        lat = st.setdefault("lat", []); lat.append((role, now - t)); del lat[:-LAT_MAX]
    return None if t is None else now - t

def late(open_asks, now):
    """-> roles whose message is unanswered for ALARM_S or more."""
    return sorted(r for r, t in open_asks.items() if now - t >= ALARM_S)

def slow(lat):
    """-> roles whose first answer took longer than FIRST_S."""
    return sorted({r for r, s in lat if s > FIRST_S})

def _text_of(o):
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): return None
        c = next((b.get("text") for b in c if isinstance(b, dict) and isinstance(b.get("text"), str)), "")
    return c if isinstance(c, str) else None

def is_turn_start(o):
    """A user line that starts a turn: a message from another session (<hc from=) or one the owner typed; never a tool result or meta line."""
    return o.get("type") == "user" and not o.get("isMeta") and not o.get("isSidechain") and _text_of(o) is not None

TURN_SLACK_S = 10      # #3441: the ask is recorded AFTER the delivery, so the turn-start line can be stamped a little before `since`

def _precise(o, epoch):
    """Epoch of a transcript line, kept to the sub-second (`epoch` truncates to the second: a reply 4 s after the message
    could then look earlier than the message itself and the real turn was skipped, #3441)."""
    t = epoch(o.get("timestamp"))
    if t is None: return None
    m = re.search(r"T\d\d:\d\d:\d\d(\.\d+)", str(o.get("timestamp")))
    return t + float(m.group(1)) if m else float(t)

def first_answer(objs, since, epoch):
    """pure: transcript objects (oldest first) -> epoch of the first assistant line after the first turn start at or after `since`
    (less TURN_SLACK_S: the ask is recorded after the delivery), else None.
    A busy turn's own lines before the message is taken in never count as its answer."""
    got = False
    for o in objs:
        t = _precise(o, epoch)
        if t is None: continue
        if not got and is_turn_start(o) and t >= since - TURN_SLACK_S: got = True
        elif got and o.get("type") == "assistant" and not o.get("isSidechain"): return t
    return None

# ---------- state ----------
def _runs(runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")

def load(runs=None):
    try: d = json.loads((_runs(runs) / STATE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save(st, runs=None):
    p = _runs(runs) / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(p, json.dumps(st))

def log_line(runs, text, now):
    with open(_runs(runs) / LOG, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"{int(now)} {time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} {text}\n")

# ---------- live ----------
def on_send(runs, target, rc, now=None):
    """runner.hc('send', target, ...): a delivered message (rc 0) to a TRACKED role opens an ask. Never raises."""
    try:
        role = str(target)
        if rc != 0 or role not in TRACKED: return False
        with _lock:
            st = load(runs); ask(st, role, time.time() if now is None else now); save(st, runs)
        return True
    except Exception: return False

def tick(runs, transcripts, alarm, now=None, epoch=None, tail=None):
    """One watchdog pass. transcripts = {role: path|None} of the live TRACKED roles (a role not in it is not running: its ask is dropped,
    the restart check handles it). -> {"answered": [(role, secs)], "alarmed": [role]}. Never raises."""
    out = {"answered": [], "alarmed": []}
    try:
        import handoff as H
        now = time.time() if now is None else now
        epoch, tail = epoch or H._epoch, tail or H._tail
        with _lock:
            st = load(runs); opn = st.setdefault("open", {}); alarmed = st.setdefault("alarmed", {})
            for role in [r for r in opn if r not in transcripts]: opn.pop(role, None); alarmed.pop(role, None)
            for role, since in list(opn.items()):
                path = transcripts.get(role)
                t = first_answer(tail(path), since, epoch) if path else None
                if t is not None:
                    secs = answer(st, role, max(t, since)); out["answered"].append((role, secs))
                    log_line(runs, f"{role} first answer {int(secs)}s" + (" SLOW" if secs > FIRST_S else ""), now)
            for role in late(opn, now):
                if alarmed.get(role) == opn[role]: continue          # one alarm per unanswered message
                alarmed[role] = opn[role]; out["alarmed"].append(role)
                mins = int((now - opn[role]) // 60)
                log_line(runs, f"{role} no answer {mins} min ALARM", now)
                try: alarm(RULE, role, f"ALARM (#3205): the {role} has not answered a direct message for {mins} min (busy and silent). "
                                        f"Check its window; long work belongs in a background sub-agent (docs/agents/free-to-talk.md).")
                except Exception: pass
            save(st, runs)
    except Exception: pass
    return out
