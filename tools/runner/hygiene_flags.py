"""#4343 one place for the switches of the task-hygiene parts (Build 1). No model, no owner config file.
state(name) -> a string from env HYGIENE_<NAME> (upper case, - as _), else .runs/hygiene_flags.json, else the default of FLAGS.
on(name) is True unless the state is "off"; log_only(name) is True when the state is "log". A fix flag set to "off" restores today's behaviour."""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

FLAGS = {   # name -> default state
    "intake-cap": "log",          # 1D: off | log | on (starts at log: counts, blocks nothing)
    "owner-summary": "on",        # 1E: off | on
    "still-true": "on",           # 1B shared check
    "diagnosis": "on", "health": "on", "main-red": "on", "alarm-text": "on", "bug-reports": "on",
    "batch": "on", "polish": "on", "canary": "on",   # 1B: one flag per creator fix, "off" = today's behaviour
}

def _runs():
    import runner as R
    return R.RUNS

def state(name, path=None):
    if name not in FLAGS: raise KeyError(f"unknown hygiene flag {name!r}")
    v = os.environ.get("HYGIENE_" + name.upper().replace("-", "_"))
    if v: return v.strip().lower()
    try:
        d = json.loads((Path(path) if path else _runs() / "hygiene_flags.json").read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get(name), str): return d[name].strip().lower()
    except (OSError, ValueError): pass
    return FLAGS[name]

def on(name, path=None): return state(name, path) != "off"
def log_only(name, path=None): return state(name, path) == "log"
