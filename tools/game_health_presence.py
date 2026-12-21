#!/usr/bin/env python3
"""#3123 game health: has a real child session been logged lately? ZERO tokens. READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

  python3 tools/game_health_presence.py [DAYS]    reads the stored day files HOME/playlog/<day>.json (tools/playlog.py day), prints ONE line

presence(ev, now) -> {c: g|r, days_since, last_real_day (a date or None), probes_arriving, verdict}.
Real = a session that playlog.automated() does not flag (auto:1, bot:1, spoofed agent: the rule of #1455/#1604/#2173; unflagged probes are #3130).
Red after RED_DAYS (2) WHOLE days without a real session (#3835: the days strictly between the last real day and today, the rule of back_after_gap; `days_since` stays the plain date difference). `probes_arriving` = an automated session in the last 2 days: red + probes arriving = no play (verdict no_play);
red + no probe = logging may be broken (verdict logging_broken). The result holds a date and flags only, never a count or play data.
#3390: update() also sends the orchestrator ONE note per episode when a real day is back after 2+ WHOLE days without one (BACK_NOTE: run the play review with docs/agents/seen-in-play.md)."""
import json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import playlog

RED_DAYS = 2
NOTE_TRIES = 12   # #3390: ticks a failed note delivery is tried (5-minute ticks = about an hour); then it is dropped and `note_failed` is set once (the tick alarms)
BACK_NOTE = "real play is back, run the play review with the seen-in-play list"   # #3390: the ONE note to the orchestrator per episode (docs/agents/seen-in-play.md)

def last_real_day(home=None):
    """The last real day kept in HOME/game_health/presence.json (a date) or None; a pure read for the seen-in-play idle alarm (#3390)."""
    try: d = json.loads((Path(home or playlog.HOME) / "game_health" / "presence.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    v = d.get("last_real_day") if isinstance(d, dict) else None
    return v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None

def day_of(ms): return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))

def _ord(day): return int(time.mktime(time.strptime(day, "%Y-%m-%d")) // 86400)

def real_days(ev):
    """The dates (sorted) with at least one real (non-automated) session in ev."""
    auto = playlog.automated(ev) | playlog.adults(ev)   # #3388 an adult try-out is not kid play
    return sorted({day_of(L[0].get("t", 0)) for sid, L in playlog.sessions(ev).items() if sid not in auto})

def presence(ev, now, prior=None):
    """prior = the dates kept from earlier ticks {first_seen, last_real_day, last_probe_day} (the tick window is only 24 h), or None when ev is the whole history.
    With a prior that has seen less than RED_DAYS days and no real session yet, the answer is grey (c 'n'): too early to say."""
    auto = playlog.automated(ev) | playlog.adults(ev)   # #3388 an adult try-out is not kid play: logging works (like a probe), nobody real played
    real, probe = set(), set()
    for sid, L in playlog.sessions(ev).items():
        d = day_of(L[0].get("t", 0))
        (probe if sid in auto else real).add(d)
    if prior:
        real |= {prior["last_real_day"]} if prior.get("last_real_day") else set()
        probe |= {prior["last_probe_day"]} if prior.get("last_probe_day") else set()
    today = day_of(now)
    last = max(real) if real else None
    since = (_ord(today) - _ord(last)) if last else None
    recent = {day_of(now - i * 86400_000) for i in range(RED_DAYS)}
    probes = bool(probe & recent)
    red = since is None or since - 1 >= RED_DAYS   # #3835: WHOLE empty days between the last real day and today, the same count as back_after_gap
    young = prior is not None and last is None and _ord(today) - _ord(prior.get("first_seen") or today) - 1 < RED_DAYS
    c = "n" if young else "r" if red else "g"
    return {"c": c, "days_since": since, "last_real_day": last, "probes_arriving": probes,
            "verdict": "ok" if c != "r" else "no_play" if probes else "logging_broken"}

def back_after_gap(old, ev):
    """#3390: the real day that ends an episode, or None. Decided on the real DAYS only (no tick time, so a PC that was off for the whole gap still notes):
    `old` = the last real day kept before this window; the first real day after it must follow 2+ whole days without real play (day 0, nothing on day 1 and 2, play on day 3 = a note;
    day 0, nothing on day 1, play on day 2 = none). No `old` (a young install) = no episode."""
    if not old: return None
    for d in real_days(ev):
        if d > old: return d if _ord(d) - _ord(old) - 1 >= RED_DAYS else None
    return None

def update(home, ev, now, tell=None):
    """The tick's entry (#3123): merge this window into HOME/game_health/presence.json (dates only) and return presence() + `back` (#3390).
    `tell(text) -> truthy` delivers the ONE 'real play is back' note per episode (state: `note_due` = the real day that ended it, `note_tries` = failed tries);
    a failed delivery is retried on the next ticks, at most NOTE_TRIES times, then dropped with `note_failed` True (once) for the tick's alarm."""
    pj = Path(home) / "game_health" / "presence.json"
    try: prior = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, ValueError): prior = {}
    prior = prior if isinstance(prior, dict) else {}
    prior.setdefault("first_seen", day_of(now))
    day = back_after_gap(prior.get("last_real_day"), ev)
    if day and not prior.get("note_due"): prior["note_due"] = day
    r = presence(ev, now, prior)
    prior["last_real_day"] = r["last_real_day"]
    probe = [day_of(L[0].get("t", 0)) for sid, L in playlog.sessions(ev).items() if sid in playlog.automated(ev) | playlog.adults(ev)]
    prior["last_probe_day"] = max(probe + ([prior["last_probe_day"]] if prior.get("last_probe_day") else [])) if probe or prior.get("last_probe_day") else None
    r["back"] = bool(prior.get("note_due")); r["note_failed"] = False
    if r["back"] and tell is not None:
        if tell(BACK_NOTE): prior.pop("note_due", None); prior.pop("note_tries", None)
        else:
            prior["note_tries"] = prior.get("note_tries", 0) + 1
            if prior["note_tries"] >= NOTE_TRIES: prior.pop("note_due", None); prior.pop("note_tries", None); r["note_failed"] = True
    pj.parent.mkdir(parents=True, exist_ok=True)
    pj.write_text(json.dumps(prior), encoding="utf-8", newline="\n")
    return r

def main(argv):
    """Reads the stored day files (only days saved by a play review exist): a missing file is unknown, never 'no sessions'."""
    days = int(argv[0]) if argv[:1] else 14
    ev, missing = [], 0
    for i in range(days):
        p = playlog.HOME / "playlog" / f"{day_of(time.time() * 1000 - i * 86400_000)}.json"
        try: ev += json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): missing += 1
    if missing == days: print("game health P1 n: no stored day files, nothing to judge (the tick keeps the real check)"); return 0
    r = presence(ev, int(time.time() * 1000))
    print(f"game health P1 {r['c']}: last real day {r['last_real_day'] or 'none in window'}, probes arriving: {'yes' if r['probes_arriving'] else 'no'}, {r['verdict']}" + (f" ({missing} days have no stored file)" if missing else ""))
    return 1 if r["c"] == "r" else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
