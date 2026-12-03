"""#1837: the owner's overrides live in tools/runner/config.local.toml (untracked, in .gitignore) and win over config.toml, table by
table (a key in the local file replaces the same key; other keys of the table stay). config.toml stays clean, so the main checkout
fast-forwards (runner.sync_main). A missing or broken local file is ignored (config.toml alone); local_error() says why, for an alarm.
Move the current overrides there: python3 tools/owner_scripts/1837_config_local.py [--check]"""
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = "config.local.toml"

def merge(base, over):
    """Pure: over wins; tables merge key by key."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out

def _read(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))

def local_error(here=None):
    """'' = no local file or it reads fine; else why it is ignored."""
    p = Path(here or HERE) / LOCAL
    if not p.exists(): return ""
    try: _read(p); return ""
    except (OSError, ValueError) as e: return f"{LOCAL} ignored ({e})"

def load(here=None):
    """config.toml with config.local.toml over it."""
    here = Path(here or HERE)
    base = _read(here / "config.toml")
    p = here / LOCAL
    if not p.exists(): return base
    try: return merge(base, _read(p))
    except (OSError, ValueError): return base
