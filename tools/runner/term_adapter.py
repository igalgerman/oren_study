"""The terminal seam (#4647): one thin adapter between the factory and the tool that holds its windows.

8 verbs: list, read, send, keys, status, run, kill, wait. Herdr (the `hc` CLI) is the only backend. runner.hc / hc_raw / hc_json
call `gated` / `raw` / `parse_json` here, so the spam gate (#4162), the factory marker (#4199), the per-tick hc_down skip (#2033)
and the journal line (#2895) stay exactly as they were. A second backend later is one more class with `call(args, timeout)`.
Herdr-only UI mods (`herdr-app do ...`, the board and dock) are not part of this seam.
Callers outside this file go through runner.hc or runner.TERMS; tools/runner/test_term_adapter_4647.py lists any direct call site."""
import json

VERBS = ("list", "read", "send", "keys", "status", "run", "kill", "wait")
CMD = "@terminals"      # #4995: an argv [CMD, verb, ...] given to a command runner (runner.run #4999, dot_ops._run, ...) is a seam call: it goes to runner.hc / hc_raw, never to a subprocess of its own

def log_cmd(log, cmd, rc, out):
    """One command and its result, appended to a run's log file."""
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n$ {' '.join(map(str, cmd))[:300]}\n{out}\n[exit {rc}]\n")

def run_seam(cmd, hc_raw, hc, log=None, timeout=None):
    """runner.run for a seam argv [CMD, verb, ...] (#4999): hc_raw is hc minus the spam gate, which only reads `send`. The log shows the real hc line."""
    rc, out = hc_raw(*cmd[1:], timeout=timeout)
    if log: log_cmd(log, (hc, *cmd[1:]), rc, out)
    return rc, out

class Herdr:
    """The herdr backend. exe: a callable that gives the hc path at call time (tests swap runner.HC); run(argv, timeout=) -> (rc, out)."""
    def __init__(self, exe, run): self.exe, self.run = exe, run
    def call(self, args, timeout=300):
        hc = self.exe()
        try: return self.run([hc, *args], timeout=timeout)
        except OSError as e:      # #4774: a missing/moved hc binary is a failed send, not a crashed watchdog step
            long_ = 206 in (getattr(e, "winerror", None), e.errno)      # #4794: WinError 206 = the text is too long for the command line
            return 127, f"cannot start hc ({hc}): {e.__class__.__name__}" + (" - command line too long (WinError 206)" if long_ else "")

def raw(args, backend, runs, timeout=300):
    """One backend call with the factory rules around it: hc_down skip in a watchdog tick, the factory marker on a send, the journal line."""
    import ghcache
    cap = ghcache.tick_cap()
    if cap and getattr(ghcache._TICK, "hc_down", False): return 124, "skipped: herdr timed out earlier in this watchdog tick"   # #2033: one hung hc call per tick, like gh
    if args[:1] == ("send",) and len(args) > 2:      # #4199: every factory line to a session carries the marker the handoff check skips
        import handoff; args = (*args[:2], handoff.factory_text(args[1], args[2]), *args[3:])
        import inspector_off      # #6835: a trial without the inspector: its messages go to the orchestrator
        new = inspector_off.route(str(args[1]), args[2], runs)
        if new is None: return 0, "kept, the inspector is off (#6835)"
        args = (args[0], *new, *args[3:])
        import inspector_queue      # #5286: only the owner's words are typed into the inspector's chat; the rest it reads from a queue
        if inspector_queue.hold(str(args[1]), args[2], runs): return 0, "queued for the inspector (#5286)"
    rc, out = backend.call(tuple(args), timeout=timeout)
    if rc == 0 and args[:1] == ("ls",) and "--json" in args: out = local_rows(out)
    if cap and rc == 124 and out.startswith("timed out"): ghcache._TICK.hc_down = True
    if args[:1] == ("send",) and len(args) > 1:
        try: import journal_events; journal_events.on_message(runs, str(args[1])[:40], rc)      # #2895: a message to a session (no text), and a wake that did not happen
        except Exception: pass
    return rc, out

def local_rows(out, cfg=None):
    """#5510: a herdr with an added machine may list that machine's terminals too: the factory here never counts or stops them.
    Dropped: only a row that names another machine of [machines] (its name or its `herdr` host); any other `machine` value stays."""
    d = parse_json(out); rows = d.get("terminals") if isinstance(d, dict) else None
    if not isinstance(rows, list): return out
    import link
    me, all_ = link.machines(link.load_cfg() if cfg is None else cfg)
    others = {str(x) for n, s in all_.items() if n != me for x in (n, s.get("herdr")) if x}
    mine = [t for t in rows if not isinstance(t, dict) or str(t.get("machine")) not in others]
    return out if len(mine) == len(rows) else json.dumps({**d, "terminals": mine})

def gated(args, raw_call, runs, timeout=300):
    """#4162: every `send` passes the spam gate (spam_gate.check, fail open); a dropped one is logged, not sent, and reports rc 0."""
    import spam_gate
    if args[:1] == ("send",) and len(args) > 2:
        try: ok, why = spam_gate.check(str(args[1]), args[2], runs)
        except Exception: ok, why = True, ""
        if not ok: return 0, "dropped by the spam gate (#4162): " + why
    res = raw_call(*args, timeout=timeout)
    if args[:1] == ("send",) and len(args) > 2 and res[0] == 0:
        try: spam_gate.delivered(str(args[1]), args[2], runs)      # recorded only after a delivered send: a failed one is retried, never taken for a repeat
        except Exception: pass
    return res

def parse_json(out):
    """The last line of the output that is JSON, else {} (the old hc_json)."""
    for line in reversed((out or "").strip().splitlines()):
        try: return json.loads(line)
        except ValueError: continue
    return {}

class Terminals:
    """The 8 verbs over an hc-like function hc(*args, timeout=) -> (rc, out) (runner.hc: gated, marked, journaled)."""
    def __init__(self, hc): self.hc = hc
    def list(self, timeout=30): return self.hc("ls", "--json", timeout=timeout)
    def read(self, name, lines=400, timeout=300): return self.hc("read", name, "--lines", str(lines), timeout=timeout)
    def send(self, name, text, timeout=30): return self.hc("send", name, text, timeout=timeout)
    def keys(self, name, *keys, timeout=300): return self.hc("keys", name, *keys, timeout=timeout)
    def status(self, name, timeout=300): return parse_json(self.hc("get", name, "--json", timeout=timeout)[1])
    def run(self, *args, timeout=300): return self.hc("run", *args, timeout=timeout)
    def kill(self, name, timeout=30): return self.hc("kill", name, timeout=timeout)
    def wait(self, name, timeout_s=120, timeout=300): return parse_json(self.hc("wait", name, "--timeout", str(timeout_s), "--json", timeout=timeout)[1])
