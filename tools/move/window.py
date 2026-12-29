#!/usr/bin/env python3
"""#5510 (part of #5303): the herdr window on the PC shows and drives the server's sessions, with herdr's own remote machines.
  python3 tools/move/window.py [--check]     add every server of the settings to the herdr app here (`hc machine add`); --check: say what is missing, change nothing
A server = a machine of [machines] with a `switch` command; its settings on the PC also need `herdr` (the ssh host) and `open` (link.py, for messages).
While the factory is away, away_view.py calls while_away(): messages from the server are typed here, and its blocked / done sounds are
played here (sounds.play; herdr 0.1.23 has no command for it), only for the sessions its `show_sessions` names.
The `hc machine` commands follow herdr 0.1.23's schema, not yet tried on a real server (there is none): first day, docs/agents/two-machines.md."""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _d in ("", "runner"): sys.path.insert(0, str(HERE.parent / _d))
import freeze as F, link, msg as M, sounds, term_adapter as TA

_seen = {}      # session -> its status at the last look (in the away loop's memory: after a restart the first look is silent)

def servers(cfg):
    me, all_ = link.machines(cfg)
    return {n: s for n, s in all_.items() if n != me and s.get("switch")}

def missing(cfg, only=None):
    """The settings a server still lacks."""
    what = (("herdr", "the server's ssh host, for `hc machine add`"), ("open", "the command that runs tools/runner/link.py serve there, for messages"))
    return [f"{n}: no `{key}` under [machines.{n}] ({why})" for n, s in servers(cfg).items() if only in (None, n) for key, why in what if not s.get(key)]

def listed(out):
    """Pure: the names in `hc machine ls` ({"machines": [{"name": ...}]} when captured, herdr 0.1.23), None = not that list."""
    try: d = json.loads(out or "")
    except ValueError: d = TA.parse_json(out)      # a warning line before it
    rows = d.get("machines") if isinstance(d, dict) else None
    names = [r.get("name") if isinstance(r, dict) else None for r in rows] if isinstance(rows, list) else [None]
    return names if all(isinstance(n, str) and n for n in names) else None      # a row with no name: not the list we know (#5260)

def register(cfg, hc, say, check=False, only=None):
    """hc(*args) -> (rc, out). -> (what failed, what a run without check would add); both empty = every server is in the herdr app."""
    bad, todo = [], []
    for n, s in servers(cfg).items():
        if only not in (None, n) or not s.get("herdr"): continue
        add = ("machine", "add", str(s["herdr"]), "--name", n)
        rc, out = hc("machine", "ls")
        names = listed(out) if rc == 0 else None
        if names is None: bad.append(f"{n}: `hc machine ls` failed (rc {rc}): {(out or '').strip()[:200]}"); continue
        if n in names: say(f"{n} is in the herdr app already"); continue
        if check: todo.append(f"{n}: not in the herdr app yet: hc {' '.join(add)}"); continue
        rc, out = hc(*add)
        if rc: bad.append(f"{n}: `hc {' '.join(add)}` failed (rc {rc}): {(out or '').strip()[:200]}")
        else: say(f"{n} added to the herdr app")
    return bad, todo

def deliver(runs, hc=None):
    """link.tick's hand-over on a machine with no watchdog: type the message at once -> True when it arrived."""
    def one(env):
        r = M.send(env["from"], env["to"], env["kind"], env["text"], re=env.get("re"), runs=runs, hc=hc, mid=env["id"], now=env["at"], origin=env["origin"])
        return r["rc"] == 0 and not r.get("not_sent")
    return one

def changes(before, now):
    """Pure -> "blocked" | "done" | "": the one sound for what changed between two looks {session: status}; blocked wins. A session not seen before is silent."""
    new = {(before[n], st) for n, st in now.items() if n in before and before[n] != st}
    if any(st == "blocked" for _, st in new): return "blocked"
    return "done" if any(st == "done" or (was, st) == ("working", "idle") for was, st in new) else ""

def sound(runs):
    """#5303: the server's shown sessions sound here as they did when they ran here. Reads what away_view.py fetched; no answer = the old data = no change."""
    import recover
    view = Path(runs) / "away_view"
    try:
        terms = json.loads((view / "windows.json").read_text(encoding="utf-8"))["terminals"]
        cfg = {"show_sessions": json.loads((view / "show_sessions.json").read_text(encoding="utf-8"))}
        now = {t["name"]: t.get("status") for t in terms if isinstance(t, dict) and t.get("state") == "live" and t.get("name") and recover.shown(t["name"], cfg)}
    except (OSError, ValueError, KeyError, TypeError): return
    which = changes(_seen, now)
    _seen.clear(); _seen.update(now)
    if not which: return
    try: sounds.play(which, log=lambda t: print(t, file=sys.stderr))
    except Exception as e: print(f"sounds: {which} was not played: {e!r}", file=sys.stderr)

def _hc(*a):
    import runner as R
    return R.hc(*a, timeout=60)

def while_away(runs, cfg):
    """One round of away_view.py's loop."""
    if not F.moved(runs): _seen.clear(); return
    sound(runs)
    for line in link.tick(runs, cfg, deliver=deliver(runs)): print(line, file=sys.stderr)

def main(argv):
    if argv not in ([], ["--check"]): print("usage: python3 tools/move/window.py [--check]", file=sys.stderr); return 2
    cfg = link.load_cfg()
    if not servers(cfg): return 0
    failed, todo = register(cfg, _hc, lambda t: print(f"OK      {t}"), check=bool(argv)); bad = missing(cfg) + failed + todo
    for b in bad: print(f"MISSING {b}")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
