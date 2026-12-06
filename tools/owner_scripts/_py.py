# #2431: the ONE place that decides which python the owner scripts print in their next-step and undo lines.
# On the owner's PC `python3` is the broken Store alias; the real one is set in config (`owner_python`, config.local.toml wins).
# Helper module of the scripts (the leading _ keeps the flag test from running it as a script).
import sys
from pathlib import Path

DEFAULT = "C:/Users/97254/miniforge3/python.exe"

def python(cfg=None):
    """The python path to print: config `owner_python`, else DEFAULT. cfg=None reads the runner config (tools/runner/localcfg)."""
    if cfg is None:
        rd = str(Path(__file__).resolve().parents[1] / "runner")
        try:
            sys.path.insert(0, rd)
            import localcfg
            cfg = localcfg.load()
        except Exception: cfg = {}
        finally:      # remove only the one entry added here (a runner dir already on the path must stay)
            if sys.path and sys.path[0] == rd: del sys.path[0]
    return str(cfg.get("owner_python") or DEFAULT)

def cmd(args, python=None):
    """'<python> <args>' for a printed next-step / undo line, e.g. cmd("tools/owner_scripts/2091_dot_read_key.py --revoke")."""
    return f"{python or globals()['python']()} {args}"
