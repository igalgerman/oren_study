#!/usr/bin/env python3
"""#1082 on/off trials of game changes, measured by the session analyzer (#1069). ZERO tokens. READS play data (the private rollup.jsonl), so it may never
write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

A trial is ONE row of the committed registry (the game's trials.json): {id, issue, start, days, missions, measures, change}.
The switch is the id: the game asks `TAL_trial('<id>')` (the game's trials.js) and gets true = the change is ON (the shipped behaviour) or false = OFF.
Inside the window (start .. start+days-1) the arm alternates by Israel calendar day: day 0 on, day 1 off, ... (an even length, so both arms get the same days
and each weekday once). Outside it the change is on. Only one trial runs at a time (windows never overlap), the length is fixed, and the measures are named
in the registry before the trial starts (closed list MEASURES).

`missions` = the mission id prefixes the change touches (e.g. ["story-"]). The measures are taken ONLY from those missions: the per-mission rollup rows
(kd 'mis') of the analyzer, pooled per arm. The rest of the day's play (other missions) never moves the verdict, so a story-only change is not diluted
by a different mix of missions from day to day.

When a window is over, `run` compares the arms on its measures from HOME/game_health/rollup.jsonl and writes
  * HOME/game_health/trials.json            the numbers per trial and arm (PRIVATE, never leaves the folder)
  * HOME/game_health/trial_conclusions.json [{trial, verdict}]   ids and one word (keep | remove | unclear): the ONLY thing tools/game_health_file.py turns into a task
    (filed by the G11 filer wiring, #1226; until then the conclusion waits in the private folder)
A trial is concluded once. Usage: python3 tools/game_health_trials.py [--check]   (prints the trials and their state, files nothing)"""
import json, re, sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_health as GH, game_health_sessions as GS
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import israel_time

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "oren2" / "trials.json"      # game-tree-optional: no game tree = no trials
HOME = GH.HOME
KEYS = {"id", "issue", "start", "days", "missions", "measures", "change"}
PREFIX = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MIN_SESSIONS = 5          # per arm: fewer sessions is no result (unclear)
MIN_EFFECT = 0.10         # a measure counts as different only when the arms differ by at least 10% of the larger one
MAX_DAYS = 60

# name -> (numerator field, denominator field, True when higher is better). Fields of a per-mission rollup row (kd 'mis'); pooled over the arm's rows of the trial's missions.
MEASURES = {
    "first_ok_rate": ("first_ok", "first_n", True),    # questions answered right at the first try
    "idle_per_q":    ("idle", "q", False),             # idle prompts per question
}

def _day(s):
    try: return date.fromisoformat(s) if isinstance(s, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None
    except ValueError: return None

def window(t):
    """-> (first day, last day) of a trial, or None when its start or length is not usable."""
    a = _day(t.get("start"))
    ok = isinstance(t.get("days"), int) and not isinstance(t.get("days"), bool) and t["days"] >= 1
    return (a, a + timedelta(days=t["days"] - 1)) if a and ok else None

def validate(reg):
    """The registry rules -> list of problems (empty = fine)."""
    if not isinstance(reg, dict) or not isinstance(reg.get("trials"), list): return ["the registry is not {trials: [...]}"]
    bad, wins, ids = [], [], set()
    for t in reg["trials"]:
        if not isinstance(t, dict) or set(t) != KEYS: bad.append("a trial has other keys than " + ",".join(sorted(KEYS))); continue
        n = t["id"]
        if not isinstance(n, str) or not ID.fullmatch(n) or len(n) > 30: bad.append("bad id"); continue
        if n in ids: bad.append(f"{n}: duplicate id")
        ids.add(n)
        if not isinstance(t["issue"], int) or isinstance(t["issue"], bool) or t["issue"] <= 0: bad.append(f"{n}: issue is not a number")
        if _day(t["start"]) is None: bad.append(f"{n}: start is not a date")
        if not isinstance(t["days"], int) or isinstance(t["days"], bool) or t["days"] < 2 or t["days"] > MAX_DAYS or t["days"] % 2: bad.append(f"{n}: days must be even, 2..{MAX_DAYS}")
        p = t["missions"]
        if not isinstance(p, list) or not 1 <= len(p) <= 5 or any(not isinstance(x, str) or not PREFIX.fullmatch(x) for x in p): bad.append(f"{n}: missions must be 1-5 mission id prefixes")
        m = t["measures"]
        if not isinstance(m, list) or not 1 <= len(m) <= 3 or any(x not in MEASURES for x in m): bad.append(f"{n}: measures must be 1-3 of {sorted(MEASURES)}")
        if not isinstance(t["change"], str) or not t["change"].strip(): bad.append(f"{n}: change is empty")
        w = window(t)
        if w: wins.append((n, w))
    for i, (a, wa) in enumerate(wins):
        for b, wb in wins[i + 1:]:
            if wa[0] <= wb[1] and wb[0] <= wa[1]: bad.append(f"{a} and {b}: windows overlap (one trial at a time)")
    return bad

def load(path=None):
    """The committed registry, or {trials: []} when the game tree is not there."""
    try: return json.loads(Path(path or REGISTRY).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {"trials": []}

def arm(t, day):
    """'on' | 'off' for a calendar day inside the trial window, else None. The game (its trials.js) uses the same rule."""
    d, w = _day(day), window(t)
    if d is None or w is None or not (w[0] <= d <= w[1]): return None
    return "on" if (d - w[0]).days % 2 == 0 else "off"

def _rate(rows, name):
    num, den, _ = MEASURES[name]
    n, m = sum(r.get(num) or 0 for r in rows), sum(r.get(den) or 0 for r in rows)
    return n / m if m else None

def touches(t, r):
    """True when a rollup row is a mission row of one of the trial's missions."""
    return r.get("kd") == "mis" and isinstance(r.get("id"), str) and any(r["id"].startswith(p) for p in t["missions"])

def day_il(r):
    """The Israel calendar day of a row (from its ts, like the game's own day), else its stored day."""
    ts = r.get("ts")
    return israel_time.now_il(ts / 1000).strftime("%Y-%m-%d") if isinstance(ts, (int, float)) and not isinstance(ts, bool) else r.get("day")

def today_il(now=None): return israel_time.now_il(now).strftime("%Y-%m-%d")

def compare(t, rollup, now_day):
    """rollup = per-mission rows (rollup.jsonl). -> None while the window is still open, else {n_on, n_off, measures: {name: {on, off}}, verdict}. Pure.
    Only the rows of the trial's missions count; n_* = sessions that asked at least one question in them.
    verdict: keep = the change is better on at least one measure and worse on none; remove = worse on at least one and better on none; else unclear (also too few sessions)."""
    w, today = window(t), _day(now_day)
    if w is None or today is None or today <= w[1]: return None
    arms, sids = {"on": [], "off": []}, {"on": set(), "off": set()}
    for r in rollup:
        a = arm(t, day_il(r))   # a session that crosses midnight counts in the arm of the day it started
        if a and touches(t, r) and (r.get("q") or 0) > 0: arms[a].append(r); sids[a].add(r.get("sid"))
    out = {"n_on": len(sids["on"]), "n_off": len(sids["off"]), "measures": {}, "verdict": "unclear"}
    better = worse = 0
    for name in t["measures"]:
        on, off = _rate(arms["on"], name), _rate(arms["off"], name)
        out["measures"][name] = {"on": on, "off": off}
        if on is None or off is None: continue
        scale = max(abs(on), abs(off))
        if scale == 0 or abs(on - off) / scale < MIN_EFFECT: continue
        good = (on > off) == MEASURES[name][2]
        better += good; worse += not good
    if min(out["n_on"], out["n_off"]) >= MIN_SESSIONS:
        out["verdict"] = "keep" if better and not worse else "remove" if worse and not better else "unclear"
    return out

def run(home, reg, now_day):
    """Concludes every trial whose window is over and not concluded yet. Writes only into HOME/game_health/. -> {concluded: [ids]}."""
    d = GS.folder(home)
    state, conc = GH.jload(d / "trials.json", {}), GH.jload(d / "trial_conclusions.json", [])
    rollup, done = None, []
    for t in reg.get("trials", []) if isinstance(reg, dict) else []:
        if validate({"trials": [t]}) or t["id"] in state: continue
        if rollup is None: rollup = GS.read_rows(d / "rollup.jsonl")
        c = compare(t, rollup, now_day)
        if c is None: continue
        state[t["id"]] = {**c, "concluded": now_day}
        conc.append({"trial": t["id"], "verdict": c["verdict"]}); done.append(t["id"])
    if done:
        GH.jsave(d / "trials.json", state)
        (d / "trial_conclusions.json").write_text(json.dumps(conc, ensure_ascii=False), encoding="utf-8", newline="\n")
    return {"concluded": done}

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if any(a != "--check" for a in argv): print("usage: game_health_trials.py [--check]", file=sys.stderr); return 2
    reg = load(); bad = validate(reg)
    for p in bad: print("PROBLEM:", p)
    today = today_il()   # the game runs on Israel time: the day is Israel's, not this machine's
    for t in reg.get("trials", []):
        w = window(t); print(f"{t.get('id')}: {w[0]}..{w[1]} today={arm(t, today) or 'outside the window'}" if w else f"{t.get('id')}: bad window")
    if "--check" in argv: return 1 if bad else 0
    print("concluded:", run(HOME, reg, today)["concluded"]); return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
