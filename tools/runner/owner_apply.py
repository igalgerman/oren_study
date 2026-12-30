"""#2025 owner scripts run automatically after ONE approval of their kind (no more 'owner runs a script').
The applier runs tools/owner_scripts/<name> by itself when ALL hold: the script is on the allow-list (owner_apply_allow.json, by kind), the
owner approved that exact allow-list (digest, recorded only while his gate on the issue is OPEN), the source has --check, a backup and an
Undo line, it has no hard stop (settings, permissions, instruction files, credentials/secrets, force push), and its --check exits 0.
Otherwise: nothing runs, one owner to-do item is filed. Every run/refusal = one audit row in the private data folder of tools/playlog.py (owner_apply/audit.jsonl)
(private, never in the repo); a run posts one line: what changed, backup and undo come from the script's own output.
CLI: owner_apply.py run <script.py> | approve (needs `owner_q.py gate '#2025' --yes` OPEN) | summary (one daily line)
Docs: docs/agents/owner-apply.md. The agents never edit the allow-list without the owner's word."""
import argparse, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
def _no_window(): return 0x08000000 if os.name == "nt" else 0   # #284/#1861: no console flash
class R: no_window = staticmethod(_no_window)
SCRIPTS = HERE.parent / "owner_scripts"
ALLOW = HERE / "owner_apply_allow.json"
ISSUE = 2025
HARD = [  # (reason, regex) over the script source: these are never automated
    ("settings/permissions", r"\.claude/settings|settings\.local\.json|[\"']permissions[\"']"),
    ("instruction files", r"CLAUDE\.md|FLOW\.md|HOWTO\.md"),
    ("secrets/credentials", r"gh\s+secret|/actions/secrets|api\.cloudflare\.com|getpass|\binput\("),
    ("force push", r"--force|push\s+-f\b|force-with-lease"),
]

def homedir(): return Path(__import__("playlog").HOME) / "owner_apply"   # the private data folder, same as tools/playlog.py
def load_allow(): return json.loads(ALLOW.read_text(encoding="utf-8"))
def digest(allow): return hashlib.sha256(json.dumps(allow["kinds"], sort_keys=True).encode()).hexdigest()

def last_notice(f0):
    """#2566: when the 'allow-list changed' to-do was last raised (owner_apply/changed.json); two days ago when unknown."""
    try: return json.loads(Path(f0).read_text())["at"]
    except (OSError, ValueError, KeyError): return -86400 * 2

def approved(allow, home=None):
    try: return json.loads(((home or homedir().parent) / "owner_apply" / "approved.json").read_text())["digest"] == digest(allow)
    except (OSError, ValueError, KeyError): return False

def approve(allow, home=None, gate_open=False):
    """Record the owner's one-time word for THIS allow-list. Only while his gate is open; -> bool."""
    if not gate_open: return False
    d = (home or homedir().parent) / "owner_apply"; d.mkdir(parents=True, exist_ok=True)
    (d / "approved.json").write_text(json.dumps({"digest": digest(allow), "at": time.time()})); return True

def ever_approved(home=None): return ((home or homedir().parent) / "owner_apply" / "approved.json").exists()

def main_approve_changed(allow, home, dig, gate_open_=True):
    """Re-approval of a changed list: only with the exact digest prefix the owner read (and his gate open)."""
    return len(dig) >= 12 and digest(allow).startswith(dig) and approve(allow, home, gate_open=gate_open_)

def hard_stop(text):
    for why, rx in HARD:
        if re.search(rx, text): return why
    return None

def kind_of(name, allow):
    return next((k for k, v in allow["kinds"].items() if name in v), None)

def audit(home, row):
    d = (home or homedir().parent) / "owner_apply"; d.mkdir(parents=True, exist_ok=True)
    with open(d / "audit.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(dict(row, at=int(row.get('at') or time.time()))) + "\n")

def _run(path, check):
    p = subprocess.run([sys.executable, str(path)] + (["--check"] if check else []), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, creationflags=R.no_window())
    return p.returncode, (p.stdout or p.stderr).strip()

def apply(name, scripts=None, allow=None, home=None, todo=None, now=None):
    """-> ('ran'|'refused', one line). A refusal changes nothing and files one owner to-do item via todo(title)."""
    scripts = scripts or SCRIPTS; allow = allow or load_allow(); home = home or homedir().parent
    def refuse(why):
        audit(home, {"script": name, "result": "refused", "why": why, "at": now})
        if todo: todo(f"owner script {name} not run automatically: {why}")
        return "refused", f"{name}: refused ({why})"
    kind = kind_of(name, allow)
    if not kind: return refuse("kind not on the allow-list")
    if not approved(allow, home): return refuse("allow-list not approved by the owner")
    path = Path(scripts) / name
    if not path.exists(): return refuse("script file not found")
    src = path.read_text(encoding="utf-8")
    if (w := hard_stop(src)): return refuse(f"hard stop: {w}")
    if "--check" not in src or "undo" not in src.lower() or "backup" not in src.lower(): return refuse("no --check / backup / undo in the script")
    rc, out = _run(path, True)
    if rc != 0: return refuse(f"--check failed (exit {rc})")
    rc, out = _run(path, False)
    audit(home, {"script": name, "kind": kind, "result": "ran" if rc == 0 else "failed", "rc": rc, "at": now})
    last = (out.splitlines() or [""])[-1][:300]
    if rc != 0:
        if todo: todo(f"owner script {name} stopped half-way (exit {rc})")
        return "refused", f"{name}: failed exit {rc}: {last}"
    return "ran", f"{name} ({kind}) ran by itself: {last}"

def summary(home=None, since=None):
    f = (home or homedir().parent) / "owner_apply" / "audit.jsonl"; since = since or time.time() - 86400
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []
    rows = [r for r in rows if r["at"] >= since]
    return f"owner scripts, last 24 h: {sum(r['result'] == 'ran' for r in rows)} ran, {sum(r['result'] != 'ran' for r in rows)} refused/failed"

def gate_open():
    """True while the owner's gate on the issue (owner_q.py gate '#2025' --yes) is OPEN."""
    try: return subprocess.run([sys.executable, str(HERE / "owner_q.py"), "gate", f"#{ISSUE}", "--yes"], capture_output=True, timeout=60, creationflags=R.no_window()).returncode == 0
    except (OSError, subprocess.SubprocessError): return False

def tick(scripts=None, allow=None, home=None, todo=None, now=None, gate=None):
    """#2025: the watchdog's call. Runs every allow-listed script that exists and has not run yet, by itself. Quiet until the owner approved the list.
    A refused script is tried again (and its to-do item filed again) at most once a day. -> list of apply() results."""
    allow = allow or load_allow(); home = home or homedir().parent; now = now or time.time()
    if not approved(allow, home):
        if ever_approved(home):
            # review fix: the gate stays OPEN after his first answer, so it is NOT a word for a changed list. A changed list is refused
            # until the owner confirms its exact digest (`owner_apply.py approve --digest <d>`); one to-do item a day says so.
            f0 = home / "owner_apply" / "changed.json"
            last = last_notice(f0)
            if todo and now - last >= 86400:
                todo(f"owner_apply allow-list changed since his approval (digest {digest(allow)[:12]}): confirm with: owner_apply.py approve --digest {digest(allow)[:12]}")
                f0.write_text(json.dumps({"at": now}))
            return []
        # the FIRST word is recorded here, by the tick itself, while his gate is OPEN (nobody has to run `approve`)
        if not approve(allow, home, gate_open=(gate or gate_open)()): return []
    f = home / "owner_apply" / "audit.jsonl"
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []
    out = []
    for k, names in allow["kinds"].items():
        for n in names:
            mine = [r for r in rows if r["script"] == n]
            if not (Path(scripts or SCRIPTS) / n).exists() or any(r["result"] == "ran" for r in mine): continue
            if mine and now - mine[-1]["at"] < 86400: continue
            out.append(apply(n, scripts=scripts, allow=allow, home=home, todo=todo, now=now))
    return out

def _todo(title):
    steps = "Open the issue"
    m = re.search(r"owner script ([\w-]+\.py)", title)
    if m:      # #3972: ONE ready command
        sys.path.insert(0, str(HERE.parent)); import owner_run as OR
        steps = OR.paste_step(m[1])
    r = subprocess.run([sys.executable, str(HERE / "owner_todo.py"), "add", "--project", "infra", "--issue", str(ISSUE), "--title", title, "--steps", steps, "--no-check-why", "the owner script runs once; the owner taps done", "--keep", "settings", "--waits", f"משימה #{ISSUE} מחכה לצעד הזה", "--gate-refused"], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=R.no_window())
    if r.returncode != 0: print("owner_apply: could not file the owner to-do item: " + (r.stderr or r.stdout).strip()[:200], file=sys.stderr)
    return r.returncode == 0

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("script"); sub.add_parser("approve").add_argument("--digest", default=""); sub.add_parser("summary")
    a = ap.parse_args(argv)
    if a.cmd == "summary": print(summary()); return 0
    if a.cmd == "approve":
        ok = gate_open()
        if ever_approved() and not approved(load_allow()):
            ok = main_approve_changed(load_allow(), None, a.digest, ok)
            print("approved the changed list" if ok else "the allow-list changed: pass --digest <the 12 characters from the to-do item> (the owner reads the list first)"); return 0 if ok else 1
        print("approved" if approve(load_allow(), gate_open=ok) else "owner gate is closed: nothing recorded"); return 0 if ok else 1
    r = apply(a.script, todo=_todo); print(r[1]); return 0 if r[0] == "ran" else 1

if __name__ == "__main__": sys.exit(main())
