#!/usr/bin/env python3
"""#3123 game health: has a real child session been logged lately? ZERO tokens. READS play data, so it may never write GitHub (STRICT in tools/test_no_playdata_to_github.py, #786).

  python3 tools/game_health_presence.py [DAYS]    reads the stored day files HOME/playlog/<day>.json (tools/playlog.py day), prints ONE line

presence(ev, now) -> {c: g|r, days_since, last_real_day (a date or None), probes_arriving, verdict}.
Real = a session that playlog.automated() does not flag (auto:1, bot:1, spoofed agent: the rule of #1455/#1604/#2173; unflagged probes are #3130).
Red from 2 days without a real session. `probes_arriving` = an automated session in the last 2 days: red + probes arriving = no play (verdict no_play);
red + no probe = logging may be broken (verdict logging_broken). The result holds a date and flags only, never a count or play data."""
import json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import playlog

RED_DAYS = 2

def day_of(ms): return time.strftime("%Y-%m-%d", time.localtime(ms / 1000))

def _ord(day): return int(time.mktime(time.strptime(day, "%Y-%m-%d")) // 86400)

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
    red = since is None or since >= RED_DAYS
    young = prior is not None and last is None and _ord(today) - _ord(prior.get("first_seen") or today) < RED_DAYS
    c = "n" if young else "r" if red else "g"
    return {"c": c, "days_since": since, "last_real_day": last, "probes_arriving": probes,
            "verdict": "ok" if c != "r" else "no_play" if probes else "logging_broken"}

def update(home, ev, now):
    """The tick's entry (#3123): merge this window into HOME/game_health/presence.json (dates only) and return presence()."""
    pj = Path(home) / "game_health" / "presence.json"
    try: prior = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, ValueError): prior = {}
    prior = prior if isinstance(prior, dict) else {}
    prior.setdefault("first_seen", day_of(now))
    r = presence(ev, now, prior)
    prior["last_real_day"] = r["last_real_day"]
    probe = [day_of(L[0].get("t", 0)) for sid, L in playlog.sessions(ev).items() if sid in playlog.automated(ev) | playlog.adults(ev)]
    prior["last_probe_day"] = max(probe + ([prior["last_probe_day"]] if prior.get("last_probe_day") else [])) if probe or prior.get("last_probe_day") else None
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
