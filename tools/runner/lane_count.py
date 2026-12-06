"""#2597 one true working-lane count. N = issues in progress (local and cloud lanes alike, `manual` hand work excluded), M = the governor's allowed number
(the same one governor.log uses; `stop` = 0). `python tools/runner/startup.py state` prints `lanes: working N (#a, #b), allowed M`.
The watchdog calls tick() every minute: ONE log line (N, M, limiting factor, ready count); N < M with ready work for 10 min = WARN under-use, N > M = WARN over
the cap (at once); each raises ONE standing alarm to the orchestrator (LANES-COUNT, which owns it until N == M or it names the blocker) and writes one log line;
N == M (or no ready work left) clears it with one log line. Pure functions apart from tick(); never raise."""
import json
from pathlib import Path

UNDER_S = 600                     # N < M with ready work this long = warn
RAISE_EVERY_S = 1800              # a standing warning is re-raised this often until it clears

def working(issues):
    """-> sorted numbers of the in-progress issues (local and cloud), `manual` hand work not counted."""
    return sorted(i["number"] for i in issues or [] if "in-progress" in i["labels"] and "manual" not in i["labels"])

def ready(issues):
    return sum("ready-for-agent" in i["labels"] and not {"in-progress", "blocked", "manual"} & set(i["labels"]) for i in issues or [])

def allowed_of(gv):
    return 0 if gv.get("stop") else int(gv.get("lanes") or 0)

def state_line(nums, allowed):
    return f"lanes: working {len(nums)} ({', '.join('#%d' % n for n in nums) or 'none'}), allowed {allowed}"

def factor(gv, n_ready, poller_ok):
    """Pure: the plain limiting factor. Order: poller down, no ready work, CI gate, day limit, governor."""
    if not poller_ok: return "poller down"
    if not n_ready: return "no ready work"
    cg = (gv or {}).get("ci_gate") or {}
    if cg.get("reason"): return "CI gate: " + str(cg["reason"])
    a = (gv or {}).get("auto") or {}
    if isinstance(a, dict) and a.get("room", 1) is not None and a.get("room", 1) <= 0: return "day limit used"
    return "governor: " + str((gv or {}).get("rule") or (gv or {}).get("why") or "?")[:120]

def check(st, n, m, n_ready, why, now):
    """Pure: -> (event or None, state). event = {"kind": under|over|clear, "text"}. under: N<M with ready work for UNDER_S; over: N>M at once."""
    st = dict(st or {}); kind = st.get("kind")
    base = f"working {n}, allowed {m}"
    if n > m: want = "over"
    elif n < m and n_ready: want = "under"
    else: want = None
    if want is None:
        st.pop("since", None)
        if kind:
            st.pop("kind", None); return {"kind": "clear", "text": f"CLEARED lanes count: {base}" + ("" if n == m else f" ({why})")}, st
        return None, st
    if want == "under":
        st.setdefault("since", now)
        if now - st["since"] < UNDER_S: return None, st
    else: st.setdefault("since", now)
    if kind == want: return None, st
    st["kind"] = want
    txt = (f"WARN over the cap: {base}: more lanes work than the governor allows. " if want == "over" else
           f"WARN under-use: {base}, {n_ready} ready for {(now - st['since']) / 60:.0f} min; limiting factor: {why}. ") + \
          "Owner: orchestrator, until working equals allowed or the blocker is named."
    return {"kind": want, "text": txt}, st

def tick(now, issues, runs, log, alarm):
    """The minute step. issues = open issues with label names, or None when GitHub cannot be read (poller down: logged, no warning)."""
    runs = Path(runs); sp = runs / "lane_count.json"
    try: S = json.loads(sp.read_text(encoding="utf-8"))
    except (OSError, ValueError): S = {}
    if now - S.get("log_at", -60) < 55: return
    S["log_at"] = now
    try: gv = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): gv = {}
    m = allowed_of(gv)
    if issues is None:
        log(f"lanes: working ?, allowed {m}, limiting factor poller down, ready ?")
    else:
        nums, rd = working(issues), ready(issues)
        why = factor(gv, rd, True)
        log(f"{state_line(nums, m)}, limiting factor {why}, ready {rd}")
        ev, st = check(S.get("st"), len(nums), m, rd, why, now); S["st"] = st
        if ev:
            log(("WARN " + ev["kind"] if ev["kind"] != "clear" else "CLEAR") + " lanes: " + ev["text"])
            S["raised"] = now; alarm("LANES-COUNT", "lanes", ev["text"])
        elif st.get("kind") and now - S.get("raised", now) >= RAISE_EVERY_S:
            S["raised"] = now; alarm("LANES-COUNT", "lanes", "STILL " + f"{state_line(nums, m)}; limiting factor {why}")
    try: sp.write_text(json.dumps(S), encoding="utf-8")
    except OSError: pass
