"""#1105: owner view of the GitHub budget guard (budget.py, #1104). Pure decide() + a tick the watchdog calls every 5 min.
- line(): 'GitHub 35% slow' for the governor line (panel + dashboard + console).
- Events, one message each, no flapping: a level ENTERED (slow / critical) = one owner push; going back to normal needs
  RECOVER_PCT (hysteresis), a bounce between slow and critical re-pushes only when it goes DOWN to critical. A STALL (critical for
  STALL_MIN minutes) = one push; its end is logged (minutes lost). Owner push only; never GitHub text with play data.
- After fixes 1-6 of epic #1103 are all merged (their epic issue numbers are closed), a new stall files ONE P1 issue
  for the next unbuilt fix with the numbers (tools/file.py), once per stall.
- #6817 login_tick(): the OWNER login past half its hour = one message to the orchestrator per window (pace, minute empty, what runs).
- week_line():'GitHub week: calls/day N, stalls N, minutes lost N' from gh_rate.log + the stall history (14 days kept).
State: .runs/gh_budget_watch.json."""
import json, os, time
from pathlib import Path
import budget as B
import israel_time

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "gh_budget_watch.json"
STALL_MIN = 10
LOGIN_FRESH_S = 600                   # #6817: an older reading of the login is no warning
RECOVER_PCT = 45                      # back to 'normal' only above this (the guard itself recovers at 40): no flapping around the edge
KEEP_S = 14 * 86400
RANK = {"normal": 0, "slow": 1, "critical": 2}
# epic #1103, fixes 1-7 in order: (fix number, issue number that builds it, one-line text for the P1 issue)
FIXES = [(1, 1086, "cheaper merge-gate reads + per-reader counts"), (2, 1102, "conditional requests (ETag / 304) in gh-cache"),
         (3, 1106, "one shared reader process, roles read its status file"), (4, 1107, "git fetch for branch and commit data"),
         (5, 1108, "GraphQL batching: PR lists with checks in one query"), (6, 1109, "per-reader budget share"),
         (7, 1110, "webhooks through a small Cloudflare receiver")]

# ---------- pure ----------
def next_level(cur, pct_, raw):
    """Level the owner view shows: the guard's raw level, but leaving slow/critical for normal needs RECOVER_PCT."""
    if pct_ is None: return "normal"
    if RANK[raw] == 0 and RANK[cur] > 0 and pct_ < RECOVER_PCT: return "slow"
    return raw

def decide(now, st, raw, pct_):
    """-> (events, new st). events: ('level', 'slow'|'critical'), ('stall', minutes), ('stall_end', minutes). st: {level, since, stall_at, stall_sent, stalls: [[start, end]]}."""
    st = dict(st or {}); ev = []
    cur = st.setdefault("level", "normal"); new = next_level(cur, pct_, raw)
    if new != cur:
        if RANK[new] > RANK[cur]: ev.append(("level", new))          # entered, or went down to critical: one push
        st["level"], st["since"] = new, now
    if st["level"] == "critical":
        st.setdefault("stall_at", st.get("since", now))
        mins = (now - st["stall_at"]) / 60
        if mins >= STALL_MIN and not st.get("stall_sent"):
            st["stall_sent"] = True; ev.append(("stall", round(mins)))
    elif st.get("stall_at") and st["level"] == "normal":
        mins = (now - st["stall_at"]) / 60
        if st.get("stall_sent"): st["stalls"] = [s for s in st.get("stalls", []) if now - s[1] < KEEP_S] + [[st["stall_at"], now]]; ev.append(("stall_end", round(mins)))
        for k in ("stall_at", "stall_sent", "stall_issue"): st.pop(k, None)
    elif st.get("stall_at") and st["level"] == "slow" and not st.get("stall_sent"):
        st.pop("stall_at", None)                                      # a short critical dip that never became a stall
    return ev, st

def refused_now(now, lines, grace=360):
    """#3023: True when gh_limited.log (`ts who res kind wait=Ns ...`) shows a refusal still running: its wait has not ended, or it was
    logged within `grace` s (the log gets a line per refused call, the readings may look healthy meanwhile)."""
    for l in reversed(lines[-200:]):
        try:
            f = l.split(); t = float(f[0]); w = float(next((x[5:-1] for x in f if x.startswith("wait=")), 0))
        except (IndexError, ValueError, StopIteration): continue
        if t <= now and (now - t <= grace or now < t + w): return True
    return False

def next_fix(closed_nums):
    """The fix a repeated stall should open, or None: only when fixes 1-6 are all built (their epic issue numbers are closed);
    then the first unbuilt one (fix 7)."""
    done = {int(n) for n in closed_nums if str(n).isdigit()}
    unbuilt = [f for f in FIXES if f[1] not in done]
    return unbuilt[0] if unbuilt and unbuilt[0][0] > 6 else None

def message(kind, arg, pct_):
    p = "?" if pct_ is None else f"{pct_}%"
    if kind == "level":
        return (f"מכסת GitHub: נשארו {p}. רמה {'קריטית: רק המיזוג והקנרית קוראים' if arg == 'critical' else 'איטית: קוראים ברקע לאט יותר'}. אין צורך בפעולה, חוזר לבד.")
    if kind == "stall": return f"מכסת GitHub נמוכה כבר {arg} דקות ({p} נשארו)."
    return f"מכסת GitHub חזרה לרגיל אחרי {arg} דקות."

def line(st, pct_):
    """Status line: 'GitHub 35% slow' ('' when unknown and normal)."""
    lv = (st or {}).get("level", "normal")
    return "" if pct_ is None else f"GitHub {pct_}%" + ("" if lv == "normal" else f" {lv}")

def week_stats(st, rate_lines, now):
    """-> (calls per day, stalls, minutes lost) over the last 7 days. rate_lines = gh_rate.log lines (one per 5 min: '... readers: a=3 b=4 [304: a=2]', #1102: the 304 group is not counted)."""
    calls, first = 0, now
    for l in rate_lines:
        try: t = float(l.split()[0])
        except (IndexError, ValueError): continue
        if now - t > 7 * 86400: continue
        first = min(first, t)
        calls += sum(B.readers_of(l).values())
    days = max(1.0, min(7.0, (now - first) / 86400)) if calls else 1.0
    stalls = [s for s in (st or {}).get("stalls", []) if now - s[1] <= 7 * 86400]
    return round(calls / days), len(stalls), round(sum(s[1] - s[0] for s in stalls) / 60)

def week_line(st, rate_lines, now):
    c, n, m = week_stats(st, rate_lines, now)
    return f"GitHub week: calls per day {c}, stalls {n}, minutes lost {m}"

def issue_body(fix, pct_, mins, calls_day):
    return (f"## Acceptance\n- [ ] {fix[2]} is built (fix {fix[0]} of epic #1103).\n- [ ] The GitHub budget stays above 40% in the same workload; the rate log shows it.\n\n"
            f"A rate-limit stall happened again after fixes 1-6 were merged ({mins} min at {pct_}% left, about {calls_day} calls per day this week).\n\nPart of epic #1103.")

# ---------- side effects ----------
def _load(runs):
    try: return json.loads((Path(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _rate_lines(runs):
    try: return (Path(runs) / "gh_rate.log").read_text(encoding="utf-8").splitlines()
    except OSError: return []

def _hm(t): return israel_time.fmt(t)[-5:]

def login_warning(now, last):
    """#6817, pure: (text, reset of the warned pool) when a fresh reading of the login is past half of a limit, else None.
    The pace is the average since its window began (reset - 1 h)."""
    if now - last.get("at", 0) > LOGIN_FRESH_S: return None
    over = [(u / lim, k, u, lim, reset) for k, (u, lim, reset) in (last.get("pools") or {}).items() if lim and reset > now and 2 * u > lim]
    if not over: return None
    _, pool, used, lim, reset = max(over)
    pace = used / max(1.0, (now - (reset - 3600)) / 60)
    empty = now + max(0, lim - used) / pace * 60
    when = "empty now" if used >= lim else f"empty at {_hm(empty)}" if empty < reset else f"empty at {_hm(empty)} if it did not refill first"
    runs_ = "; ".join(f"{w}: " + (" ".join(f"#{n}" for n in ns) or "none") for w, ns in last["sessions"].items())
    return (f"GitHub: the owner login is past half its hour: {pool} {used}/{lim} used, about {pace:.0f}/min, {when} (refills {_hm(reset)}). "
            f"Factory sessions running - {runs_}. Owner threads are not seen by any factory log. Nothing was started or stopped."), reset

def login_tick(now, send, log=print, runs=None):
    """#6817: watchdog hook (every 5 min): ONE warning per hour window to the orchestrator. send(text) raises when not delivered: retried next tick."""
    runs = Path(runs or RUNS)
    st = _load(runs)
    w = None if now < st.get("login_warned_until", 0) else login_warning(now, B.login_last())
    if not w: return
    try: send(w[0])
    except Exception as e: log(f"gh login warning not sent: {e!r}"); return
    log(w[0])
    st["login_warned_until"] = w[1]
    try:
        runs.mkdir(parents=True, exist_ok=True); (runs / STATE).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e: log(f"gh budget state not saved: {e!r}")

def tick(now, push, file_issue, closed_nums, log=print, runs=None, raw=None, pct_=None):
    """Watchdog hook. push(text) = the owner push; file_issue(title, body) opens the P1 issue. -> list of events.
    raw/pct_ are read from budget.py unless given."""
    runs = Path(runs or RUNS)
    if raw is None or pct_ is None:
        import budget; pct_ = budget.pct(now=now); raw = budget.level(now=now)
    try: lim = (runs / "gh_limited.log").read_text(encoding="utf-8").splitlines()
    except OSError: lim = []
    if refused_now(now, lim): raw = "critical"                        # #3023: refused calls are stall time even when the readings look healthy
    st = _load(runs)
    ev, st = decide(now, st, raw, pct_)
    for kind, arg in ev:
        msg = message(kind, arg, pct_); log(f"gh budget {kind} {arg}: {msg}")
        try:
            if push(msg) == 0: log(f"gh budget message not sent ({kind} {arg}): {msg}")   # #3023: owner_push.send returns 0 when nothing took it
        except Exception as e: log(f"gh budget push failed: {e!r}")
        fix = next_fix(closed_nums) if kind == "stall" else None
        if fix:                                                       # one P1 issue per stall, numbers only (no play data)
            try:
                file_issue(f"GitHub rate limit stalled again: build fix {fix[0]}, {fix[2]}", issue_body(fix, pct_, arg, week_stats(st, _rate_lines(runs), now)[0]))
            except Exception as e: log(f"gh budget issue not filed: {e!r}")
    st["at"], st["text"] = now, line(st, pct_)
    try:
        runs.mkdir(parents=True, exist_ok=True); (runs / STATE).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e: log(f"gh budget state not saved: {e!r}")
    return ev
