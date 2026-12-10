#!/usr/bin/env python3
"""Owner runner (#2547, #1486, #1673): the PERMANENT way the owner applies owner scripts. Agents never run THIS file (an agent runs an agent-kind script
through tools/runner/script_gate.py after the Opus approver, #2422).
The list is tools/owner_scripts/registry.json: per script id, file, status (pending / done / blocked / retired: not needed any more / standing: on-demand tool, never part of a run), kind ('agent' by default; 'owner-only' needs a
named KEEP reason or reason 'gate' (the gate refused it; run-time refusals live in gate_refused.json in the private home, #2648): money, secret, privacy, delete, force-push, or settings = edits CLAUDE.md or settings), secret (own prompted step), needs (id of a script that must be applied first, #3021: it runs after that one as its own step, or stays pending with the reason printed), added (UTC).
Every script in tools/owner_scripts/ must be in the registry (CI: tools/test_owner_run.py). A new script = one registry entry.
Run: step 1 runs --check of every pending script and prints a table; a failed check stops it (nothing changed). Step 2: ONE y/n for the routine pending
scripts (no secret; delete / privacy / gate-refused / 'waits' scripts are each their own y/N step, #2996), in registry order, stop at the first failure. Step 3: each secret script is its own prompted step (y/N, you type the secret).
One backup folder (outside the repo, path printed): a copy of every file the scripts can touch, plus the scripts' own backups (OREN_HOME points into it).
One undo: `--undo <folder>`. Done scripts are marked done (owner_run_state.json next to the backups). Nothing pending = it says so and prints nothing to run.
Alarm: a script pending for more than 2 h raises ONE alarm (watchdog -> Slack/Dot + orchestrator), see alarm_tick().
  --check  = dry run: only step 1 (the checks), changes NOTHING (no file, no backup, no question).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_run.py [--check]"""
import argparse, calendar, json, os, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "owner_scripts"
REGISTRY = SCRIPTS / "registry.json"
sys.path.insert(0, str(SCRIPTS)); import _py   # #2431: the python path to print
KEEP = ("money", "secret", "privacy", "delete", "force-push", "settings")   # the only reasons for kind owner-only (CLAUDE.md "Owner load")
GATE = "gate"     # #2648: reason of a script the script gate refused (the text is in gate_reason)
STATUS = ("pending", "done", "blocked", "standing", "retired")   # retired (#875) = not needed any more: registered (its file stays), never listed, checked, run or alarmed; standing (#2799) = a use-only-when-you-want tool: registered, never listed, checked, run or alarmed as a pending task
ALARM_H = 2
SKIP_FILES = ("TEMPLATE.py",)

def load_registry(path=None):
    return json.loads(Path(path or REGISTRY).read_text(encoding="utf-8"))["scripts"]

def problems(reg, scripts_dir=None):
    """The registry rules, [] when ok: unique ids, real files, valid status, owner-only has a KEEP reason, secret scripts are owner-only,
    and every script file of the folder is registered (an unregistered script is an error)."""
    sd = Path(scripts_dir or SCRIPTS); bad = []; seen = set(); files = set()
    for e in reg:
        i, f = e.get("id"), e.get("file")
        if i in seen: bad.append(f"duplicate id {i}")
        seen.add(i); files.add(f)
        if not (sd / str(f)).is_file(): bad.append(f"{i}: file {f} does not exist")
        if e.get("status") not in STATUS: bad.append(f"{i}: status must be one of {STATUS}")
        if e.get("kind", "agent") not in ("agent", "owner-only"): bad.append(f"{i}: kind must be agent or owner-only")
        if e.get("kind", "agent") == "owner-only" and e.get("reason") not in KEEP + (GATE,): bad.append(f"{i}: owner-only needs a KEEP reason {KEEP} or '{GATE}'")
        if e.get("secret") and e.get("kind") != "owner-only": bad.append(f"{i}: a secret script is owner-only (reason secret)")
        if e.get("status") == "pending" and not e.get("added"): bad.append(f"{i}: pending needs 'added' (the 2 h alarm clock)")
    ids = {e.get("id") for e in reg}; need = {e.get("id"): e["needs"] for e in reg if e.get("needs")}
    for i, n in need.items():     # #3021: "needs" names another registered script that must be applied first
        if n == i or n not in ids: bad.append(f"{i}: needs {n} must be another script id of the registry")
    for i in need:     # a chain that comes back to its start is a cycle (a self-need is reported above)
        n, hops = need[i], 0
        while n in need and n != i and hops <= len(need): n, hops = need[n], hops + 1
        if n == i and need[i] != i: bad.append(f"{i}: needs chain is a cycle")
    for p in sorted(sd.glob("*.py")):
        if p.name.startswith("_") or p.name in SKIP_FILES: continue
        if p.name not in files: bad.append(f"{p.name}: not in the registry (add one entry to registry.json)")
    return bad

def home_dir(home=None, backup_root=None):
    return Path(backup_root or os.environ.get("OREN_HOME") or Path(home or Path.home()) / "factory_backups")

def read_state(folder):
    try: return json.loads((Path(folder) / "owner_run_state.json").read_text(encoding="utf-8")).get("done", {})
    except (OSError, ValueError): return {}

def mark_done(folder, sid):
    Path(folder).mkdir(parents=True, exist_ok=True); d = read_state(folder); d[sid] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (Path(folder) / "owner_run_state.json").write_text(json.dumps({"done": d}, indent=1), encoding="utf-8")

def read_refused(folder):
    """#2648: scripts the gate refused at run time: {file: reason}. Kept in the private home next to 'done', never in the tracked registry (a tracked write stops main sync)."""
    try: return json.loads((Path(folder) / "gate_refused.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def mark_gate_refused(file, why, folder=None):
    """The gate refused this script: record it (file name -> reason) in the home folder. -> True when newly recorded, False when it was already."""
    folder = Path(folder or home_dir()); d = read_refused(folder); n = Path(file).name
    if n in d: return False
    folder.mkdir(parents=True, exist_ok=True); d[n] = " ".join(str(why).split())[:200]
    (folder / "gate_refused.json").write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8"); return True

def effective(reg, done, refused=None):
    refused = refused or {}
    return [dict(e, status="done") if e["id"] in done else
            dict(e, kind="owner-only", reason=GATE, gate_reason=refused[e["file"]]) if e.get("file") in refused and e.get("kind", "agent") == "agent" else e for e in reg]

def files_to_save(root, home):
    """Every file the scripts can change (repo files and the owner's user files)."""
    root, home = Path(root), Path(home)
    cfg = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    return [root / "CLAUDE.md", root / ".claude/settings.local.json", root / "tools/runner/config.toml", root / "tools/runner/config.local.toml",
            cfg / "settings.json", cfg / "CLAUDE.md"]

def run_script(path, flags, cwd, env=None, interactive=False):
    if interactive:     # a secret script asks its own questions: the owner types in this window
        return subprocess.run([sys.executable, "-B", str(path), *flags], cwd=cwd, env=env).returncode, ""
    p = subprocess.run([sys.executable, "-B", str(path), *flags], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=600)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def snapshot(folder, paths):
    (folder / "files").mkdir(parents=True, exist_ok=True)
    items = []
    for i, p in enumerate(paths):
        ex = p.is_file()
        if ex: shutil.copy2(p, folder / "files" / str(i))
        items.append({"path": str(p), "existed": ex, "copy": str(i)})
    return items

def undo_lines(out):
    return [l.strip() for l in out.splitlines() if "undo" in l.lower()]

def own_step(e):
    """#2996: True for a script that must never ride on the batch yes: reason delete / privacy / gate (the gate refused it), or one that says it waits for a precondition ('waits')."""
    return e.get("reason") in ("delete", "privacy", GATE) or bool(e.get("waits"))

def own_why(e):
    w = e.get("waits"); why = e.get("gate_reason") or e.get("note") or {"delete": "it deletes something that cannot be undone.", "privacy": "it changes a privacy setting."}.get(e.get("reason"), "it needs your own decision.")
    return (f"it waits for: {w}. " if w else "") + f"Why it is separate: {why}"

def order_after_needs(items):
    """#3021: keep the order, but a script comes after the script it 'needs' (when that one is in the list too). Cycles are refused by problems()."""
    by = {e["id"]: e for e in items}; out, seen = [], set()
    def add(e):
        if e["id"] in seen: return
        seen.add(e["id"])
        if e.get("needs") in by: add(by[e["needs"]])
        out.append(e)
    for e in items: add(e)
    return out

def main(check=False, root=None, scripts_dir=None, registry=None, home=None, backup_root=None, ask=input, run=run_script):
    """-> 0 done / nothing pending / checks ok (dry run), 1 nothing changed (a reason is printed), 2 stopped half-way (what was applied + the undo are printed)."""
    root = Path(root or Path.cwd()); sd = Path(scripts_dir or SCRIPTS); home = Path(home or Path.home()); bak = home_dir(home, backup_root)
    reg = load_registry(registry or (sd / "registry.json"))
    bad = problems(reg, sd)
    if bad: print("The registry is wrong. Nothing changed."); [print("  " + b) for b in bad]; return 1
    reg = effective(reg, read_state(bak), read_refused(bak))
    pend = [e for e in reg if e["status"] == "pending"]; blocked = [e for e in reg if e["status"] == "blocked"]
    if blocked: print("Blocked (skipped): " + ", ".join(f"{e['id']} ({e.get('note') or 'no note'})" for e in blocked))
    if not pend: print("Nothing pending. Nothing to run."); return 0
    rows, failed = [], False
    for e in pend:
        rc, out = run(sd / e["file"], ["--check"], root)
        ok = rc == 0; failed |= not ok
        last = (out.strip().splitlines() or [""])[-1][:80]
        rows.append((e["id"], e.get("kind", "agent") + (" secret" if e.get("secret") else ""), ("ok  " if ok else f"FAIL (exit {rc}) ") + last))
    print("Step 1: checks (nothing is changed)")
    for i, k, r in rows: print(f"  {i.ljust(6)} {k.ljust(18)} {r}")
    if failed: print("A check failed. Nothing changed."); return 1
    if check: print("All checks ok. Nothing changed."); return 0
    pend_ids = {e["id"] for e in pend}
    dep = lambda e: e.get("needs") in pend_ids                                          # #3021: its need is still pending, so it cannot ride on the batch yes
    secret = [e for e in pend if e.get("secret")]
    own = [e for e in pend if not e.get("secret") and (own_step(e) or dep(e))]          # #2996: delete, privacy, gate-refused, waits-for-something: never in the batch yes
    batch = [e for e in pend if not e.get("secret") and not own_step(e) and not dep(e)]
    rest = order_after_needs(own + secret)                                              # #3021: own steps, then secret ones, but a script always after the one it needs
    if batch and ask("Step 2: apply " + ", ".join(e["id"] for e in batch) + " in this order. Apply? [y/N] ").strip().lower() != "y": print("Not applied. Nothing changed."); return 1
    folder = bak / f"owner-run-{time.strftime('%Y%m%d-%H%M%S')}"
    items = snapshot(folder, files_to_save(root, home)); (folder / "scripts").mkdir(parents=True, exist_ok=True)
    manifest = {"files": items, "applied": []}; manifest_ids = set(); done_before = {e["id"] for e in reg if e["status"] == "done"}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"Backup folder (all backups are in it): {folder}")
    undo = _py.cmd(f"tools/owner_run.py --undo {folder}")
    env = dict(os.environ, OREN_HOME=str(folder / "scripts"))
    def apply(e, interactive):
        rc, out = run(sd / e["file"], [], root, env, interactive) if interactive else run(sd / e["file"], [], root, env)
        print(f"--- {e['file']} (exit {rc})" + (f"\n{out.rstrip()}" if out else ""))
        if rc != 0:
            print(f"STOPPED at {e['file']}. Applied before it: {', '.join(manifest['applied']) or 'nothing'}. Undo all: {undo}"); return False
        manifest["applied"].append(e["file"]); manifest_ids.add(e["id"]); manifest.setdefault("undo", {})[e["file"]] = undo_lines(out)
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8"); mark_done(bak, e["id"]); return True
    for e in batch:
        if not apply(e, False): return 2
    for e in rest:
        n = e.get("needs")
        if n and n not in manifest_ids and n not in done_before:    # #3021: the script it needs was not applied: do not even ask, say why
            print(f"Skipped {e['id']} (still pending): it needs {n} first, and {n} was not applied in this run."); continue
        if e.get("secret"):     # each secret script is its own step: its own question, you type the secret into it, it is never in the batch
            q = f"Secret step {e['id']} ({e['file']}): it asks you for a secret. Run it now? [y/N] "
        else:                   # #2996: each one its own y/N that says in plain words what it does
            q = f"Own step {e['id']} ({e['file']}): " + (f"it needs {n} first (done). " if n else "") + f"{own_why(e)} Run it now? [y/N] "
        if ask(q).strip().lower() != "y": print(f"Skipped {e['id']} (still pending)."); continue
        if not apply(e, bool(e.get("secret"))): return 2
    print(f"Done: {len(manifest['applied'])} scripts applied. Undo all: {undo}"); return 0

def undo(folder):
    """-> 0 restored, 1 nothing changed (no manifest)."""
    folder = Path(folder); mf = folder / "manifest.json"
    if not mf.is_file(): print(f"No manifest.json in {folder}. Nothing changed."); return 1
    m = json.loads(mf.read_text(encoding="utf-8"))
    for it in m["files"]:
        p = Path(it["path"])
        if it["existed"]: p.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(folder / "files" / it["copy"], p); print(f"restored {p}")
        elif p.exists(): p.unlink(); print(f"deleted {p} (did not exist before)")
    manual = [(n, l) for n, ls in m.get("undo", {}).items() for l in ls if "restore" not in l.lower() and "copy" not in l.lower()]
    if manual:
        print("Not a file, undo by hand:"); [print(f"  {n}: {l}") for n, l in manual]
    print("Files restored. (Their done marks stay: delete owner_run_state.json entries to run them again.)"); return 0

# ---------- the 2 h alarm (pure + one tick) ----------
def epoch(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def stale_pending(reg, done, now, hours=ALARM_H, refused=None):
    """Entries pending (not done, not blocked) for more than `hours` since 'added'."""
    return [e for e in effective(reg, done, refused) if e["status"] == "pending" and epoch(e.get("added")) and now - epoch(e["added"]) > hours * 3600]

def alarm_text(stale):
    who = lambda e: f"{e['id']} ({'owner-only: ' + e.get('reason', '') + (' - ' + e['gate_reason'] if e.get('gate_reason') else '') if e.get('kind') == 'owner-only' else 'agent-run'})"
    ag = [e for e in stale if e.get("kind", "agent") == "agent"]
    t = f"{len(stale)} owner script(s) pending for over {ALARM_H} h and not run: " + ", ".join(who(e) for e in stale) + "."
    if ag: t += " Orchestrator: run the agent-kind ones through tools/runner/script_gate.py (Opus approver first)."
    if len(ag) < len(stale): t += " The owner-only ones wait on his to-do list: " + _py.cmd("tools/owner_run.py")
    return t

def alarm_tick(alarm, now=None, registry=None, backup_root=None):
    """Watchdog hook: ONE alarm per change of state (#3374): told when the set of scripts pending over 2 h changes (and the first time), never repeated while it stays
    the same; an empty set re-arms it. The told set is kept in owner_run_alarm.json next to the backups. -> the text when told, else ''."""
    try: reg = load_registry(registry); hd = home_dir(backup_root=backup_root); done = read_state(hd); refused = read_refused(hd)
    except (OSError, ValueError, KeyError): return ""
    st = stale_pending(reg, done, now or time.time(), refused=refused)
    key = ",".join(sorted(str(e["id"]) for e in st))
    sp = Path(hd) / "owner_run_alarm.json"
    try: told = json.loads(sp.read_text(encoding="utf-8")).get("told", "")
    except (OSError, ValueError, AttributeError): told = ""
    if key == told: return ""
    try: Path(hd).mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps({"told": key}), encoding="utf-8")
    except OSError: pass
    if not st: return ""
    text = alarm_text(st); alarm("OWNER-RUN-PENDING", "owner_run", text); return text

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: only the checks, change nothing")
    ap.add_argument("--undo", metavar="FOLDER", help="put back every file saved in that backup folder")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(undo(a.undo) if a.undo else main(check=a.check))
