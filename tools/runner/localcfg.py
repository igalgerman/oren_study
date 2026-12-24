"""#1837: the owner's overrides live in tools/runner/config.local.toml (untracked, in .gitignore) and win over config.toml, table by
table (a key in the local file replaces the same key; other keys of the table stay). config.toml stays clean, so the main checkout
fast-forwards (runner.sync_main). A missing or broken local file is ignored (config.toml alone); local_error() says why, for an alarm.
Move the current overrides there: tools/owner_scripts/1837_config_local.py (owner to-do item config-local-move).
#5315: every machine path (checkouts, work folders, python, bash, the terminal tool) is a key of these two files; the code holds none (CI: tools/test_machine_paths.py)"""
import functools, pickle, re, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = "config.local.toml"
CONFIG = HERE / "config.toml"   # the tracked runner config; every reader goes through load()/load_file() (CI: tools/test_localcfg_readers.py)

def merge(base, over):
    """Pure: over wins; tables merge key by key."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out

@functools.lru_cache(maxsize=8)
def _parsed(text):
    return pickle.dumps(tomllib.loads(text))

def _read(path):
    """The file is read every time; only a text never seen is parsed (the factory reads its config hundreds of times a pass). A fresh copy per call."""
    return pickle.loads(_parsed(Path(path).read_text(encoding="utf-8")))

def native_path(p):
    """#5315: a Git Bash drive path in the form Windows programs read (drive letter + colon); any other path as is."""
    m = re.match(r"/([a-zA-Z])/", p)
    return m[1].upper() + ":" + p[2:] if m else p

def local_error(here=None):
    """'' = no local file or it reads fine; else why it is ignored."""
    p = Path(here or HERE) / LOCAL
    if not p.exists(): return ""
    try: _read(p); return ""
    except (OSError, ValueError) as e: return f"{LOCAL} ignored ({e})"

def load_file(path):
    """The config file at `path` with the config.local.toml next to it over it. Raises like tomllib when `path` itself is unreadable."""
    path = Path(path)
    base = _read(path)
    p = path.with_name(LOCAL)
    if not p.exists(): return base
    try: return merge(base, _read(p))
    except (OSError, ValueError): return base

def load(here=None):
    """config.toml with config.local.toml over it. The ONE reader of tools/runner/config.toml (CI: tools/test_localcfg_readers.py)."""
    return load_file(Path(here) / CONFIG.name if here else CONFIG)
