# #2431: the ONE place that decides which python the owner scripts print in their next-step and undo lines.
# On the owner's PC `python3` is the broken Store alias; the real one is set in config (`owner_python`, config.local.toml wins).
# Helper module of the scripts (the leading _ keeps the flag test from running it as a script).
import sys
from pathlib import Path

DEFAULT = "C:/Users/97254/miniforge3/python.exe"

def _cfg():
    """The runner config (tools/runner/localcfg), {} when unreadable."""
    # #3259: sys.path is never changed here (taking an entry away while another thread imports made its import miss the stdlib): localcfg is loaded by file
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_py_localcfg", Path(__file__).resolve().parents[1] / "runner" / "localcfg.py")
        lc = importlib.util.module_from_spec(spec); spec.loader.exec_module(lc)
        return lc.load()
    except Exception: return {}

def python(cfg=None):
    """The python path to print: config `owner_python`, else DEFAULT."""
    return str((_cfg() if cfg is None else cfg).get("owner_python") or DEFAULT)

def main_checkout(cfg=None):
    """#3972: the folder the owner's one-line commands point at: config `main_checkout`, else the repo of this file."""
    return str((_cfg() if cfg is None else cfg).get("main_checkout") or Path(__file__).resolve().parents[2].as_posix())

def cmd(args, python=None):
    """'<python> <args>' for a printed next-step / undo line, e.g. cmd("tools/owner_scripts/2091_dot_read_key.py --revoke")."""
    if args.startswith("tools/"): args = f"{main_checkout()}/{args}"      # #4100: the printed command names the script by its FULL path: it works from any folder
    return f"{python or globals()['python']()} {args}"
