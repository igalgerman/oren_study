"""#1837: the owner's overrides live in tools/runner/config.local.toml (untracked, in .gitignore) and win over config.toml, table by
table (a key in the local file replaces the same key; other keys of the table stay). config.toml stays clean, so the main checkout
fast-forwards (runner.sync_main). A missing or broken local file is ignored (config.toml alone); local_error() says why, for an alarm.
Move the current overrides there: tools/owner_scripts/1837_config_local.py (owner to-do item config-local-move).
#5858: an override for a limited time: `python3 tools/runner/localcfg.py temp KEY VALUE --until "YYYY-MM-DD HH:MM"` (Israel time). The end time is kept in
.runs/temp_overrides.json; the watchdog (temp_override_tick) puts the previous value back after it, so no timer can be lost in a restart.
#6177: [role_routing] (which tool runs each step) is the owner's: it comes from OWNER_FILE, read last, which only root can write (tools/owner_scripts/6177_role_switch.py).
#5315: every machine path (checkouts, work folders, python, bash, the terminal tool) is a key of these two files; the code holds none (CI: tools/test_machine_paths.py)"""
import json, os, re, stat, sys, time, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = "config.local.toml"
CONFIG = HERE / "config.toml"   # the tracked runner config; every reader goes through load()/load_file() (CI: tools/test_localcfg_readers.py)

# #6177: a fixed path on purpose: a setting or an environment variable that names it would let an agent point it at a file of its own
OWNER_FILE = "/etc/factory-routing.toml"
OLD_SWITCH = ("worker", "reviewer", "tester")      # the steps the older router switch (#5061, config.local.toml) may still set to "router" while the owner's file is not there

def owner_only(st):
    """Pure: a plain file of root that nobody else can write."""
    return stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022

def owner_rows():
    """The owner's [role_routing] rows, or None: no file, not root's own, or broken."""
    try:
        if not owner_only(os.lstat(OWNER_FILE)): return None
        rows = _read(OWNER_FILE).get("role_routing")
    except (OSError, ValueError): return None
    return {k: v for k, v in rows.items() if isinstance(v, str)} if isinstance(rows, dict) else None

def owner_last(c):
    """The config with the owner's rows over it. Without his file no step leaves Claude but by the older router switch: config.local.toml is a file agents write."""
    rows, had = owner_rows(), c.get("role_routing")
    if rows is None and not isinstance(had, dict): return c
    had = {k: v if v == "router" and k in OLD_SWITCH else "claude" for k, v in had.items()} if isinstance(had, dict) else {}
    return {**c, "role_routing": {**had, **(rows or {})}}

def merge(base, over):
    """Pure: over wins; tables merge key by key."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out

def _read(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))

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
    try: c = merge(base, _read(p)) if p.exists() else base
    except (OSError, ValueError): c = base
    return owner_last(c) if path.name == CONFIG.name else c

def load(here=None):
    """config.toml with config.local.toml over it. The ONE reader of tools/runner/config.toml (CI: tools/test_localcfg_readers.py)."""
    return load_file(Path(here) / CONFIG.name if here else CONFIG)

# ---------- #5858: temporary overrides ----------
TEMP = "temp_overrides.json"   # in the run folder: {key: {"value", "had", "previous", "until" (epoch)}}
PLAIN = (bool, int, float, str)

def _runs(runs): return Path(runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs")

def _records(path):
    """-> the records ({} = no file). Raises ValueError/OSError when it cannot be read or has another shape."""
    if not path.exists(): return {}
    d = json.loads(path.read_text(encoding="utf-8"))
    if not (isinstance(d, dict) and all(isinstance(r, dict) and {"value", "had", "previous", "until"} <= set(r) and type(r["until"]) in (int, float) for r in d.values())):
        raise ValueError("not a table of override records")
    return d

def _save(path, records):
    import atomic_io
    if not records: return path.unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(path, json.dumps(records))

def _same(a, b): return type(a) is type(b) and a == b

def _write_key(path, key, had, value):
    """Set (had) or remove the top-level `key` of the local file; comments and every other line stay. Raises, writing nothing, when the file
    does not parse or the result would not be exactly the old settings with this one change."""
    import atomic_io
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    want = tomllib.loads(text)
    lines = text.split("\n")
    top = next((i for i, l in enumerate(lines) if l.lstrip().startswith("[")), len(lines))
    at = next((i for i in range(top) if re.match(rf"\s*{key}\s*=", lines[i])), None)
    if had:
        want[key] = value
        line = f"{key} = {json.dumps(value)}"      # JSON spells plain values as TOML does
        if at is not None: lines[at] = line
        elif top < len(lines): lines[top:top] = [line]
        else: lines = (text.rstrip("\n") + "\n" if text.strip() else "").split("\n")[:-1] + [line, ""]
    else:
        want.pop(key, None)
        if at is not None: del lines[at]
    new = "\n".join(lines)
    if tomllib.loads(new) != want: raise ValueError(f"{key} is not a plain one-line value in {LOCAL}")
    atomic_io.write_text(path, new, newline="\n")

def temp_set(key, value, until, here=None, runs=None, now=None):
    """Override the top-level `key` with `value` up to the epoch `until`. Raises ValueError/OSError, changing nothing."""
    local, path = Path(here or HERE) / LOCAL, _runs(runs) / TEMP
    if not re.fullmatch(r"[A-Za-z0-9_]+", key) or type(value) not in PLAIN: raise ValueError("only a top-level key with a plain value")
    if until <= (time.time() if now is None else now): raise ValueError("the end time is not in the future")
    records = _records(path)
    cur = _read(local) if local.exists() else {}
    if key in cur and type(cur[key]) not in PLAIN: raise ValueError(f"{key} is not a plain value in {LOCAL}")
    old = records.get(key)
    if old and key in cur and _same(cur[key], old["value"]): had, previous = old["had"], old["previous"]    # set again: the value from before the first one stays
    else: had, previous = key in cur, cur.get(key)
    _save(path, {**records, key: {"value": value, "had": had, "previous": previous, "until": until}})    # first: an override is never without its end
    try: _write_key(local, key, True, value)
    except (OSError, ValueError):
        _save(path, records); raise

def temp_tick(now, here=None, runs=None, tell=print, alarm=None):
    """Put back the previous value of every override past its end, once (one `tell` line). A value changed by hand is left, with one
    `alarm(subject, text)`; an unreadable file alarms and changes nothing. -> the keys that had a record (the caller re-reads them)."""
    warn = alarm or (lambda subject, text: tell(text))
    local, path = Path(here or HERE) / LOCAL, _runs(runs) / TEMP
    try: records = _records(path)
    except (OSError, ValueError) as e:
        warn("file", f"WATCHDOG (#5858): {path} is unreadable ({e}); no temporary override is ended until it is fixed. Who must act: the orchestrator."); return []
    keys, keep = list(records), dict(records)
    for key, r in records.items():
        if now < r["until"]: continue
        try:
            cur = _read(local) if local.exists() else {}
            if (key in cur) == r["had"] and (not r["had"] or _same(cur[key], r["previous"])): del keep[key]; continue      # already as before
            if key not in cur or not _same(cur[key], r["value"]):
                warn(key, f"WATCHDOG (#5858): the temporary override of {key} ended, but {LOCAL} was changed meanwhile; left as it is. Who must act: the orchestrator.")
            else:
                _write_key(local, key, r["had"], r["previous"])
                tell(f"WATCHDOG (#5858): the temporary override {key} = {json.dumps(r['value'])} ended; the previous value is back.")
            del keep[key]
        except (OSError, ValueError) as e:
            warn(key, f"WATCHDOG (#5858): the temporary override of {key} ended but could not be undone ({e}); it is tried again. Who must act: the orchestrator.")
    if keep != records: _save(path, keep)
    return keys

def main(argv, here=None, runs=None):
    """`temp KEY VALUE --until "YYYY-MM-DD HH:MM"` (Israel time; VALUE as in TOML: false, 99, '"text"'). -> exit code."""
    import argparse, calendar, israel_time
    ap = argparse.ArgumentParser(prog="localcfg.py", description="A temporary override of a config.local.toml key (#5858).", allow_abbrev=False)
    ap.add_argument("command", choices=["temp"]); ap.add_argument("key"); ap.add_argument("value"); ap.add_argument("--until", required=True)
    a = ap.parse_args(argv)
    if here is None:   # #4026: a worktree writes to the main checkout, where the watchdog reads
        import msg
        runs = runs or msg._runs(); here = msg.shared_runs(HERE).parent
    try:
        wall = calendar.timegm(time.strptime(a.until, "%Y-%m-%d %H:%M"))
        until = wall - 3600 * israel_time.offset_hours(wall - 3 * 3600)
        temp_set(a.key, tomllib.loads("v = " + a.value)["v"], until, here, runs)
    except (OSError, ValueError) as e: print(f"Nothing changed: {e}"); return 1
    print(f"{a.key} = {a.value} until {israel_time.fmt(until)} (Israel); then the watchdog puts the previous value back."); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
