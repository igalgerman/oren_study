#!/usr/bin/env python3
"""Owner runner (#2547, #1486, #1673): the PERMANENT way the owner applies owner scripts. Agents never apply anything with THIS file (an agent runs an
agent-kind script through tools/runner/script_gate.py after the Opus approver, #2422); they use only --cmd (#3972), which runs no script.
The list is tools/owner_scripts/registry/<id>.json, one file per script (#5281): id, file, status (pending / done / blocked / retired: not needed any more / standing: on-demand tool, never part of a run), kind ('agent' by default; 'owner-only' needs a
named KEEP reason or reason 'gate' (the gate refused it; run-time refusals live in gate_refused.json in the private home, #2648): money, secret, privacy, delete, force-push, or settings = edits CLAUDE.md or settings), secret (own prompted step), needs (id of a script that must be applied first, #3021: it runs after that one as its own step, or stays pending with the reason printed), added (UTC).
Every script in tools/owner_scripts/ must be in the registry (CI: tools/test_owner_run.py). A new script = one registry entry.
Run: step 1 runs --check of every pending script and prints a table; a failed check stops it (nothing changed). Step 2: ONE y/n for the routine pending
scripts (no secret; money / force-push / delete / privacy / gate-refused / 'waits' scripts are each their own y/N step, #2996, #6055), in registry order, stop at the first failure. Step 3: each secret script is its own prompted step (y/N, you type the secret).
One backup folder (outside the repo, path printed): a copy of every file the scripts can touch; each script prints the path of its own backup.
One undo: `--undo <folder>`. Done scripts are marked done (owner_run_state.json next to the backups). Nothing pending = it says so and prints nothing to run.
Alarm: a script pending for more than 2 h raises ONE alarm (watchdog -> Slack/Dot + orchestrator), see alarm_tick().
  --check  = dry run: only step 1 (the checks), changes NOTHING (no file, no backup, no question).
  --only ID = the same run for ONE script (and the pending scripts it needs): the owner's one command (#3972).
  --ready   = (#4113) the owner's "check all, run the ready ones one by one": step 1 checks EVERY pending script; held (registry status blocked), already-done and failed-check ones are skipped, each with its plain
              reason (a failed check never stops the run); each ready one runs after its own y/N that says what it changes; a failed apply stops the run; at the end ONE table (script, result, what you still
              copy or do, undo), also saved outside the repo (path printed). A secret value is shown on screen only: the saved table never holds it. With --check it only prints the checks. Owner only: it refuses
              to run without a terminal (an agent has none).
  HELD scripts (status blocked, the note says what holds them) are refused in every mode (plain, --only, --ready, --cmd) and by the script itself when run directly (tools/owner_scripts/_start.py).
  --cmd ID  = for agents (#3972): print that one command and copy it to the clipboard. Refused for a script the agents run themselves.
  --card F  = with --cmd, inspector only (#6506): offer a one-tap card instead of the command; any refusal of the service gives the command.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
No keyboard input (pasted in the chat): nothing changes and it says how to confirm; the ready command adds --yes (#5296), but not for a secret, money, force-push, privacy, delete, gate-refused or waiting script (#5968, #6055).
Run: python3 tools/owner_run.py [--check] [--only ID [--yes] | --ready]   (works from any folder: the repo root comes from this file, #4100)"""
import argparse, calendar, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "owner_scripts"
REGISTRY = SCRIPTS / "registry"      # #5281: one file per script, read by owner_scripts/_registry.py
sys.path.insert(0, str(SCRIPTS)); import _py, _registry   # #5281 / #2431: the python path to print
KEEP = ("money", "secret", "privacy", "delete", "force-push", "settings")   # the only reasons for kind owner-only (CLAUDE.md "Owner load")
GATE = "gate"     # #2648: reason of a script the script gate refused (the text is in gate_reason)
STATUS = ("pending", "done", "blocked", "standing", "retired")   # retired (#875) = not needed any more: registered (its file stays), never listed, checked, run or alarmed; `optional`: true (#5668) = nothing waits for it, so it never gets an owner card; standing (#2799) = a use-only-when-you-want tool: registered, never listed, checked, run or alarmed as a pending task
AGENT_KINDS = ("agent", "pc-setting")     # #4119: agents run both through script_gate.py; pc-setting is the one class that may change a local PC setting (pc_setting.py)
ALARM_H = 2
SKIP_FILES = ("TEMPLATE.py",)

_KEYISH = re.compile(r"[A-Za-z0-9_\-]{24,}|\b(?:sk|ghp|gho|ghs|github_pat|xox[abpr]|cfut|AKIA)[-_A-Za-z0-9]{8,}")
_AKIA = re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{12,}(?![A-Za-z0-9])")                      # AKIA ids without - or _
_LOWER_KEY = re.compile(r"(?<![\w/.\\-])[a-z0-9]{32,}(?![\w/.\\-])")                          # lower-case 32+ keys (letters + digits)
_B64 = re.compile(r"(?<![\w/.+\\-])(?:[A-Za-z0-9+/]{32,}|[A-Za-z0-9+/]*<hidden>[A-Za-z0-9+/]*)={0,2}(?![\w.\\-])")
def _b64_hide(m):
    w = m.group(0)
    if "<hidden>" in w: return "<hidden>" if re.search(r"[+/]", w.replace("<hidden>", "")) else w   # old rule hid a middle piece of a +// key: hide the whole word
    return "<hidden>" if "+" in w or (len(w) >= 40 and re.search(r"[a-z]", w) and re.search(r"[A-Z]", w) and re.search(r"\d", w)) else w
def redact(text):
    """#4113: a secret value never goes to the saved table, the manifest or any log. A long random-looking word (24+ letters/digits with upper and lower case and a digit, or 32+ hex
    digits) or a known key prefix is replaced by <hidden>; file names and paths (lower case) stay readable. Second line of defence: secret scripts' output is never written at all."""
    def hide(m):
        w = m.group(0)
        if re.match(r"(sk|ghp|gho|ghs|github_pat|xox[abpr]|cfut|AKIA)[-_]", w) or re.fullmatch(r"[0-9a-fA-F]{32,}", w): return "<hidden>"
        return "<hidden>" if re.search(r"[a-z]", w) and re.search(r"[A-Z]", w) and re.search(r"\d", w) else w
    out = _KEYISH.sub(hide, text or "")
    # #4767: rules ADDED after the old ones (never replacing them): an old-hidden text stays hidden, these only hide more.
    out = _AKIA.sub("<hidden>", out)
    out = _LOWER_KEY.sub(lambda m: "<hidden>" if re.search(r"[a-z]", m.group(0)) and re.search(r"\d", m.group(0)) else m.group(0), out)
    return _B64.sub(_b64_hide, out)

def is_done_output(out):
    """The done check of a script is its own --check: a line starting 'Already done' (exit 0) means there is nothing left to apply."""
    return any(l.strip().lower().startswith("already done") for l in (out or "").splitlines())

def held(e):
    """#4113: a HELD script is registry status 'blocked'; its note says what holds it."""
    return e.get("status") == "blocked"

def held_text(e):
    return f"{e['id']} is held: {e.get('note') or 'no reason written'}"

def load_registry(path=None):
    return _registry.load(path or REGISTRY)

def pc_problems(e):
    """#4119: what a kind pc-setting entry must say: its scope, why an agent may run it, the ONE config key or task; never a secret."""
    sys.path.insert(0, str(HERE / "runner")); import pc_setting as PC
    bad = []
    if e.get("scope") not in PC.SCOPES: bad.append(f"pc-setting needs scope {PC.SCOPES}")
    if not str(e.get("reason") or "").strip(): bad.append("pc-setting needs a reason (why an agent may run it)")
    if e.get("secret"): bad.append("a secret script is owner-only (reason secret), not pc-setting")
    if e.get("scope") == "runner-config" and not (isinstance(e.get("config_key"), str) and PC.KEY_OK.match(e["config_key"]) and not PC.KEY_REFUSED.search(e["config_key"])): bad.append("pc-setting runner-config needs a plain config_key that is no money, key, permission or plan name")
    if e.get("scope") == "own-task" and not PC.OWN_TASKS.get(e.get("task")): bad.append(f"pc-setting own-task needs task, one of our own: {tuple(PC.OWN_TASKS)}")
    return bad

def problems(reg, scripts_dir=None):
    """The registry rules, [] when ok: unique ids, real files, valid status, owner-only has a KEEP reason, secret scripts are owner-only,
    and every script file of the folder is registered (an unregistered script is an error)."""
    sd = Path(scripts_dir or SCRIPTS); bad = []; seen = set(); files = set()
    for e in reg:
        i, f = e.get("id"), e.get("file")
        if i in seen: bad.append(f"duplicate id {i}")
        seen.add(i); files.add(f)
        gone = e.get("status") in ("done", "retired") and re.fullmatch(r"[0-9a-f]{7,40}", str(e.get("sha") or ""))     # #3378: a finished script may have left the tree: the entry keeps id, file name, status and its last commit sha
        if not gone and not (sd / str(f)).is_file(): bad.append(f"{i}: file {f} does not exist")
        if e.get("status") not in STATUS: bad.append(f"{i}: status must be one of {STATUS}")
        if e.get("kind", "agent") not in AGENT_KINDS + ("owner-only",): bad.append(f"{i}: kind must be agent, pc-setting or owner-only")
        if e.get("kind") == "pc-setting": bad += [f"{i}: {w}" for w in pc_problems(e)]
        if e.get("kind", "agent") == "owner-only" and e.get("reason") not in KEEP + (GATE,): bad.append(f"{i}: owner-only needs a KEEP reason {KEEP} or '{GATE}'")
        if e.get("secret") and e.get("kind") != "owner-only" and e.get("kind") != "pc-setting": bad.append(f"{i}: a secret script is owner-only (reason secret)")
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
        if p.name not in files: bad.append(f"{p.name}: not in the registry (the script has its entry in tools/owner_scripts/registry/<id>.json: add one file)")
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
    """#2648: scripts the gate refused at run time: {file: reason}. Kept in the private home next to 'done', never in the tracked registry (a tracked write stops main sync).
    #4119: a mark is bound to the file hash it was made for: it stays until the script content changes; an approval or a retry never clears it.
    This holds for every gate-refused script, not only kind pc-setting (#4196): a changed script is a new script and gets a fresh approver review.
    #4196: an old mark with no hash entry (made before #4119) on one of the pinned pc-setting scripts is dropped: that content was re-reviewed and re-marked
    under #4119; a new refusal records it again with its hash. Any other old hashless mark stays (fail-safe)."""
    try: d = json.loads((Path(folder) / "gate_refused.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    legacy = True                                   # a bad (unreadable) hash file keeps every mark (fail-safe); a missing one is the pre-#4119 home
    try: hs = json.loads((Path(folder) / "gate_refused_hash.json").read_text(encoding="utf-8"))
    except OSError: hs = {}
    except ValueError: hs, legacy = {}, False
    if not isinstance(hs, dict): hs, legacy = {}, False
    for n, h in hs.items():
        f = HERE / "owner_scripts" / n
        if n in d and f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() != h: d.pop(n)      # the content changed: a new script, a new review
    if legacy and any(n not in hs for n in d):
        sys.path.insert(0, str(HERE / "runner")); import pc_setting as PC
        for n in [n for n in d if n not in hs and n in PC.PINNED]: d.pop(n)
    return d

def mark_gate_refused(file, why, folder=None, head=None):
    """The gate refused this script: record it (file name -> reason, and the file hash) in the home folder. -> True when newly recorded, False when it was already."""
    folder = Path(folder or home_dir()); d = read_refused(folder); n = Path(file).name
    if n in d: return False
    folder.mkdir(parents=True, exist_ok=True); d[n] = " ".join(str(why).split())[:200]
    (folder / "gate_refused.json").write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    if head:
        try: hs = json.loads((folder / "gate_refused_hash.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): hs = {}
        hs[n] = head; (folder / "gate_refused_hash.json").write_text(json.dumps(hs, indent=1), encoding="utf-8")
    return True

def find_entry(script, registry=None, backup_root=None):
    """-> (registry, the entry of this script or None) for a registry id or file name, with the recorded gate refusals applied (#6055): a refused script is the owner's own here too.
    The done marks are left out on purpose: an old one never stops --only (#5060)."""
    key = Path(str(script)).name
    try: reg = effective(load_registry(registry), {}, read_refused(home_dir(backup_root=backup_root)))
    except (OSError, ValueError, KeyError): reg = []
    return reg, next((x for x in reg if key in (x.get("id"), x.get("file"))), None)

def one_command(script, registry=None, cfg=None, backup_root=None):
    """#3972: the ONE line the owner pastes for a script (registry id or file name). Pending in the registry: through this runner
    (check first, backup, undo, done mark). Else the script itself."""
    key = Path(str(script)).name
    reg, e = find_entry(script, registry, backup_root)
    rest = f"tools/owner_run.py --only {e['id']}" + yes_flag(chain(reg, e)) if e and e.get("status") == "pending" else f"tools/owner_scripts/{key}"
    return _py.cmd(f"{_py.main_checkout(cfg)}/{rest}", python=_py.python(cfg))

def chain(reg, e):
    """The entry `e` and the still pending scripts it needs (--only runs them all)."""
    by = {x["id"]: x for x in reg if x.get("status") == "pending"}; out = [e]; seen = {e["id"]}
    while out[-1].get("needs") in by and out[-1]["needs"] not in seen: out.append(by[out[-1]["needs"]]); seen.add(out[-1]["id"])
    return out

def terminal_only(entries):
    """#5296, #5968: True when --yes may not answer for these: a secret is typed by hand; every own step (money, force-push, delete, privacy, gate-refused, waits) keeps its own y/N."""
    return any(e.get("secret") or own_step(e) for e in entries)

def yes_flag(entries):
    """The end of the ready command: " --yes", or nothing when the owner must answer in a terminal. An agent-kind script gets nothing too (#5968): it is the owner's
    only when the gate refused it, and its card is written before that refusal is recorded (script_gate.py), so at that moment the entry still says agent."""
    return "" if terminal_only(entries) or any(e.get("kind", "agent") in AGENT_KINDS for e in entries) else " --yes"

def to_clipboard(text):
    """-> True when `text` is now on the clipboard of this PC. Never raises."""
    for tool in (["clip"], ["pbcopy"], ["xclip", "-selection", "clipboard"]):
        exe = shutil.which(tool[0])
        if not exe: continue
        try: return subprocess.run([exe, *tool[1:]], input=text, text=True, encoding="utf-8", timeout=10,
                                   creationflags=0x08000000 if os.name == "nt" else 0).returncode == 0
        except (OSError, subprocess.SubprocessError): return False
    return False

def private_jobs():
    sys.path.insert(0, str(HERE / "runner")); import private_jobs as PJ
    return PJ

def pc_only(e):
    """#5516: this script changes the PC itself (Windows: a task, the registry, a Windows user): it cannot run on a server."""
    return bool(e.get("pc_only")) or e.get("scope") == "own-task"      # not the kind: a refused pc-setting script is owner-only and still changes the PC (#6055)

def on_the_pc(e):
    """The plain words for a PC-only script asked for on a server."""
    return f"{e['id']} changes the PC (Windows), so it runs on the PC, not here. On the PC, in PowerShell, from the repo folder: python tools/owner_run.py --only {e['id']}"

PC_PASTE = "להדביק ב-PowerShell וללחוץ Enter: "

def paste_step(script, registry=None, cfg=None, admin=False):
    """#5516: the card step for an owner script (registry id or file name): where to paste, in Hebrew, then the one command for that place. Every card uses it.
    The PC: PowerShell. A server: a terminal on the server; a PC-only script: PowerShell on the PC, with the PC's command (run from the repo folder there)."""
    ps = "לפתוח PowerShell כמנהל, להדביק וללחוץ Enter: " if admin else PC_PASTE
    if private_jobs().on_pc(cfg): return ps + one_command(script, registry, cfg)
    reg, e = find_entry(script, registry)
    if not (e and pc_only(e)): return "להדביק בטרמינל בשרת (לא במחשב) וללחוץ Enter: " + one_command(script, registry, cfg)
    rest = f"tools/owner_run.py --only {e['id']}" + yes_flag(chain(reg, e)) if e.get("status") == "pending" else f"tools/owner_scripts/{e['file']}"
    return f"במחשב (לא בשרת), מתיקיית הריפו: {ps}python {rest}"

def written_step(step, cfg=None):
    """#5516: a card step written by hand in the seed file ("paste in PowerShell: ... --only <id> ..."): on the PC as written, elsewhere it names the right place."""
    if not step.startswith(PC_PASTE) or private_jobs().on_pc(cfg): return step
    m = re.search(r"owner_run\.py --only (\d+)", step)
    if not m: return step
    try: e = next((x for x in load_registry() if x.get("id") == m[1]), None)
    except (OSError, ValueError, KeyError): e = None
    if e and pc_only(e): return paste_step(m[1], cfg=cfg)
    return "להדביק בטרמינל בשרת (לא במחשב) וללחוץ Enter: " + step[len(PC_PASTE):]

def _count_ask(*a, **k):
    """#5723: the command handed to him is one owner ask (tools/runner/owner_count.py; counting only)."""
    sys.path.insert(0, str(HERE / "runner")); import owner_count; owner_count.note(*a, **k)

def give(key, registry=None, backup_root=None, cfg=None, clip=to_clipboard, count=None, card=None, inspector=None, tapctl=None):
    """#3972 --cmd: print the owner's one command for this script and copy it. -> 0 printed, 1 not his to run (a reason is printed).
    #6506: with a card file, and only for the inspector (#5286), a one-tap card on his phone replaces the command when the service takes the script (tools/runner/tap_card.py)."""
    hd = home_dir(backup_root=backup_root)
    reg = effective(load_registry(registry), read_state(hd), read_refused(hd))
    e = next((x for x in reg if key in (x["id"], x["file"])), None)
    if not e: print(f"No owner script '{key}' in the registry. Nothing copied."); return 1
    if held(e): print(f"{held_text(e)}. Refused. Nothing copied."); return 1
    if e["status"] != "pending": print(f"{e['id']} is {e['status']}: nothing for the owner to run. Nothing copied."); return 1
    if e.get("kind", "agent") in AGENT_KINDS:
        print(f"{e['id']} is not the owner's: agents run it. "
              + _py.cmd(f"tools/runner/script_gate.py run tools/owner_scripts/{e['file']} <your role>") + ". Nothing copied."); return 1
    sys.path.insert(0, str(HERE / "runner")); import tap_card
    if line := tap_card.unclosed(hd, e["id"]): print(line + " Nothing copied."); return 0      # #6506: whatever the flags, no command next to a card that may be live
    if count is None and registry is None and backup_root is None: count = _count_ask      # a test (its own registry) counts nothing real
    if count:
        sys.path.insert(0, str(HERE / "runner")); import owner_count
        count("script", f"script:{e['file']}", keep=owner_count.of_script(e), issue=int(e["id"]) if str(e["id"]).isdigit() else None)      # a script's id is its issue
    on_pc = private_jobs().on_pc(cfg)
    if not on_pc and pc_only(e): print(on_the_pc(e) + " (Nothing was copied: this machine cannot reach the PC's clipboard.)"); return 0
    if card and not pc_only(e):
        if (inspector or tap_card.inspector_now)():
            rc, handled, said = tap_card.offer(e["id"], card, hd, tapctl=tapctl)
            print(said)
            if handled: return rc
        else: print("Only the inspector offers a one-tap card (#5286): the one command.")
    line = one_command(e["id"], registry=registry, cfg=cfg, backup_root=hd)
    print(line)
    if not on_pc:
        print(f"Paste it in a terminal on the server (this machine, {private_jobs().machine(cfg)}), not on your PC, and press Enter."); return 0
    print("Copied to the clipboard: paste it in PowerShell and press Enter." if clip(line) else "Not copied to the clipboard: give the owner the line above.")
    return 0

def effective(reg, done, refused=None):
    refused = refused or {}
    return [dict(e, status="done") if e["id"] in done else
            dict(e, kind="owner-only", reason=GATE, gate_reason=refused[e["file"]]) if e.get("file") in refused and e.get("kind", "agent") in AGENT_KINDS else e for e in reg]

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
    return [redact(l.strip()) for l in out.splitlines() if "undo" in l.lower()]

def own_step(e):
    """#2996: True for a script that must never ride on the batch yes or on --yes: reason money / force-push (#6055) / delete / privacy / gate (the gate refused it), or one that says it waits for a precondition ('waits')."""
    return e.get("reason") in ("money", "force-push", "delete", "privacy", GATE) or bool(e.get("waits"))

def own_why(e):
    w = e.get("waits"); why = e.get("gate_reason") or e.get("note") or {"delete": "it deletes something that cannot be undone.", "privacy": "it changes a privacy setting.",
                                                                               "money": "it changes money or a paid limit.", "force-push": "it does a force push (it rewrites history on GitHub)."}.get(e.get("reason"), "it needs your own decision.")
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

def verdict_block(passed, failed, notrun, colour=False, stopped=True):
    """#4140: the verdict block every run ends with. passed = [id]; failed = [(id, reason, next command)]; notrun = [(id, why)] (held, skipped, not reached). Words always, colour only if asked."""
    g, r, y, z = ("\033[32m", "\033[31m", "\033[33m", "\033[0m") if colour else ("", "", "", "")
    if failed:
        k = len(failed); ap = [f for f in failed if not f[1].startswith("check failed")]      # #4145: "stopped at" names a failed APPLY, never a failed check
        n = sum(1 for _, why in notrun if why == "not reached" or why.startswith("not asked: the run stopped"))      # #4145: only scripts never got to
        head = f"{r}FAILED - stopped at {ap[0][0]}, {n} script{'' if n == 1 else 's'} not reached{z}" if stopped and ap else f"{r}FAILED - {k} script{'' if k == 1 else 's'} failed{z}"
    elif passed: head = f"{g}ALL PASSED{z}"
    else: head = f"{y}NOTHING RAN{z}"
    ids = lambda xs: ", ".join(xs) or "none"
    out = [head, f"  {g}PASSED ({len(passed)}): {ids(passed)}{z}", f"  {r}FAILED ({len(failed)}): {ids([f[0] for f in failed])}{z}", f"  {y}NOT RUN ({len(notrun)}): {ids([n[0] for n in notrun])}{z}"]
    for sid, why, cmd in failed: out += [f"  {r}{sid}: {why}{z}", f"      next: {cmd}"]
    return "\n".join(out)

def close_todos(passed, reg, conf=None, owner_todo=None):
    """#5060: after ALL PASSED, the open to-do whose check names a passed script (`script-done:<file or id>` / `script:<file>`) is closed here, at once, with the evidence in the log: the board
    does not wait for the watchdog's next tick. The console cannot be read (no config, no network) = nothing closed, the tick still does it. -> the keys closed."""
    try:
        sys.path.insert(0, str(HERE / "runner")); OT = owner_todo or __import__("owner_todo")
        c = OT.CM.conf() if conf is None else conf
        items = OT.fetch(c, "open") if c else None
        names = {n for e in reg if e["id"] in passed for n in (e["id"], e.get("file"))}
        out = []
        import owner_todo as H      # pure helpers
        named = lambda it: OT.script_of(it.get("check")) in names or (H.no_check(it.get("check")) and any(g in names for m in H.SCRIPT_REF.finditer(" ".join(it.get("steps_he") or [])) for g in m.groups() if g))   # #6733: a card with no check that names the script
        for it in items or []:
            if named(it) and OT.close(c, it, "agent", "done"):
                OT.log(f"closed {it['key']} as done by owner_run: its script reported ALL PASSED"); OT.drop_open(it["key"]); out.append(it["key"])
        return out
    except Exception: return []

def use_colour(): return sys.stdout.isatty() and not os.environ.get("NO_COLOR")

def main(check=False, root=None, scripts_dir=None, registry=None, home=None, backup_root=None, ask=input, run=run_script, only=None, close=None, yes=False, cfg=None):
    """#5296: yes = the --yes of the ready command (only with `only`): it answers that run's y/N, never for a script that is terminal_only().
    #4140: _main plus the verdict block as the LAST lines of the run (also on a refused or empty run). #5060: close(passed ids) = the to-dos of the scripts that passed (only the real run passes it)."""
    rep = {"passed": [], "failed": [], "notrun": []}
    rc = _main(check, root, scripts_dir, registry, home, backup_root, ask, run, only, rep, yes, cfg)
    print(verdict_block(rep["passed"], rep["failed"], rep["notrun"], use_colour()))
    if close and rep["passed"] and not rep["failed"] and not check:
        done = close(rep["passed"])
        if done: print("Board: closed " + ", ".join(done))
    return rc

def _main(check, root, scripts_dir, registry, home, backup_root, ask, run, only, rep, yes=False, cfg=None):
    """-> 0 done / nothing pending / checks ok (dry run), 1 nothing changed (a reason is printed), 2 stopped half-way (what was applied + the undo are printed)."""
    root = Path(root or HERE.parent); sd = Path(scripts_dir or SCRIPTS); home = Path(home or Path.home()); bak = home_dir(home, backup_root)
    reg = load_registry(registry or (sd / "registry.json"))
    bad = problems(reg, sd)
    if bad: print("The registry is wrong. Nothing changed."); [print("  " + b) for b in bad]; return 1
    done_marks = read_state(bak)
    if only:      # #5060: an old done mark never stops --only: when the script's own check says it is not done, it runs again
        e0 = next((x for x in reg if only in (x["id"], x["file"]) and x.get("status") == "pending" and x["id"] in done_marks), None)
        if e0:
            rc0, out0 = run(sd / e0["file"], ["--check"], root)
            if not (rc0 == 0 and is_done_output(out0)):
                print(f"{e0['id']}: an old done mark exists, but its own check says it is not done: running it again."); done_marks = {k: v for k, v in done_marks.items() if k != e0["id"]}
    reg = effective(reg, done_marks, read_refused(bak))
    pend = [e for e in reg if e["status"] == "pending"]; blocked = [e for e in reg if e["status"] == "blocked"]
    if only:      # #3972: one script, plus the still pending scripts it needs
        e = next((x for x in reg if only in (x["id"], x["file"])), None)
        if not e: print(f"No owner script '{only}' in the registry. Nothing changed."); return 1
        if held(e): print(f"{held_text(e)}. Refused. Nothing changed."); rep["notrun"].append((e["id"], "held")); return 1
        if e["status"] != "pending":
            print(f"{e['id']} is {e['status']}: nothing to run. Nothing changed."); rep["notrun"].append((e["id"], e["status"]))
            return 0 if e["status"] == "done" else 1
        if pc_only(e) and not private_jobs().on_pc(cfg): print(on_the_pc(e) + " Nothing changed."); rep["notrun"].append((e["id"], "runs on the PC")); return 1
        want = [x["id"] for x in chain(reg, e)]
        pend = [x for x in pend if x["id"] in want]; blocked = []
        if yes and terminal_only(pend):
            print(f"{e['id']} needs a terminal you type in (a secret, money, a force push, privacy, a delete, a script the gate refused, or one that waits for something): --yes does not answer it. Nothing was changed. Run it in a terminal: {one_command(e['id'], registry=registry or (sd / 'registry.json'), backup_root=bak)}")
            rep["notrun"] += [(x["id"], "needs a terminal") for x in pend]; return 1
        if yes: ask = lambda q: print(q + "y (--yes)") or "y"
    if not only and not private_jobs().on_pc(cfg):
        for e in [x for x in pend if pc_only(x)]: print(on_the_pc(e)); rep["notrun"].append((e["id"], "runs on the PC"))
        pend = [x for x in pend if not pc_only(x)]
    rep["notrun"] += [(e["id"], "held") for e in blocked]
    if blocked: print("Held, refused (never checked or run): " + ", ".join(f"{e['id']} ({e.get('note') or 'no reason written'})" for e in blocked))
    if not pend: print("Nothing pending. Nothing to run."); return 0
    rows, failed, finished = [], False, []
    cmd_for = lambda sid: one_command(sid, registry=registry or (sd / "registry.json"), backup_root=bak)
    for e in pend:
        rc, out = run(sd / e["file"], ["--check"], root)
        ok = rc == 0; failed |= not ok
        if not ok: rep["failed"].append((e["id"], f"check failed (exit {rc}): " + redact((out.strip().splitlines() or ["no output"])[-1])[:140], cmd_for(e["id"])))
        if ok and is_done_output(out): finished.append(e)       # #4108: its own done check passes: it leaves the pending list by itself
        last = (out.strip().splitlines() or [""])[-1][:80]
        rows.append((e["id"], e.get("kind", "agent") + (" secret" if e.get("secret") else ""), ("ok  " if ok else f"FAIL (exit {rc}) ") + last))
    print("Step 1: checks (nothing is changed)")
    for i, k, r in rows: print(f"  {i.ljust(6)} {k.ljust(18)} {r}")
    if failed:
        print("A check failed. Nothing changed."); rep["notrun"] += [(e["id"], "not run: a check failed") for e in pend if e["id"] not in {f[0] for f in rep["failed"]}]; return 1
    if check: print("All checks ok. Nothing changed."); rep["notrun"] += [(e["id"], "dry run") for e in pend]; return 0
    for e in finished: rep["passed"].append(e["id"]); mark_done(bak, e["id"]); print(f"{e['id']}: already done (its own check says so): marked done, not run.")
    pend = [e for e in pend if e not in finished]
    if not pend: print("Nothing left to run."); return 0
    pend_ids = {e["id"] for e in pend}
    dep = lambda e: e.get("needs") in pend_ids                                          # #3021: its need is still pending, so it cannot ride on the batch yes
    secret = [e for e in pend if e.get("secret")]
    own = [e for e in pend if not e.get("secret") and (own_step(e) or dep(e))]          # #2996, #6055: money, force-push, delete, privacy, gate-refused, waits-for-something: never in the batch yes
    batch = [e for e in pend if not e.get("secret") and not own_step(e) and not dep(e)]
    rest = order_after_needs(own + secret)                                              # #3021: own steps, then secret ones, but a script always after the one it needs
    def answer(q):      # #5296: no keyboard input (pasted in the chat) = None, never a traceback
        try: return ask(q).strip().lower()
        except (EOFError, RuntimeError): return None      # RuntimeError: input() with no stdin at all
    def no_input(changed):
        print("\nNo keyboard input here (a command pasted in the chat cannot answer y/N), so " + (f"nothing more was changed (applied before: {changed})." if changed else "nothing was changed."))
        for e in [x for x in pend if x["id"] not in rep["passed"]]:
            cmd = cmd_for(e["id"])
            print(f"To confirm {e['id']}, " + (f"paste this: {cmd}" if cmd.endswith(" --yes") else f"run this in a terminal you type in: {cmd}"))
            rep["notrun"].append((e["id"], "no keyboard input"))
    got = answer("Step 2: apply " + ", ".join(e["id"] for e in batch) + " in this order. Apply? [y/N] ") if batch else "y"
    if got is None: no_input(""); return 1
    if got != "y":
        print("Not applied. Nothing changed."); rep["notrun"] += [(e["id"], "you answered no") for e in pend]; return 1
    folder = bak / f"owner-run-{time.strftime('%Y%m%d-%H%M%S')}"
    items = snapshot(folder, files_to_save(root, home))
    manifest = {"files": items, "applied": []}; manifest_ids = set(); done_before = {e["id"] for e in reg if e["status"] == "done"}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"Backup folder: {folder}")
    undo = _py.cmd(f"tools/owner_run.py --undo {folder}")     # _py.cmd names the script by its full path (#4100)
    env = dict(os.environ)      # #3972: OREN_HOME is never redirected here: scripts find the owner's private folder through it
    def apply(e, interactive):
        rc, out = run(sd / e["file"], [], root, env, interactive) if interactive else run(sd / e["file"], [], root, env)
        print(f"--- {e['file']} (exit {rc})" + (f"\n{out.rstrip()}" if out else ""))
        if rc != 0:
            print(f"STOPPED at {e['file']}. Applied before it: {', '.join(manifest['applied']) or 'nothing'}. Undo all: {undo}")
            rep["failed"].append((e["id"], f"exit {rc}: " + (redact((out.strip().splitlines() or ["no output"])[-1])[:140] if not e.get("secret") else "see the screen above"), cmd_for(e["id"]))); return False
        rep["passed"].append(e["id"]); manifest["applied"].append(e["file"]); manifest_ids.add(e["id"]); manifest.setdefault("undo", {})[e["file"]] = undo_lines(out)
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8"); mark_done(bak, e["id"]); return True
    def unreached(): rep["notrun"] += [(e["id"], "not reached") for e in pend if e["id"] not in rep["passed"] and e["id"] not in {f[0] for f in rep["failed"]} and e["id"] not in {n[0] for n in rep["notrun"]}]
    for e in batch:
        if not apply(e, False): unreached(); return 2
    for e in rest:
        n = e.get("needs")
        if n and n not in manifest_ids and n not in done_before:    # #3021: the script it needs was not applied: do not even ask, say why
            print(f"Skipped {e['id']} (still pending): it needs {n} first, and {n} was not applied in this run."); rep["notrun"].append((e["id"], f"needs {n}")); continue
        if e.get("secret"):     # each secret script is its own step: its own question, you type the secret into it, it is never in the batch
            q = f"Secret step {e['id']} ({e['file']}): it asks you for a secret. Run it now? [y/N] "
        else:                   # #2996: each one its own y/N that says in plain words what it does
            q = f"Own step {e['id']} ({e['file']}): " + (f"it needs {n} first (done). " if n else "") + f"{own_why(e)} Run it now? [y/N] "
        got = answer(q)
        if got is None: no_input(", ".join(manifest["applied"])); return 2 if manifest["applied"] else 1
        if got != "y": print(f"Skipped {e['id']} (still pending)."); rep["notrun"].append((e["id"], "you answered no")); continue
        if not apply(e, bool(e.get("secret"))): unreached(); return 2
    print(f"Done: {len(manifest['applied'])} scripts applied. Undo all: {undo}"); return 0

def todo_lines(out):
    """What the owner still has to copy or do, from a script's own output: the lines that start like a next step. Redacted; never used for secret scripts."""
    return [redact(l.strip())[:300] for l in (out or "").splitlines() if re.match(r"\s*(next|now|then|still|left|run|copy|open|paste|restart|step\b|\d\.)", l, re.I) and "undo" not in l.lower()]

def what_it_changes(out):
    """The plain sentence of a script's --check: its 'CHECK:' line, else its last line."""
    lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
    pick = next((l for l in lines if l.upper().startswith("CHECK:") or l.upper().startswith("CHECK (")), lines[-1] if lines else "no description")
    return redact(pick)[:300]

def table(rows):
    """#4113: the one end table. rows = (script, result, what to do, undo). Plain text, one block per script (long commands stay whole and copyable)."""
    out = ["Summary table: script | result | what you still copy or do | undo"]
    for sid, res, todo, und in rows: out += ["", f"  {sid}: {res}", f"      what to do: {todo}", f"      undo: {und}"]
    return "\n".join(out)

def ready(check=False, root=None, scripts_dir=None, registry=None, home=None, backup_root=None, ask=input, run=run_script, cfg=None, close=None):
    """#4113 --ready: the owner's 'check all, run the ready ones one by one, print me one summary'. -> 0 finished (skips and 'n' answers are fine), 1 nothing changed (the registry is wrong),
    2 a failed apply stopped the run. Step 1 checks every pending script (a failed check only skips that one); held ones (status blocked) are refused and never run, not even checked."""
    root = Path(root or HERE.parent); sd = Path(scripts_dir or SCRIPTS); home = Path(home or Path.home()); bak = home_dir(home, backup_root)
    reg = load_registry(registry or (sd / "registry.json"))
    bad = problems(reg, sd)
    if bad: print("The registry is wrong. Nothing changed."); [print("  " + b) for b in bad]; print(verdict_block([], [], [], use_colour())); return 1
    reg = effective(reg, read_state(bak), read_refused(bak))
    cmd_for = lambda sid: one_command(sid, registry=registry or (sd / "registry.json"), cfg=cfg, backup_root=bak)
    result = {}      # id -> (word, why)   word: ran / skipped / failed / left
    for e in reg:
        if held(e): result[e["id"]] = ("skipped", f"held, {e.get('note') or 'no reason written'}")
    pend = [e for e in reg if e["status"] == "pending"]
    if not private_jobs().on_pc(cfg):
        for e in [x for x in pend if pc_only(x)]: print(on_the_pc(e))
        pend = [x for x in pend if not pc_only(x)]
    print("Step 1: checks of every pending script (nothing is changed)")
    for e in [x for x in reg if held(x)]: print(f"  {e['id'].ljust(6)} HELD     {held_text(e)} (refused: never checked or run)")
    outs, ready_list = {}, []
    for e in pend:
        rc, out = run(sd / e["file"], ["--check"], root)
        outs[e["id"]] = out
        if rc != 0: result[e["id"]] = ("skipped", "check failed: " + redact((out.strip().splitlines() or [f"exit {rc}"])[-1])[:140])
        elif is_done_output(out):
            result[e["id"]] = ("skipped", "already done (its own check says so)")
            if not check: mark_done(bak, e["id"])
        else: ready_list.append(e)
    ids_ready = {e["id"] for e in ready_list}
    for e in list(ready_list):     # #3021: a script whose need is neither done nor ready cannot run
        n = e.get("needs")
        if n and n not in ids_ready and not any(x["id"] == n and x["status"] == "done" for x in reg):
            result[e["id"]] = ("skipped", f"needs {n} first, and {n} is not ready"); ready_list.remove(e); ids_ready.discard(e["id"])
    for e in pend:
        w, why = result.get(e["id"], ("ready", "ok"))
        print(f"  {e['id'].ljust(6)} {w.upper().ljust(8)} {why if w != 'ready' else what_it_changes(outs[e['id']])}")
    if check:
        print("Checks done. Nothing changed.")
        vf = [(e["id"], result[e["id"]][1], cmd_for(e["id"])) for e in pend if result.get(e["id"], ("",""))[1].startswith("check failed")]
        print(verdict_block([], vf, [(sid, w[1]) for sid, w in result.items() if sid not in {f[0] for f in vf}] + [(e["id"], "dry run") for e in ready_list], use_colour(), stopped=False)); return 0
    ready_list = order_after_needs(ready_list)
    folder = manifest = None; applied_ids, undo_of, todo_of, stopped = [], {}, {}, False
    undo_all = lambda: _py.cmd(f"tools/owner_run.py --undo {folder}")
    for e in ready_list:
        sid, n = e["id"], e.get("needs")
        if stopped: result[sid] = ("left", "not asked: the run stopped at a failed script"); continue
        if n and n in ids_ready and n not in applied_ids and not any(x["id"] == n and x["status"] == "done" for x in reg):
            result[sid] = ("left", f"not asked: it needs {n} first and {n} was not applied"); continue
        pre = "Secret step (you type the secret here) " if e.get("secret") else "Step "
        q = f"{pre}{sid} ({e['file']}) would: {what_it_changes(outs[sid])}\nRun it now? [y/N] "
        if ask(q).strip().lower() != "y": result[sid] = ("left", "you answered no"); continue
        if folder is None:
            folder = bak / f"owner-run-{time.strftime('%Y%m%d-%H%M%S')}"; items = snapshot(folder, files_to_save(root, home))
            manifest = {"files": items, "applied": []}; (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
            print(f"Backup folder: {folder}")
        rc, out = run(sd / e["file"], [], root, dict(os.environ), bool(e.get("secret"))) if e.get("secret") else run(sd / e["file"], [], root, dict(os.environ))
        print(f"--- {e['file']} (exit {rc})" + (f"\n{out.rstrip()}" if out else ""))      # the full output (a key may be in it) is for the screen only
        if rc != 0:
            result[sid] = ("failed", f"exit {rc}: " + (redact((out.strip().splitlines() or ["no output"])[-1])[:140] if not e.get("secret") else "see the screen above")); stopped = True
            print(f"STOPPED at {e['file']}. Applied before it: {', '.join(manifest['applied']) or 'nothing'}. Undo all: {undo_all()}"); continue
        result[sid] = ("ran", "applied"); applied_ids.append(sid); manifest["applied"].append(e["file"])
        undo_of[sid] = undo_lines(out) if not e.get("secret") else []; todo_of[sid] = todo_lines(out) if not e.get("secret") else []
        manifest.setdefault("undo", {})[e["file"]] = undo_of[sid]
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8"); mark_done(bak, sid)
    for e in pend:     # anything pending that has no result yet stays
        result.setdefault(e["id"], ("left", "not reached"))
    order = [e["id"] for e in reg if e["id"] in result]
    group = lambda w: [sid for sid in order if result[sid][0] == w]
    rows = []
    for sid in order:
        w, why = result[sid]; e = next(x for x in reg if x["id"] == sid)
        if w == "ran":
            todo = ("the secret was shown on screen only and is NOT in this file; where it is kept: run " + _py.cmd(f"tools/owner_scripts/{e['file']} --check") + " (it says so)") if e.get("secret") \
                   else ("; ".join(todo_of.get(sid) or []) or "nothing: done")
            und = "; ".join(undo_of.get(sid) or []) or undo_all()
            if e.get("secret") and not undo_of.get(sid): und = undo_all()
        elif w == "failed": todo, und = "fix the cause shown above, then run again: " + cmd_for(sid), "nothing was marked done; " + undo_all()
        elif w == "left": todo, und = f"{why}. Run it later: {cmd_for(sid)}", "nothing changed"
        else:
            todo = "wait: " + why.split(", ", 1)[-1] if why.startswith("held") else ("nothing" if why.startswith("already") else f"fix the cause ({why}), then run: {cmd_for(sid)}")
            und = "nothing changed"
        rows.append((sid, f"{w.upper()}{'' if w == 'ran' else ' - ' + why}", todo, und))
    print("\nSummary")
    print("  ran: " + (", ".join(group("ran")) or "none"))
    print("  skipped: " + ("; ".join(f"{sid} ({result[sid][1]})" for sid in group("skipped")) or "none"))
    print("  failed: " + (", ".join(group("failed")) or "none"))
    print("  left: " + (", ".join(group("left") + [s_ for s_ in group("skipped") if not result[s_][1].startswith(("already",))]) or "none"))
    tab = redact(table(rows)); print(tab)
    isfail = lambda sid: result[sid][0] == "failed" or result[sid][1].startswith("check failed")      # #4140: a failed check is a failure too
    vp, vf = group("ran"), [(sid, result[sid][1], cmd_for(sid)) for sid in order if isfail(sid)]
    vn = [(sid, result[sid][1]) for sid in order if sid not in vp and not isfail(sid)]
    plain = redact(verdict_block(vp, vf, vn, stopped=stopped))
    try:
        bak.mkdir(parents=True, exist_ok=True); sp = bak / f"owner-summary-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        sp.write_text(plain + "\n\n" + tab + "\n", encoding="utf-8"); print(f"The same table is saved in {sp} (outside the repo; it never holds a secret value).")
    except OSError as ex: print(f"Could not save the table ({ex}); it is above.")
    print(redact(verdict_block(vp, vf, vn, use_colour(), stopped=stopped)))     # #4140: the LAST lines on screen
    if close and vp and not vf and not stopped:      # #5060: ALL PASSED closes the to-dos of the scripts that ran
        done = close(vp)
        if done: print("Board: closed " + ", ".join(done))
    return 2 if stopped else 0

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
    """Entries pending on this machine for more than `hours` since 'added'."""
    on_pc = private_jobs().on_pc()
    stale = []
    for entry in effective(reg, done, refused):
        if entry["status"] != "pending" or (not on_pc and pc_only(entry)):
            continue
        added = epoch(entry.get("added"))
        if added and now - added > hours * 3600:
            stale.append(entry)
    return stale

def alarm_text(stale):
    who = lambda e: f"{e['id']} ({'owner-only: ' + e.get('reason', '') + (' - ' + e['gate_reason'] if e.get('gate_reason') else '') if e.get('kind') == 'owner-only' else 'agent-run'})"
    ag = [e for e in stale if e.get("kind", "agent") in AGENT_KINDS]
    t = f"{len(stale)} owner script(s) pending for over {ALARM_H} h and not run: " + ", ".join(who(e) for e in stale) + "."
    if ag: t += " Orchestrator: run the agent-kind ones through tools/runner/script_gate.py (Opus approver first)."
    if len(ag) < len(stale): t += " For an owner-only one give the owner its ONE command (printed and copied): " + _py.cmd("tools/owner_run.py --cmd <id>")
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
    ap.add_argument("--only", metavar="ID", help="run one script (and the pending scripts it needs)")
    ap.add_argument("--yes", action="store_true", help="with --only: the pasted command is the yes (for the chat, which has no keyboard); never for a secret, money, force-push, privacy, delete, gate-refused or waiting script")
    ap.add_argument("--ready", action="store_true", help="check every pending script, run the ready ones one by one (a y/N each), print one summary table (#4113)")
    ap.add_argument("--cmd", metavar="ID", help="print the owner's one command for that script and copy it to the clipboard; runs nothing")
    ap.add_argument("--card", metavar="FILE", help="with --cmd, inspector only: JSON with title, what, risk, undo, review (plain Hebrew) for a one-tap card instead of the command")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:])
    if a.ready and (a.only or a.undo or a.cmd): print("--ready cannot be combined with --only, --undo or --cmd. Nothing changed."); sys.exit(2)
    if a.ready and not a.check and not sys.stdin.isatty(): print("--ready asks you a y/N for each script: it needs a terminal you type in. Agents do not run it. Nothing changed."); sys.exit(1)   # #4113: owner only
    if a.yes and (not a.only or a.undo or a.cmd or a.check): print("--yes goes only with --only <id>. Nothing changed."); sys.exit(2)
    if a.card and not a.cmd: print("--card goes only with --cmd <id>. Nothing changed."); sys.exit(2)
    sys.exit(undo(a.undo) if a.undo else give(a.cmd, card=a.card) if a.cmd else ready(check=a.check, close=lambda ids: close_todos(ids, load_registry())) if a.ready else main(check=a.check, only=a.only, yes=a.yes, close=lambda ids: close_todos(ids, load_registry())))
