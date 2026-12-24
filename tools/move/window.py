#!/usr/bin/env python3
"""#5510 (part of #5303): the herdr window on the PC shows and drives the server's sessions, with herdr's own remote machines.
  python3 tools/move/window.py [--check]     add every server of the settings to the herdr app here (`hc machine add`); --check: say what is missing, change nothing
A server = a machine of [machines] with a `switch` command; its settings on the PC also need `herdr` (the ssh host) and `open` (link.py, for messages).
While the factory is away, away_view.py calls while_away(): messages from the server are typed here, and its blocked / done sounds are played here.
The `hc machine` and `hc notification` commands were not tried on a real herdr (there is no server yet): first day, docs/agents/two-machines.md."""
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _d in ("", "runner"): sys.path.insert(0, str(HERE.parent / _d))
import freeze as F, link, msg as M

SOUNDS = "away_sounds.json"      # the statuses of the last look

def servers(cfg):
    me, all_ = link.machines(cfg)
    return {n: s for n, s in all_.items() if n != me and s.get("switch")}

def missing(cfg, only=None):
    """The settings a server still lacks."""
    what = (("herdr", "the server's ssh host, for `hc machine add`"), ("open", "the command that runs tools/runner/link.py serve there, for messages"))
    return [f"{n}: no `{key}` under [machines.{n}] ({why})" for n, s in servers(cfg).items() if only in (None, n) for key, why in what if not s.get(key)]

def listed(name, out):
    """Pure: a whole column of a row of `hc machine list` is the name ("No server added yet." is one column, not a server)."""
    return any(name in (c.strip() for c in re.split(r"\t|\s{2,}|[|\u2502]", line)) for line in (out or "").splitlines())

def register(cfg, hc, say, check=False, only=None):
    """hc(*args) -> (rc, out). -> what is (still) not done; empty = every server is in the herdr app."""
    bad = []
    for n, s in servers(cfg).items():
        if only not in (None, n) or not s.get("herdr"): continue
        add = ("machine", "add", str(s["herdr"]), "--label", n)
        rc, out = hc("machine", "list")
        if rc == 0 and listed(n, out): say(f"{n} is in the herdr app already"); continue
        if check: bad.append(f"{n}: not in the herdr app yet: hc {' '.join(add)}"); continue
        rc, out = hc(*add)
        if rc: bad.append(f"{n}: `hc {' '.join(add)}` failed (rc {rc}): {(out or '').strip()[:200]}")
        else: say(f"{n} added to the herdr app")
    return bad

def deliver(runs, hc=None):
    """link.tick's hand-over on a machine with no watchdog: type the message at once -> True when it arrived."""
    def one(env):
        r = M.send(env["from"], env["to"], env["kind"], env["text"], re=env.get("re"), runs=runs, hc=hc, mid=env["id"], now=env["at"], origin=env["origin"])
        return r["rc"] == 0 and not r.get("not_sent")
    return one

def changes(before, terminals):
    """Pure -> ([(session, "request" | "done")], the statuses now). before None = the first look: no sound."""
    now = {str(t.get("name")): str(t.get("status")) for t in terminals if t.get("state") == "live" and t.get("name")}
    events = []
    for name, st in now.items():
        old = (before or {}).get(name)
        if before is None or st == old: continue
        if st == "blocked": events.append((name, "request"))
        elif st == "done" or (st == "idle" and old == "working"): events.append((name, "done"))
    return events, now

def relay(runs, hc, machine):
    """Play herdr's blocked / done sound here for the other machine's sessions (from the data away_view.py pulled)."""
    runs = Path(runs)
    def read(p):
        try: return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): return None
    view = read(runs / "away_view" / "windows.json")
    if not isinstance(view, dict): return
    before = read(runs / SOUNDS)
    events, now = changes(before if isinstance(before, dict) else None, view.get("terminals") or [])
    (runs / SOUNDS).write_text(json.dumps(now), encoding="utf-8")
    for name, sound in events:
        rc, out = hc("notification", "show", f"{machine}: {name}", "--sound", sound)
        if rc: print(f"sound relay: hc notification show failed (rc {rc}): {(out or '').strip()[:200]}", file=sys.stderr)

def _hc(*a):
    import runner as R
    return R.hc(*a, timeout=60)

def while_away(runs, cfg):
    """One round of away_view.py's loop."""
    to = F.moved(runs)
    if not to: return
    for line in link.tick(runs, cfg, deliver=deliver(runs)): print(line, file=sys.stderr)
    if cfg.get("sound_relay", True): relay(runs, _hc, to)

def main(argv):
    if argv not in ([], ["--check"]): print("usage: python3 tools/move/window.py [--check]", file=sys.stderr); return 2
    cfg = link.load_cfg()
    if not servers(cfg): return 0
    bad = missing(cfg) + register(cfg, _hc, lambda t: print(f"OK      {t}"), check=bool(argv))
    for b in bad: print(f"MISSING {b}")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
