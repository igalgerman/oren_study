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

def presence(ev, now):
    auto = playlog.automated(ev)
    real, probe = set(), set()
    for sid, L in playlog.sessions(ev).items():
        d = day_of(L[0].get("t", 0))
        (probe if sid in auto else real).add(d)
    today = day_of(now)
    last = max(real) if real else None
    since = (_ord(today) - _ord(last)) if last else None
    recent = {day_of(now - i * 86400_000) for i in range(RED_DAYS)}
    probes = bool(probe & recent)
    red = since is None or since >= RED_DAYS
    return {"c": "r" if red else "g", "days_since": since, "last_real_day": last, "probes_arriving": probes,
            "verdict": "ok" if not red else "no_play" if probes else "logging_broken"}

def main(argv):
    days = int(argv[0]) if argv[:1] else 14
    ev = []
    for i in range(days):
        p = playlog.HOME / "playlog" / f"{day_of(time.time() * 1000 - i * 86400_000)}.json"
        try: ev += json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
    r = presence(ev, int(time.time() * 1000))
    print(f"game health P1 {r['c']}: last real day {r['last_real_day'] or 'none in window'}, probes arriving: {'yes' if r['probes_arriving'] else 'no'}, {r['verdict']}")
    return 1 if r["c"] == "r" else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
