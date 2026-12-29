#!/usr/bin/env python3
"""#5699 (owner only, a key): send the PC's API key file to the server and switch the credit review lane on there. Run on the PC, in the factory's folder:
    python3 tools/owner_run.py --only 5699
The key goes over ssh on stdin only (never printed, never on a command line) into the server's ~/.oren/anthropic_key (mode 600), and the two switches
[credit_review] enabled / autoreload_off_confirmed = true go into the server's tools/runner/config.local.toml. Running it is your word that auto-reload is OFF.
Both files are backed up on the server first; --undo puts back what was there. --check changes nothing and sends no key. Agents do not run it.
--host = the ssh name of the server. --checkout = its checkout, from that user's home. Test: tools/test_owner_script_5699.py"""
import argparse, io, json, os, re, subprocess, sys, time, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "runner"))
import _py

LOCAL = "tools/runner/config.local.toml"
ON = {"enabled": True, "autoreload_off_confirmed": True}

class Wrong(Exception): pass

def set_switches(text, values):
    """Pure: `text` with the [credit_review] keys of `values` set (None = the line removed). Wrong when the file cannot be edited safely."""
    try: d = tomllib.loads(text)
    except ValueError as e: raise Wrong(f"config.local.toml does not read ({e})")
    new = text if not text or text.endswith("\n") else text + "\n"
    head = re.search(r"(?m)^[ \t]*\[credit_review\][^\n]*\n", new)
    if not head:
        if all(v is None for v in values.values()): return text
        new += "[credit_review]\n"; start = len(new)
    else: start = head.end()
    nxt = re.search(r"(?m)^[ \t]*\[", new[start:])
    end = start + nxt.start() if nxt else len(new)
    body = new[start:end]
    for k, v in values.items():
        line = "" if v is None else f"{k} = {json.dumps(v)}\n"
        body, found = re.subn(rf"(?m)^[ \t]*{k}[ \t]*=[^\n]*\n", line, body)
        if not found: body = line + body
    new = new[:start] + body + new[end:]
    table = {k: v for k, v in {**d.get("credit_review", {}), **values}.items() if v is not None}
    want = {k: v for k, v in {**d, "credit_review": table}.items() if k != "credit_review" or v}
    try: got = tomllib.loads(new)
    except ValueError: got = None
    if got is None or {k: v for k, v in got.items() if k != "credit_review" or v} != want: raise Wrong("config.local.toml cannot be edited safely")
    return new

def put(path, text, mode=None):
    """Atomic write; with `mode` the file never exists with wider rights."""
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_name(path.name + ".tmp5699")
    if tmp.exists(): tmp.unlink()
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode or 0o666), "w", encoding="utf-8", newline="") as f: f.write(text)
    if mode: os.chmod(tmp, mode)
    os.replace(tmp, path)

def private_backups():
    import scrub
    return scrub.HOME / "owner_backups"

def receive(check, undo, root, backups, stdin, key_path, marks):
    """The server's side: one JSON line back. The key is read from stdin only and never written to the answer."""
    import owner_run as OR
    try:
        cfg = Path(root) / LOCAL; record = key_path.parent / "5699_undo.json"; kept = key_path.with_name(key_path.name + ".before-5699")
        if not cfg.is_file(): raise Wrong(f"no {cfg}: run `bash tools/setup/setup.sh` there first")
        old = cfg.read_text(encoding="utf-8"); marks = marks or OR.home_dir()
        if undo:
            if not record.is_file(): raise Wrong("nothing to undo here")
            was = json.loads(record.read_text(encoding="utf-8")); new = set_switches(old, was["switches"])
            if check: lines = [f"WOULD restore {cfg} and {key_path}"]
            else:
                put(cfg, new)
                if was["had_key"]: os.replace(kept, key_path)
                elif key_path.exists(): key_path.unlink()
                record.unlink(); done = OR.read_state(marks)
                if done.pop("5699", None): put(Path(marks) / "owner_run_state.json", json.dumps({"done": done}, indent=1))
                lines = [f"CHANGED restored {cfg} and {key_path}"]
        else:
            new = set_switches(old, ON)
            if check: lines = [f"WOULD write the key file {key_path} (mode 600) and switch the lane on in {cfg}"]
            else:
                key = stdin.readline().strip()
                if not key: raise Wrong("no key arrived")
                had = key_path.is_file()
                if had and key_path.read_text(encoding="utf-8").strip() == key and new == old: lines = ["already done"]
                else:
                    if not record.exists():      # the FIRST run's record is the way back
                        if had: put(kept, key_path.read_text(encoding="utf-8"), 0o600)
                        put(record, json.dumps({"had_key": had, "switches": {k: tomllib.loads(old).get("credit_review", {}).get(k) for k in ON}}))
                    bak = Path(backups or private_backups()) / f"5699-{time.strftime('%Y%m%d-%H%M%S')}-config.local.toml"
                    put(bak, old)
                    put(key_path, key + "\n", 0o600); put(cfg, new)
                    lines = [f"Backup: {bak}", f"CHANGED wrote {key_path} (mode 600) and {cfg}"]
                OR.mark_done(marks, "5699")      # the server's to-do check (script-done) reads it: the card closes
        ok = True
    except (Wrong, OSError, ValueError, KeyError) as e: ok, lines = False, [str(e)]
    print(json.dumps({"ok": ok, "lines": lines})); return 0 if ok else 1

def _run(argv, data=""):
    try: p = subprocess.run(argv, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout

def parser():
    ap = argparse.ArgumentParser(prog="5699_credit_key.py", allow_abbrev=False, description="send the API key to the server and switch the credit lane on")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, send no key")
    ap.add_argument("--undo", action="store_true", help="put back what the server had before")
    ap.add_argument("--host", default="factory", help="the ssh name of the server (default: factory)")
    ap.add_argument("--checkout", default="factory/a", help="its checkout, from the home of the ssh user (default: factory/a)")
    ap.add_argument("--receive", action="store_true", help="the server's side (used by this script itself)")
    return ap

def main(argv, root=ROOT, run=_run, backups=None, stdin=None, key_path=None, marks=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 wrong flag or no answer after the key was sent."""
    try: a = parser().parse_args(argv)
    except SystemExit as e: return e.code
    import credit_review as CR
    key_path = Path(key_path or CR.key_file())
    if a.receive: return receive(a.check, a.undo, root, backups, stdin or sys.stdin, key_path, marks)
    if not re.fullmatch(r"\w[\w.@-]*", a.host) or not re.fullmatch(r"[\w/][\w./-]*", a.checkout):
        print("--host or --checkout is not a plain name. Nothing changed."); return 1
    key = "" if a.undo else CR.read_key(key_path)
    if not a.undo and (not key or len(key.split()) != 1): print(f"No key (one line) in {key_path}. Nothing changed."); return 1
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", a.host, "python3", f"{a.checkout}/tools/owner_scripts/{Path(__file__).name}", "--receive"]
    ssh += ["--undo"] if a.undo else []

    def server(check, data=""):
        _, out = run(ssh + (["--check"] if check else []), data)
        try: got = json.loads(out.strip().splitlines()[-1]); return got["ok"], got["lines"]
        except (IndexError, ValueError, KeyError, TypeError): return None

    got = server(True)      # the server is read before the key leaves the PC
    if got is None: print(f"The server did not answer over `ssh {a.host}` (is its checkout up to date?). Nothing changed."); return 1
    if not got[0]: print(f"server: {'; '.join(got[1])}. Nothing changed."); return 1
    if a.check:
        for line in got[1]: print(f"server: {line}")
        print("CHECK: nothing changed, no key was sent."); return 0
    got = server(False, key + "\n" if key else "")
    if got is None: print("The server did not answer while writing: run again with --check."); return 2
    for line in got[1]: print(f"server: {line}")
    if not got[0]: return 1
    if not a.undo: print("Done. Undo: " + _py.cmd(f"tools/owner_scripts/{Path(__file__).name} --undo"))
    return 0

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass
    if not parser().parse_args(sys.argv[1:]).check and (os.environ.get("CLAUDECODE") or os.environ.get("OREN_ROLE")):
        print("This sends a key: the owner runs it in a terminal, agents do not. Nothing changed."); sys.exit(1)
    sys.exit(main(sys.argv[1:]))
