# #2431: the ONE place that decides which python the owner scripts print in their next-step and undo lines.
# On the owner's PC `python3` is the broken Store alias; the real one is set in config (`owner_python`, config.local.toml wins).
# Helper module of the scripts (the leading _ keeps the flag test from running it as a script).
import sys
from pathlib import Path

DEFAULT = "C:/Users/97254/miniforge3/python.exe"

def python(cfg=None):
    """The python path to print: config `owner_python`, else DEFAULT. cfg=None reads the runner config (tools/runner/localcfg)."""
    if cfg is None:
        # #3259: sys.path is never changed here (taking an entry away while another thread imports made its import miss the stdlib): localcfg is loaded by file
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("_py_localcfg", Path(__file__).resolve().parents[1] / "runner" / "localcfg.py")
            lc = importlib.util.module_from_spec(spec); spec.loader.exec_module(lc)
            cfg = lc.load()
        except Exception: cfg = {}
    return str(cfg.get("owner_python") or DEFAULT)

def cmd(args, python=None):
    """'<python> <args>' for a printed next-step / undo line, e.g. cmd("tools/owner_scripts/2091_dot_read_key.py --revoke")."""
    return f"{python or globals()['python']()} {args}"
