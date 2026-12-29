"""The silent cloud worker's follow-up (#1057), split from runner.py (#5576: it may not grow, #5450): restart or owner push, and the lost-minutes line.
runner.py re-exports every name here (`from runner_silent import *`); runner's names are read through _R() at call time."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['RED_DEAD_S', 'silent_action', 'push_silent', 'record_silence', 'silence_line']

RED_DEAD_S = 600      # #5576: a silent session on a red-main P0 is replaced after 10 min, at once (never back to the queue first)

def silent_action(resumes):
    """First silence of the issue -> restart; silent again after that restart -> owner push."""
    return "restart" if resumes < 1 else "push"

def push_silent(n, url, minutes):
    try:
        import owner_push; owner_push.send(f"cloud worker for #{n} silent {minutes} min after a nudge and a restart ({url}); needs a look")
    except Exception: pass

def record_silence(n, minutes, now=None):
    now = _R().time.time() if now is None else now
    try:
        _R().RUNS.mkdir(parents=True, exist_ok=True)
        with open(_R().RUNS / "silence.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"t": now, "n": n, "min": minutes}) + chr(10))
    except OSError: pass

def silence_line(now=None):
    """The daily line: cloud minutes lost to silent workers in the last 24 h."""
    now = _R().time.time() if now is None else now
    rows = []
    try:
        for l in (_R().RUNS / "silence.jsonl").read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if now - d.get("t", 0) < 24 * 3600: rows.append(d)
    except OSError: pass
    return f"SILENCE: {sum(d.get('min', 0) for d in rows)} cloud minutes lost to silent workers in 24 h ({len(rows)} runs)"
