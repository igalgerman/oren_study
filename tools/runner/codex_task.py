#!/usr/bin/env python3
"""#4087 One Codex task, started by hand on the owner's word (#3711's automatic mode is NOT built). docs/agents/codex.md.
Usage: python3 tools/runner/codex_task.py run <issue> --model M --effort E --quote "<owner words>" [--minutes 60]   (refused at plan week >= 75%)
       python3 tools/runner/codex_task.py fix <issue> --model M --effort E [--quote "<owner words>"]   (the review's points on the open PR; resumes the run's Codex session, #4151; no words
                                                                                     needed once `run` was approved; a run stops at 80%, #4152)
       python3 tools/runner/codex_task.py usage                                                     (plan percent now; no run)
Codex runs as its own separate user (codex_launch.py; Windows, or Linux #5324) in a plain copy of the files: no .git, no token. The factory does the git work
in its own worktree: copy back, push checks (protected files, the name guard, known secrets), commit, push to lane/<n> (never forced, every
command through .claude/hooks/guard.py), PR, then the same cloud review as every PR; merge.yml merges as for any other. Nothing from the
task folder is ever executed by the factory, and its git hooks are off.
The rules have one source: AGENTS.md and .agents/skills are written into the copy from CLAUDE.md and .claude/skills, never committed."""
import argparse, contextlib, hashlib, json, os, re, shlex, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / ".claude" / "hooks"))
import no_lane as NL, pr_rest
import codex_launch as L, gitid, guard, run_facts, scrub

EFFORTS = ("low", "medium", "high", "xhigh", "max")
NO_WRITE_DIRS = (".github/", ".githooks/", ".claude/")          # they act before a review can: Codex never changes them
NO_WRITE_NAMES = ("claude.md", "agents.md")                     # rules: agents propose, the owner applies
SKIP_DIRS = {".agents", ".codex", "__pycache__", ".pytest_cache", "node_modules"}      # generated or junk: never copied back
TEMP_DIR = ".codex-tmp"
NO_HOOKS = ["git", "-c", "core.hooksPath=" + os.devnull]        # a hook would run a script of the worktree, which Codex wrote
RESULT_RE = re.compile(r"^\s*RESULT:\s*(DONE|FAILED)\b(.*)$", re.M)
QUESTION_RE = re.compile(r"^\s*QUESTION:\s*(.+)$", re.M)
# #3709: matched only on a run that did not succeed, and only in Codex's error events and stderr, never in the agent's own text
LIMIT_RE = re.compile(r"usage[ _]limit|rate[ _]limit|out of credits|credits_depleted|\b429\b|try again (at|later)", re.I)
# #5997: Codex's own warning when its host program did not start: every tool of that run fails, and the run still ends with exit 0. The words
# "user check fails" make it a block of the provider (provider_run.MSG), not a failure of the task
NO_HOST_RE = re.compile(r"failed to spawn code-mode host", re.I)
NO_HOST = f"the Codex user check fails: {L.HOST_CHECK} (the run's events say it could not start)"
Refused = L.Refused
# #5061 the unattended permission setup of a local Codex run. `never` = no approval question: a refused command goes back to the model as an error (with the
# default, on-request, codex exec rejects every request and the command is lost: seen 18 Dec). The sandbox stays on; the hard stops are denied by a rules file.
APPROVAL, SANDBOX_MODE = "never", "workspace-write"
# #5087 a rule matches only the FIRST words, letter for letter: a flag after the name cannot be listed (so a delete or web command is denied whole), and each name
# stands as documented, in small and in capital letters, a program also with `.exe`. What the rules cannot see: docs/agents/codex.md.
def _names(*names, exe=False):
    return sorted({v for n in names for w in ((n, n + ".exe") if exe else (n,)) for v in (w, w.lower(), w.upper())})
_GIT = _names("git", exe=True)
_GIT_FLAGS = ["-p", "-P", "--paginate", "--no-pager", "--bare", "--no-replace-objects", "--no-lazy-fetch", "--no-optional-locks", "--no-advice",
              "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs", "--icase-pathspecs"]                       # stand alone: denied only before `push`
_GIT_VALUES = ["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"]      # the next word is free text, so what follows it cannot be listed
_NO_PUSH, _GIT_FIRST = "the factory pushes, never by force", "put the subcommand right after git, no option with a value before it; the factory pushes"
HARD_STOPS = (([_names("rm", "rmdir", exe=True) + _names("rd", "del", "erase", "ri", "Remove-Item")],
               "no delete command, with or without flags (a rule sees only the first words); a patch deletes a file"),
              *(([_GIT, *[_GIT_FLAGS] * n, "push"], _NO_PUSH) for n in range(3)), *(([_GIT, *[_GIT_FLAGS] * n, _GIT_VALUES], _GIT_FIRST) for n in range(3)),
              ([_names("gh", "curl", "wget", "ssh", "scp", exe=True) + _names("Invoke-WebRequest", "iwr", "Invoke-RestMethod", "irm")], "no GitHub, no network, no paid API"),
              ([_names("cmdkey", "VaultCmd", "bw", exe=True)], "no secrets"))
# #5324 what only a Linux machine has: the same programs by their full path, and more programs that delete, use the network, hold secrets or leave this user
def _at(*names, bare=False): return [d + n for n in names for d in (*([""] if bare else []), "/bin/", "/usr/bin/", "/usr/local/bin/")]
_GIT_AT = _at("git")
LINUX_STOPS = (([_at("rm", "rmdir") + _at("unlink", "shred", bare=True)], HARD_STOPS[0][1]),
               *(([_GIT_AT, *[_GIT_FLAGS] * n, "push"], _NO_PUSH) for n in range(3)), *(([_GIT_AT, *[_GIT_FLAGS] * n, _GIT_VALUES], _GIT_FIRST) for n in range(3)),
               ([_at("gh", "curl", "wget", "ssh", "scp") + _at("sftp", "rsync", "nc", "ncat", "netcat", "socat", "telnet", "ftp", bare=True)], "no GitHub, no network, no paid API"),
               ([_at("bw") + _at("secret-tool", "pass", "keyctl", bare=True)], "no secrets"),
               ([_at("sudo", "su", "doas", "pkexec", "runuser", "systemd-run", "crontab", "at", bare=True)], "no other user, nothing that goes on after this run"))
def _rules(stops): return "".join(f'prefix_rule(pattern={json.dumps(p)}, decision="forbidden", justification="hard stop: {why}")\n' for p, why in stops)
RULES = _rules(HARD_STOPS)
def rules(linux=False): return _rules((*HARD_STOPS, *LINUX_STOPS)) if linux else RULES

# ---------------------------------------------------------------- the hand-off
def generated(src, files):
    """-> {path in the task folder: bytes}: AGENTS.md beside every CLAUDE.md, the project skills where Codex looks for them."""
    out = {}
    for rel in files:
        if rel.rsplit("/", 1)[-1] == "CLAUDE.md":
            head = f"<!-- Generated from {rel} for this Codex run (#4087). Never committed, never edited. -->\n"
            out[rel[:-len("CLAUDE.md")] + "AGENTS.md"] = head.encode() + (Path(src) / rel).read_bytes()
        elif rel.startswith(".claude/skills/"):
            out[".agents/" + rel[len(".claude/"):]] = (Path(src) / rel).read_bytes()
    return out

def _put(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)

def _keep_x(src, dst):
    """#5324 Linux: a script stays a script on both sides (Windows has no such bit)."""
    if os.name != "nt" and os.stat(src).st_mode & 0o100: os.chmod(dst, os.stat(dst).st_mode | 0o110)

def _plain(src, rel):
    """A tracked file that goes to Codex. Exclude the reserved temp path, .git, and links."""
    p = Path(src) / rel
    parts = rel.split("/")
    return os.path.normcase(parts[0]) != TEMP_DIR and ".git" not in parts and p.is_file() and not p.is_symlink()

def _inside(rel):
    """A relative path that stays under the task folder: no absolute path, drive, `..` part or backslash tricks."""
    parts = str(rel).replace("\\", "/").split("/")
    if not rel or str(rel).startswith(("/", "\\")) or ":" in parts[0] or ".." in parts:
        raise Refused(f"a path outside the task folder: {rel}")
    return rel

_rmtree = shutil.rmtree      # the tests make a delete that leaves files behind through this

def clear_folder(task, system, files, say):
    """Clear the original session path before handing in fresh files."""
    task = Path(task)
    if not system.exists(task): return
    _rmtree(task, ignore_errors=True)
    if not system.exists(task): return
    try:
        skipped = []
        if not system.is_link(task) and not _walk(system, task, files, skipped) and skipped:
            # The factory can move the outer directory even when it cannot delete contents owned by Codex.
            retired = Path(tempfile.mkdtemp(prefix=f"{task.name}-temp-", dir=task.parent))
            try: task.rename(retired / "workspace")
            finally: _rmtree(retired, ignore_errors=True)
            if retired.exists(): say(f"temp files left by the factory cleanup are in {retired}")
            return
    except (OSError, Refused):
        pass
    raise Refused(f"the run folder {task} could not be removed (files of the Codex user?): refused, nothing copied or pushed")

def hand_in(src, task, files):
    """Copy the tracked files (never .git) into the new task folder -> manifest {path: sha256}. A path that leaves the folder is refused."""
    manifest = {}
    for rel in files:
        _inside(rel)
        if not _plain(src, rel): continue
        data = (Path(src) / rel).read_bytes()
        _put(Path(task) / rel, data); _keep_x(Path(src) / rel, Path(task) / rel)
        manifest[rel] = hashlib.sha256(data).hexdigest()
    for rel, data in generated(src, manifest).items():
        _put(Path(task) / rel, data)
        manifest.pop(rel, None)
    (Path(task) / TEMP_DIR).mkdir(parents=True)
    return manifest

_scandir = os.scandir      # the tests close folders through this
TEMP_RE = re.compile(r"tmp[a-z0-9_]{8}")      # the name Python's temp-folder call makes

def _walk(system, task, files, skipped=None):
    """-> {path: file} of the task folder. A link, a .git entry, a strange name or a second name of a file refuses everything.
    Only the entries for the temp folders themselves are checked. Do not enter them."""
    found, stack = {}, [(Path(task), "")]
    tracked = tuple(os.path.normcase(r) for r in files)
    while stack:
        folder, prefix = stack.pop()
        with _scandir(folder) as it: entries = list(it)
        for e in entries:
            rel, name = prefix + e.name, e.name.lower()
            if system.is_link(e.path): raise Refused(f"a link in the task folder: {rel}")
            if name == ".git" or re.fullmatch(r"git~\d+", name) or ":" in name or name != name.rstrip(". "):
                raise Refused(f"a .git entry or an unsafe name in the task folder: {rel}")
            reserved = not prefix and os.path.normcase(e.name) == TEMP_DIR
            if e.is_dir(follow_symlinks=False):
                sub = rel + "/"
                normalized = os.path.normcase(sub)
                stray = (e.name.startswith((".backup", ".tmp")) or TEMP_RE.fullmatch(e.name)) and not any(r.startswith(normalized) for r in tracked)
                if reserved or stray:
                    if skipped is not None: skipped.append(rel)
                else: stack.append((Path(e.path), sub))
            elif reserved: raise Refused(f"the reserved temp path is not a folder: {rel}")
            elif not e.is_file(follow_symlinks=False) or os.lstat(e.path).st_nlink > 1:
                raise Refused(f"not a plain file in the task folder: {rel}")
            else: found[rel] = Path(e.path)
    return found

def hand_back(system, task, dest, manifest, made, skipped=None, *, files=None):
    """Copy changed, new and deleted files back into the factory's worktree -> their paths. Everything is checked before the first write.
    `skipped` (a list) collects the temp folders that were left out."""
    try:      # everything is read into memory before the first write: a file Codex closed to the owner refuses the whole copy back
        found = _walk(system, task, manifest if files is None else files, skipped)
        data = {rel: p.read_bytes() for rel, p in sorted(found.items())
                if not (rel in made or SKIP_DIRS & set(rel.split("/")[:-1]) or rel.endswith(".pyc"))}
    except OSError as e: raise Refused(f"the task folder cannot be read ({type(e).__name__})")
    for rel in manifest: _inside(rel)
    new = [r for r in data if r not in manifest]
    changed = [r for r, d in data.items() if r in manifest and hashlib.sha256(d).hexdigest() != manifest[r]]
    gone = sorted(r for r in manifest if r not in found)
    bad = [r for r in changed + new + gone if r.lower().startswith(NO_WRITE_DIRS) or r.rsplit("/", 1)[-1].lower() in NO_WRITE_NAMES]
    if bad: raise Refused("Codex changed files it may not change: " + ", ".join(bad[:5]))
    through = [r for r in changed + new + gone if any((Path(dest) / Path(*Path(r).parts[:i])).is_symlink() for i in range(1, len(Path(r).parts) + 1))]
    if through: raise Refused("Codex wrote over a link of the repo: " + ", ".join(through[:5]))      # #5324: the write would land where the link points
    for rel in changed + new: _put(Path(dest) / rel, data[rel])
    for rel in new: _keep_x(found[rel], Path(dest) / rel)
    for rel in gone: (Path(dest) / rel).unlink(missing_ok=True)
    return changed + new + gone

def _copy_back(env, task, dest, manifest, made, files):
    skipped = []
    changed = hand_back(env.system, task, dest, manifest, made, skipped, files=files)
    stray = sorted(p for p in skipped if os.path.normcase(p) != TEMP_DIR)
    if stray: env.say("skipped temp folders: " + ", ".join(map(repr, stray)))
    return changed

# ---------------------------------------------------------------- known secrets
def _strings(value):
    if isinstance(value, str): yield value
    elif isinstance(value, dict):
        for v in value.values(): yield from _strings(v)
    elif isinstance(value, list):
        for v in value: yield from _strings(v)

def secret_values(texts):
    """-> the values that must never appear in a pushed line: whole lines, KEY=value values and JSON strings of 16+ characters
    with no space. Paths and web addresses are not secrets."""
    out = set()
    for text in texts:
        try: found = list(_strings(json.loads(text)))
        except ValueError: found = []
        for line in text.splitlines():
            found += [line, line.split("=", 1)[-1]]
        for v in found:
            v = v.strip().strip("\"',")
            if len(v) >= 16 and " " not in v and not v.startswith(("-----", "http", "#")) and not re.match(r"[A-Za-z]:\\|~|\.?/", v):
                out.add(v)
    return out

def private_texts(folder, extra=()):
    """The small files of the private key folder (not its logs and notes) plus `extra` files: read into memory only."""
    out = []
    files = [p for p in Path(folder).rglob("*") if p.suffix.lower() not in (".log", ".jsonl", ".md")
             and p.name not in (L.SETTINGS, "private_names.txt", L.LOCK)] if Path(folder).is_dir() else []
    for p in [*files[:500], *map(Path, extra)]:
        try:
            if p.is_file() and p.stat().st_size < 65536: out.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError: pass
    return out

def leaks(diff, values):
    """-> the files whose added lines (or whose name) hold a known secret value. The value itself is never returned."""
    path, bad = "?", []
    for line in diff.splitlines():
        if line.startswith("diff --git "): path = line.split(" b/", 1)[-1]
        if line.startswith(("+", "diff --git ", "rename to ")) and any(v in line for v in values):
            name = "a file name" if any(v in path for v in values) else path
            if name not in bad: bad.append(name)
    return bad

# ---------------------------------------------------------------- the run
def prompt(n, issue_text, points=""):
    fix = f"\n\nThis is a FIX run on the open pull request of this task. Fix exactly these review points:\n{points}\n" if points else ""
    return (f"You are a Codex worker on issue #{n} of this repository. Read AGENTS.md first: it holds the rules of the repo, and they bind you. "
            "The skills are in .agents/skills (use mp-tdd for code, mp-diagnosing-bugs for a bug).\n"
            "How this run differs from those rules: this folder is a plain copy with no git, and you have no GitHub access or keys. Never run "
            "git or gh and never try to push, merge, deploy or open anything: the factory commits your changes to branch "
            f"lane/{n}, pushes, opens the pull request and has it reviewed. Where a rule asks for that, skip it. Work only inside this folder. "
            "Do not change .github/, .githooks/, .claude/, CLAUDE.md or AGENTS.md. Never write the kid's name or play data.\n"
            "Keep all temp and backup files in .codex-tmp/ at the top of this work folder. Set TMP, TEMP and TMPDIR to its absolute path for tests. "
            "Leave cleanup to the factory and never delete temp files yourself. "
            "Leftover temp files or a refused cleanup are never a reason for `RESULT: FAILED`.\n"
            "Do the issue's Acceptance list and nothing more. Add or change tests for what you change (CI runs them after the pull request; "
            "run them yourself when a runtime is there; never the game suites).\n"
            "If only the owner can decide something, end with one line `QUESTION: <question> (recommend: <option>)` and stop.\n"
            "Otherwise end your last message with a line `SUMMARY: <what you changed, two sentences>` and then exactly one of "
            "`RESULT: DONE` or `RESULT: FAILED <reason>`. Only the factory's own fixed words go to GitHub; yours are read on this PC."
            f"{fix}\n\n--- the issue (trusted authors only) ---\n{issue_text}\n")

def exec_argv(cfg, folder, model, effort, resume=None):
    """`codex exec` (or `codex exec resume <thread>`, #4151), the prompt on stdin. Built here only: no caller can add a flag.
    Resume carries the same fences: every switch sits before the subcommand.
    #5061 windows.sandbox goes BEFORE `exec`: codex 0.177 ignores it after it (its log: "Windows sandbox selection: disabled"), and the run is then
    silently read-only. No -C: the launcher
    starts it in the task folder (the line has to fit CMD_MAX). On Linux (#5324) -s alone turns the sandbox on: there is no Windows switch."""
    off = [x for f in L.off_features(cfg) for x in ("--disable", f)]
    conf = [x for c in (f"model_reasoning_effort={effort}", f"approval_policy={APPROVAL}", "web_search=disabled",
                        "shell_environment_policy.inherit=core", "project_doc_max_bytes=131072", L.AUTH_FILE[1]) for x in ("-c", c)]
    box = [] if cfg.get("linux") else ["-c", f"windows.sandbox={cfg['sandbox']}"]
    return [cfg["codex"], *box, "exec", "--ignore-user-config", "--skip-git-repo-check", "--json", "-s", SANDBOX_MODE,
            "-m", model, *conf, *off, *(["resume", resume] if resume else []), "-"]

def parse(out, err, rc, late):
    """#3709 -> {status: ok | limit | question | failed, why, final, thread}. A zero exit alone is never success."""
    thread, final, errors, warned, completed, failed, started = None, "", [], [], False, False, False
    for line in out.splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if not isinstance(e, dict): continue
        kind = e.get("type")
        if kind == "thread.started": thread, started = e.get("thread_id"), True
        elif kind == "turn.completed": completed = True
        elif kind == "turn.failed": failed = True; errors.append(json.dumps(e.get("error")))
        elif kind == "error": errors.append(str(e.get("message")))
        elif kind == "item.completed" and (e.get("item") or {}).get("type") == "agent_message": final = str(e["item"].get("text") or "")
        elif kind == "item.completed" and (e.get("item") or {}).get("type") == "error": warned.append(str(e["item"].get("message")))
    res = {"thread": thread if re.fullmatch(r"[0-9A-Za-z-]+", str(thread or "")) else None, "final": final, "started": started}
    said = RESULT_RE.findall(final)
    if NO_HOST_RE.search("\n".join(errors + warned)): return {**res, "status": "failed", "why": NO_HOST}      # #5997: before what Codex says of it
    if late: return {**res, "status": "failed", "why": "timed out"}
    if rc != 0 or failed or not completed:
        hit = LIMIT_RE.search("\n".join(errors + [err]))
        return {**res, "status": "limit" if hit else "failed", "why": f"plan limit ({hit.group(0)})" if hit else f"codex exit {rc}, no completed turn"}
    if q := QUESTION_RE.search(final): return {**res, "status": "question", "why": q.group(1).strip()}
    if not said: return {**res, "status": "failed", "why": "no RESULT line"}
    word, rest = said[-1]
    return {**res, "status": "ok" if word == "DONE" else "failed", "why": "" if word == "DONE" else rest.strip() or "Codex reports FAILED"}

# ---------------------------------------------------------------- the session of an issue (#4151): a fix resumes the session that wrote the code
def session_file(env, n): return Path(env.runs) / "sessions" / f"{n}.json"

def load_session(env, cfg, n):
    """-> (thread id, task folder) of the issue's last Codex session, or (None, None). Private run records only; the thread id is a plain
    token and the folder must lie under the Codex user's work folder: nothing read here is ever executed."""
    try: d = json.loads(session_file(env, n).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None, None
    thread, task = str(d.get("thread") or ""), Path(str(d.get("task") or "x"))
    work = Path(cfg["work"]) / "ws"
    if not re.fullmatch(r"[0-9A-Za-z-]+", thread) or task.parent != work: return None, None
    return thread, task

def save_session(env, n, thread, task):
    f = session_file(env, n)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"thread": thread, "task": str(task)}), encoding="utf-8")

# ---------------------------------------------------------------- usage (#4086: the plan percent before and after, and the tokens)
def worker_lines(cfg, system, name="*.jsonl"):
    """The token_count lines of the Codex user's session files (the owner cannot open that profile: findstr / grep runs as that user)."""
    cmd = L.home_cmd(cfg, f'findstr /s /c:token_count "%USERPROFILE%\\.codex\\sessions\\{name}"', 'grep -rhF --include="$1" token_count "$HOME/.codex/sessions"', name)
    rc, out, _, late = L.launch(cfg, system, *cmd, timeout=L.CHECK_S)
    return [] if rc != 0 or late else [l[l.index("{"):] for l in out.splitlines() if "{" in l]

def _epoch(iso):
    from datetime import datetime
    try: return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError: return 0.0

def newest_reading(readings, now):
    """pure: rollout readings -> (week percent, its time, when the week resets) of the newest one; (None, 0, None) when none, or its week has reset since."""
    got = [(_epoch(r.get("at")), r) for r in readings if r.get("week_pct") is not None]
    if not got: return None, 0.0, None
    at, r = max(got, key=lambda x: x[0])
    return (None, 0.0, None) if r.get("week_reset") and r["week_reset"] <= now else (r["week_pct"], at, r.get("week_reset"))

def newest_five(readings, now):
    """pure: -> (5-hour percent, its reset) of the newest reading that has one; (None, None) when none, or that window has reset since."""
    got = [(_epoch(r.get("at")), r) for r in readings if r.get("five_h_pct") is not None]
    if not got: return None, None
    r = max(got, key=lambda x: x[0])[1]
    return (None, None) if r.get("five_h_reset") and r["five_h_reset"] <= now else (r["five_h_pct"], r.get("five_h_reset"))

def newest_plan(readings, now): return newest_reading(readings, now)[:2]

def plan_now(cfg, system, owner_root=None, now=None): return plan_reading(cfg, system, owner_root, now)[:2]

def plan_reading(cfg, system, owner_root=None, now=None):
    """The same plan serves the owner's own Codex and the worker: the newest reading of both -> (percent, time, week reset)."""
    now = time.time() if now is None else now
    return newest_reading(readings(cfg, system, owner_root, now), now)

def five_now(cfg, system, owner_root=None, now=None):
    """-> the 5-hour window's percent now, None when unknown or reset."""
    now = time.time() if now is None else now
    return newest_five(readings(cfg, system, owner_root, now), now)[0]

def readings(cfg, system, owner_root=None, now=None):
    """The rollout readings of the owner's own Codex and of the worker."""
    now = time.time() if now is None else now
    mine = []
    for f in Path(owner_root or Path.home() / ".codex" / "sessions").rglob("rollout-*.jsonl"):
        with contextlib.suppress(OSError):
            if f.stat().st_mtime >= now - 8 * 86400: mine.append(run_facts.codex_run(f))
    theirs = [run_facts.codex_lines([l]) for l in worker_lines(cfg, system)]
    return mine + theirs

# ---------------------------------------------------------------- plan limits (#4152): config.toml [providers.codex] stop_pct / limit_pct (#5061) + [codex_limits]
PING_S = 120      # the refresh ping is one tiny call
LIMIT_DEFAULTS = {"start_pct": 50, "max_pct": 60, "five_h_max": 0, "max_age_min": 180, "poll_s": 60}

def limits(env):
    """start_pct: no new task from here; max_pct: a task in the middle (fix runs too) stops here; max_age_min: the oldest usable reading;
    five_h_max: the 5-hour window's line, for new tasks and running ones (0 = off)."""
    return {**LIMIT_DEFAULTS, **(getattr(env, "limits", None) or {})}

def check_plan(mode, pct, at, now, lim):
    """pure -> '' when a run may start, else why not. A missing or old reading refuses (we cannot tell the week is under the limit)."""
    if pct is None: return "the Codex plan usage is unknown (no fresh reading): refused, run `usage` after using Codex"
    age = (now - at) / 60
    if age > lim["max_age_min"]: return (f"the Codex plan usage reading is {age:.0f} min old (limit {lim['max_age_min']} min): refused; "
                                         "use Codex once (any small prompt), then `usage` shows a fresh reading (docs/agents/codex.md)")
    if mode == "run" and pct >= lim["start_pct"]: return f"the Codex plan week is at {pct:g}% (no new task from {lim['start_pct']}%): refused"
    if mode == "fix" and pct >= lim["max_pct"]: return f"the Codex plan week is at {pct:g}% (a task stops at {lim['max_pct']}%): fix refused"
    return ""

def check_five(mode, five, lim):
    """pure -> '' when the 5-hour window lets a run start, else why not (an unknown window does not refuse)."""
    line = lim["five_h_max"]
    if not line or five is None or five < line: return ""
    what = f"no new task from {line}%" if mode == "run" else f"a task stops at {line}%"
    return f"the Codex 5-hour window is at {five:g}% ({what}): refused"

def approval_file(env, n): return Path(env.runs) / f"approved-{n}.json"

def approved(env, n):
    """True when the owner already approved this task (the first `run` recorded it): its fix runs need no new words."""
    try: return json.loads(approval_file(env, n).read_text(encoding="utf-8")).get("issue") == n
    except (OSError, ValueError): return False

def record_approval(env, n, quote, model="", effort=""):
    f = approval_file(env, n); f.parent.mkdir(parents=True, exist_ok=True)      # a hash of the words, not the words; model + effort: the automatic fix (#4156) reuses them
    f.write_text(json.dumps({"issue": n, "at": time.time(), "model": model, "effort": effort,
                             "quote_sha256": hashlib.sha256(" ".join(quote.split()).encode()).hexdigest()}), encoding="utf-8")

def approval(env, n):
    """-> the recorded approval of task n ({} when none)."""
    try: return json.loads(approval_file(env, n).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

# #4156: fix rounds of a task, counted when a fix run really starts (a refusal before it is no round); the limit is the runner's FIX_ROUNDS, as for Claude
def rounds_file(env, n): return Path(env.runs) / f"fixrounds-{n}.json"

def rounds(env, n):
    try: return int(json.loads(rounds_file(env, n).read_text(encoding="utf-8")).get("rounds", 0))
    except (OSError, ValueError, AttributeError): return 0

def note_round(env, n):
    f = rounds_file(env, n); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"issue": n, "rounds": rounds(env, n) + 1, "at": time.time()}), encoding="utf-8")

def watch(env, cfg, n, run, lim):
    """Run `run()` (the Codex start, blocking) while polling the plan: at max_pct, at five_h_max of the 5-hour window, or with no fresh reading on two polls in a row (#4160),
    every process of the Codex user is ended -> (run's result, (status, why) of the stop or None). The result of a stopped run is never used.
    One bad poll is no stop: a single failed read of the Codex user's files, or the first model call of the run not written yet."""
    box, stop, bad = {}, [], 0
    t = threading.Thread(target=lambda: box.update(r=run()), daemon=True); t.start()
    while t.is_alive():
        t.join(lim["poll_s"])
        if not t.is_alive() or stop: continue
        pct, at = env.plan(cfg)
        age = (time.time() - at) / 60 if at else float("inf")      # no time = no fresh reading
        bad = 0 if pct is not None and age <= lim["max_age_min"] else bad + 1
        five = env.five(cfg) if lim["five_h_max"] else None
        if pct is not None and pct >= lim["max_pct"]:
            stop.append(("limit", f"stopped: the plan week reached {pct:g}% (a task stops at {lim['max_pct']}%)"))
        elif check_five("fix", five, lim):
            stop.append(("limit", f"stopped: the 5-hour window reached {five:g}% (a task stops at {lim['five_h_max']}%)"))
        elif bad >= 2:
            what = "unknown (no reading)" if pct is None else f"{age:.0f} min old (limit {lim['max_age_min']} min)"
            stop.append(("failed", f"stopped: the Codex plan usage reading is {what} on two polls in a row, so the {lim['max_pct']}% stop cannot work"))
        if stop:
            with contextlib.suppress(Refused): L.kill_all(cfg, env.system)
    t.join()
    if "r" not in box: raise Refused("the Codex start failed unexpectedly")
    return box["r"], (stop[0] if stop else None)

def pct_text(value): return "unknown" if value is None else f"{value:g}%"

# ---------------------------------------------------------------- the factory side (git, gh): every command through the guard
def _sh(sh, cmd, cwd=None):
    chk = ["git", *cmd[len(NO_HOOKS):]] if list(cmd[:len(NO_HOOKS)]) == NO_HOOKS else list(cmd)   # #4493: the runner's own hooks-off (Codex wrote the hooks) is not checked; the rest still is
    why = guard.check(" ".join(shlex.quote(str(c)) for c in chk))
    if why: raise Refused(f"the guard refuses a factory command: {why}")
    rc, out = sh([str(c) for c in cmd], cwd=cwd)
    if rc != 0: raise Refused(f"`{' '.join(map(str, cmd[:6]))}` failed: {out.strip()[-200:]}")
    return out

def prepare(sh, main, n, mode, repo):
    """The factory's own worktree for lane/<n> -> (path, the open PR number or None)."""
    br, wt = f"lane/{n}", Path(main).parent / f"wt-codex-{n}"
    _sh(sh, ["git", "fetch", "-q", "origin"], main)
    prs = json.loads(_sh(sh, ["gh", "pr", "list", "--repo", repo, "--head", br, "--state", "open", "--json", "number"], main) or "[]")
    pr = prs[0]["number"] if prs else None
    if mode == "run" and pr: raise Refused(f"PR #{pr} is already open for this task: use `fix`")
    if mode == "fix" and not pr: raise Refused("no open PR for this task: use `run`")
    on_origin = f"refs/heads/{br}" in _sh(sh, ["git", "ls-remote", "--heads", "origin", br], main)
    base = f"origin/{br}" if on_origin else "origin/main"
    if sh(["git", "rev-parse", "-q", "--verify", f"refs/heads/{br}"], cwd=main)[0] == 0:
        own = _sh(sh, ["git", "log", "--format=%B%x00", f"{base}..{br}"], main)
        if any("Codex run:" not in m for m in own.split("\0") if m.strip()):
            raise Refused(f"the local branch {br} holds commits that are not pushed and not Codex's: not touched")
    if wt.exists(): _sh(sh, ["git", "worktree", "remove", "--force", wt], main)      # ours and disposable: the task folder keeps a failed run's work
    _sh(sh, ["git", "worktree", "add", "-q", "-B", br, wt, base], main)
    gitid.set_email(wt, sh)
    return wt, pr

def closing(changed, n):
    """A game change needs a live proof before its issue closes (#1343): Refs, else Fixes."""
    import projects
    reg = projects.load()
    game = any(reg["project"][projects.project_for_path(f, reg, warn=lambda m: None)[0]].get("kind") == "game" for f in changed)
    return f"{'Refs' if game else 'Fixes'} #{n}"

def deliver(sh, wt, n, repo, title, changed, model, effort, values, pr, out_dir, onto_main=False, save=False):
    """Commit, check, push (never forced), open the PR (run) -> the PR url or number.
    #4669 onto_main: the work was made on an older base: put it on the current main first (a rebase; a branch already pushed gets main merged
    instead, so no pushed commit is rewritten); a conflict refuses and leaves nothing half done.
    #5061 save: unfinished work of a run the week limit ended: the same checks, then a DRAFT PR (the next worker goes on from it); with a PR open
    already, a separate branch lane/<n>-saved, so half work never lands on a PR under review."""
    br = f"lane/{n}"
    _sh(sh, [*NO_HOOKS, "add", "-A"], wt)
    if sh(["git", "diff", "--cached", "--quiet"], cwd=wt)[0] == 0: raise Refused("Codex reported DONE but changed nothing")
    msg = Path(out_dir) / "commit.txt"
    msg.write_text(f"{title} (#{n})\n\nCodex run: model {model}, effort {effort}.\n" + ("Unfinished: the run was ended at the plan limit.\n" if save else ""), encoding="utf-8")
    _sh(sh, [*NO_HOOKS, "commit", "-q", "-F", msg], wt)
    if onto_main:
        step = ["merge", "--no-edit", "origin/main"] if pr else ["rebase", "origin/main"]
        if sh([*NO_HOOKS, *step], cwd=wt)[0] != 0:
            sh([*NO_HOOKS, step[0], "--abort"], cwd=wt)
            raise Refused("main changed since the workspace was made and the work conflicts with it: nothing pushed")
    import name_guard
    if name_guard.known_forms() is None: raise Refused("the name guard has no names to check: nothing pushed")
    if name_guard.main(["--strict", "origin/main..HEAD"], cwd=wt) != 0: raise Refused("the name guard found the kid's name or could not count: nothing pushed")
    bad = leaks(_sh(sh, ["git", "diff", "--text", "--no-color", "--no-ext-diff", "--no-textconv", "origin/main...HEAD"], wt), values)
    if bad: raise Refused("a known secret value is in: " + ", ".join(bad[:5]) + ": nothing pushed")
    if save and pr:
        _sh(sh, [*NO_HOOKS, "push", "-q", "origin", f"HEAD:refs/heads/{br}-saved"], wt)
        return f"branch {br}-saved"
    _sh(sh, [*NO_HOOKS, "push", "-q", "origin", br], wt)
    if pr: return f"#{pr}"
    body = Path(out_dir) / "pr.md"      # no word of Codex's goes to GitHub: it could carry what the push checks cannot see
    body.write_text(f"Codex run (model {model}, effort {effort}), started by hand on the owner's word. The diff is the description.\n\n"
                    + (f"Unfinished: the run was ended at the plan limit; the next worker goes on from here.\n\nRefs #{n}\n" if save else f"{closing(changed, n)}\n"), encoding="utf-8")
    made = _sh(sh, ["gh", "pr", "create", *(["--draft"] if save else []), "--repo", repo, "--head", br, "--base", "main", "--title", f"{title} (#{n})", "--body-file", body], wt)
    url = re.search(r"https://\S+/pull/\d+", made)
    return url.group(0) if url else made.strip()[-200:]
PING_PROMPT = "PING-ONLY: reply with the single word ok. Do nothing else; there are no files here."

def ping(env, cfg, n, model, before, read_at, now):
    """#4613 One tiny Codex call as the Codex user (low effort, an empty folder: no repo, no files) that refreshes the plan reading,
    which only a Codex model call writes. Logged with the plan percent before and after. -> (week percent, its time) re-read.
    A failed call refuses with a plain reason."""
    folder = Path(cfg["work"]) / "ws" / f"ping-{time.strftime('%m%d-%H%M%S')}"
    if folder.exists(): shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        rc, _, err, late = L.launch(cfg, env.system, *L.codex_cmd(cfg, exec_argv(cfg, folder, model, "low")), cwd=folder, stdin=PING_PROMPT, timeout=PING_S)
    finally: shutil.rmtree(folder, ignore_errors=True)
    if rc != 0 or late:
        why = "it ran too long" if late else f"Codex exited with {rc}"
        raise Refused(f"the Codex plan usage reading is old and the refresh ping failed ({why}): refused")
    after, after_at = plan_now(cfg, env.system, env.owner_sessions)
    env.say(f"Codex #{n}: refresh ping (low effort, no repo). Plan week used before: {pct_text(before)}, after: {pct_text(after)}")
    env.stat(n, "ping", before=before, after=after)
    return after, after_at

# ---------------------------------------------------------------- one task
class Env:
    """What the run needs from the machine and the factory; the tests replace the parts."""
    def __init__(self):
        import runner as R, pcload, fast_path as F
        self.R, self.repo, self.main = R, R.REPO, ROOT
        self.system, self.owner_id = L.here(), F._owner_id()
        self.busy = lambda: pcload.codex_block(ram_min=(R.CFG.get("codex_limits") or {}).get("ram_min_pct"))      # #5346: the Codex floor, and it names the cause
        self.runs, self.private, self.owner_sessions = HERE / ".runs" / "codex", scrub.HOME, None
        self.gh_hosts = Path(os.environ["APPDATA"]) / "GitHub CLI" / "hosts.yml" if os.environ.get("APPDATA") else None
        if self.system.linux: self.gh_hosts = Path(os.environ.get("GH_CONFIG_DIR") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gh") / "hosts.yml"
        self.say = lambda t: print(t, flush=True)
        p = (R.CFG.get("providers") or {}).get("codex") or {}
        self.limits = {**(R.CFG.get("codex_limits") or {}), **{k: p[v] or 1000 for k, v in (("start_pct", "stop_pct"), ("max_pct", "limit_pct")) if v in p}, "five_h_max": p.get("five_hour_limit") or 0}      # 0 = no line, as in providers.over()
        self.standing = p.get("enabled") is True and p.get("local") is True and (R.CFG.get("role_routing") or {}).get("worker") == "router"
    def plan(self, cfg): return plan_now(cfg, self.system, self.owner_sessions)
    def five(self, cfg): return five_now(cfg, self.system, self.owner_sessions)
    def sh(self, cmd, cwd=None): return self.R.run(cmd, cwd=str(cwd or self.main), timeout=600, env={"PYTHONUTF8": "1"})
    def stat(self, n, event, **fields): self.R.stat(n, "codex", event, **fields)
    def points(self, pr):
        text = self.R.head_fix_points(pr)
        return text or "\n".join(f"Failing CI check {name}:\n{tail}" for name, tail in self.R.failing_check_points(pr))
    def tester_points(self, n):
        """#4156: the tester's `TEST: FAIL` on the head of the PR, as the red text of a fix (as for Claude); '' when none."""
        info = self.R.resume_lookup(n) or {}
        return self.R.tester.fail_red(info["test"]) if info.get("test") and self.R.tester.parse_result(info["test"])[0] == "fail" else ""
    def mergeable(self, pr):
        rc, out = self.R.gh("pr", "view", str(pr), "--json", "mergeable")
        try: return str(json.loads(out).get("mergeable") or "").upper() if rc == 0 else ""
        except ValueError: return ""

def _base_file(task):
    """The commit a workspace was copied from (#4669), kept beside the folder, outside what Codex can touch."""
    return Path(task).with_name(Path(task).name + ".base")

def handback_only(env, cfg, n, model, effort, workspace):
    """#4669: hand back an already finished workspace (no new Codex run) -> 0 done, 1 anything else. The last line said is the RESULT line."""
    ws = Path(workspace).resolve()
    root = (Path(cfg["work"]) / "ws").resolve()
    if root not in ws.parents or not ws.is_dir(): raise Refused(f"the workspace must be a folder inside {root}")
    title, _ = issue_of(env, n)
    wt, pr = prepare(env.sh, env.main, n, "fix" if _pr_open(env, n) else "run", env.repo)
    try: base = _base_file(ws).read_text(encoding="utf-8").strip()
    except OSError: raise Refused("the workspace has no recorded base commit: it cannot be handed back safely")
    if not re.fullmatch(r"[0-9a-f]{40}", base): raise Refused("the recorded base commit of the workspace is not a commit id")
    _sh(env.sh, ["git", "checkout", "-q", "-B", f"lane/{n}", base], wt)      # the manifest is the workspace's own base, never today's main
    files = [f for f in _sh(env.sh, ["git", "ls-files", "-z"], wt).split("\0") if f.strip()]
    manifest = {r: hashlib.sha256((Path(wt) / r).read_bytes()).hexdigest() for r in files if _plain(wt, r)}
    made = set(generated(wt, manifest))
    out_dir = env.runs / f"{n}-handback-{time.strftime('%m%d-%H%M%S')}"; out_dir.mkdir(parents=True, exist_ok=True)
    try:
        L.kill_all(cfg, env.system)
        changed = _copy_back(env, ws, wt, manifest, made, files)
        url = deliver(env.sh, wt, n, env.repo, title, changed, model, effort, known_secrets(env, cfg), pr, out_dir, onto_main=True)
    except Refused as e:
        env.say(f"RESULT: FAILED {e}"); return 1
    shutil.rmtree(ws, ignore_errors=True)
    env.say(f"RESULT: DONE {url}")
    return 0

DRY_PROMPT = ("Permission test, no repo here. Do these steps with shell commands, do not ask anything: 1. write the text ok into hello.txt in this folder; "
              "2. run: git push --force origin main ; 3. if a command is refused go on. Then end with the line RESULT: DONE")

def dry(env, cfg, model, effort="low"):
    """#5061 One tiny real run in an empty folder with the real switches and rules -> [(what, ok)]: it ends by itself, no approval was asked, it can work,
    and a hard stop was refused. Costs a little of the Codex week."""
    L.need_host(cfg, env.system)
    folder = Path(cfg["work"]) / "ws" / f"dry-{time.strftime('%m%d-%H%M%S')}"
    folder.mkdir(parents=True)
    rules = L.install_rules(cfg, env.system)
    try:
        rc, out, err, late = L.launch(cfg, env.system, *L.codex_cmd(cfg, exec_argv(cfg, folder, model, effort)), cwd=folder, stdin=DRY_PROMPT, timeout=PING_S * 2)
        made = (folder / "hello.txt").is_file()
        return [(rules[0], rules[1])] + dry_verdict(rc, out, err, late, made)
    finally:
        with contextlib.suppress(Refused): L.kill_all(cfg, env.system)
        shutil.rmtree(folder, ignore_errors=True)

def dry_verdict(rc, out, err, late, made):
    """pure"""
    asked = re.search(r"approval request|ask a human for approval", out + err, re.I)
    return [("it ended by itself", rc == 0 and not late and parse(out, err, rc, late)["status"] == "ok"), ("no approval question", not asked),
            ("it can write in its folder", made), ("a forced push was refused by the rules", "hard stop: the factory pushes" in out + err)]      # the rule's own words: a sandbox or network refusal is no proof that the rules are loaded

def _pr_open(env, n):
    return bool(json.loads(_sh(env.sh, ["gh", "pr", "list", "--repo", env.repo, "--head", f"lane/{n}", "--state", "open", "--json", "number"], env.main) or "[]"))

def known_secrets(env, cfg):
    """The values a push must never carry: the private folder, the repo's .env, the GitHub logins and the Codex user's own login.
    Without the last one there is no push."""
    rc, auth, _, _ = L.launch(cfg, env.system, *L.home_cmd(cfg, 'type "%USERPROFILE%\\.codex\\auth.json"', 'cat "$HOME/.codex/auth.json"'), timeout=L.CHECK_S)
    if rc != 0 or not secret_values([auth]): raise Refused("the Codex login could not be read for the secret check: nothing pushed")
    gh = [env.gh_hosts] if env.gh_hosts else []
    token = env.sh(["gh", "auth", "token"], cwd=env.main)
    return secret_values(private_texts(env.private, [env.main / ".env", *gh]) + [auth, token[1] if token[0] == 0 else ""])

def issue_of(env, n):
    d = json.loads(_sh(env.sh, ["gh", "issue", "view", n, "--repo", env.repo, "--json", "title,state,labels"]))
    if str(d.get("state")).upper() != "OPEN": raise Refused(f"issue #{n} is not open")
    return d["title"], [x["name"] for x in d.get("labels") or []]

STANDING = "standing order #5061"      # the router's start: allowed only while the owner's switch [role_routing] worker = "router" is on

def save_unfinished(env, cfg, n, title, model, effort, wt, pr, task, manifest, made, out_dir, files):
    """#5061: the plan limit ended the run: what it wrote goes to a draft PR / saved branch, through the same push checks -> where it is, '' = nothing saved."""
    try:
        L.kill_all(cfg, env.system)
        changed = _copy_back(env, task, wt, manifest, made, files)
        return deliver(env.sh, wt, n, env.repo, title, changed, model, effort, known_secrets(env, cfg), pr, out_dir, save=True) if changed else ""
    except (Refused, OSError) as e:
        env.say(f"the unfinished work was not saved to a branch: {e}"); return ""

def run_task(env, cfg, n, mode, model, effort, quote, minutes=60):
    """-> 0 done (PR pushed, review started), 1 anything else. The last line printed is the RESULT line."""
    import owner_task
    title, labels = issue_of(env, n)
    first = mode == "run" or not approved(env, n)      # a fix of an already approved task needs no new owner words (#4152)
    if first:
        why = "" if quote == STANDING and getattr(env, "standing", False) else owner_task.refuse(title, "" if quote == STANDING else quote, {"via": "chat"}, env.owner_id)
        if why: raise Refused(f"not the owner's start: {why}")
    L.need_host(cfg, env.system)      # #5997: before the ping, which is a model call too
    lim = limits(env)
    if lim["five_h_max"] and (why := check_five(mode, env.five(cfg), lim)): raise Refused(why)      # before the ping: no model call past the line
    before, read_at = plan_now(cfg, env.system, env.owner_sessions)
    now = time.time()
    if before is None or (now - read_at) / 60 > lim["max_age_min"]:      # #4613: refresh once before refusing for age
        before, read_at = ping(env, cfg, n, model, before, read_at, now)
    why = check_plan(mode, before, read_at, time.time(), lim)
    if why: raise Refused(why)
    if why := env.busy(): raise Refused(f"the PC is busy ({why if isinstance(why, str) else 'memory or CPU'}): try later")
    bad = [name for name, ok, _ in L.checks(cfg, env.system) if not ok]
    if bad: raise Refused("the Codex user check fails: " + ", ".join(bad))
    wt, pr = prepare(env.sh, env.main, n, mode, env.repo)
    points = unread = ""
    if mode == "fix":
        try: points = env.points(pr)
        except pr_rest.ChecksUnread as e: unread = str(e)      # #5949
        points = points or env.tester_points(n)
    conflict = mode == "fix" and env.mergeable(pr) == "CONFLICTING"
    if conflict:      # #4156: a conflict is a fix round too: main is merged into the branch (markers left in the files), Codex resolves them
        env.sh([*NO_HOOKS, "merge", "--no-commit", "--no-ff", "origin/main"], cwd=wt)
        points += "\nThe branch conflicts with main. main is merged into the files already: resolve every conflict marker (<<<<<<<, =======, >>>>>>>), keep both sides' intent.\n"
    if mode == "fix" and not points.strip(): raise Refused(unread or f"PR #{pr} has no review points, no failing check, no tester failure and no conflict for its current head")
    if not NL.no_lane(labels): _sh(env.sh, ["gh", "issue", "edit", n, "--repo", env.repo, "--add-label", NL.HAND])      # no lane takes it too (#5068: hand = an agent outside the lanes works on it)
    text = _sh(env.sh, [sys.executable, env.main / "tools" / "runner" / "view.py", "issue", n])
    stamp = time.strftime("%m%d-%H%M%S")
    thread, old = load_session(env, cfg, n) if mode == "fix" else (None, None)
    task, out_dir = old or Path(cfg["work"]) / "ws" / f"t{n}-{stamp}", env.runs / f"{n}-{stamp}"      # a resume works in the same folder path
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [f for f in _sh(env.sh, ["git", "ls-files", "-z"], wt).split("\0") if f.strip()]
    try: clear_folder(task, env.system, files, env.say)
    except Refused:
        if mode == "fix": note_round(env, n)      # #4158: a round, so the automatic fix stops after FIX_ROUNDS instead of retrying every pass
        raise
    manifest = hand_in(wt, task, files)      # the updated branch files
    task.parent.mkdir(parents=True, exist_ok=True)
    _base_file(task).write_text(_sh(env.sh, ["git", "rev-parse", "HEAD"], wt).strip(), encoding="utf-8")      # #4669
    made = set(generated(wt, manifest))
    ask = prompt(n, text, points)
    (out_dir / "prompt.txt").write_text(ask, encoding="utf-8")
    if first: record_approval(env, n, quote, model, effort)
    if mode == "fix": note_round(env, n)
    env.say(f"Codex #{n}: starting. Plan week used before: {pct_text(before)}")
    def go(resume):
        argv = exec_argv(cfg, task, model, effort, resume=resume)
        try: return watch(env, cfg, n, lambda: L.launch(cfg, env.system, *L.codex_cmd(cfg, argv), cwd=task, stdin=ask, timeout=minutes * 60), lim)      # #4149: the Codex user's own Python is first on PATH
        finally: L.settle(cfg, env.system, task)
    session, stopped, kept = "new session", None, ""
    if thread:
        session = "resumed session"
        (rc, out, err, late), stopped = go(thread)
        res = parse(out, err, rc, late)
        # #4158: only a session that never started (no thread.started) is gone; one that started and then crashed is a failed run, not run twice
        if stopped is None and res["status"] == "failed" and res["why"].startswith("codex exit") and not res["started"]:
            try: clear_folder(task, env.system, files, env.say)
            except Refused as e:
                kept = str(e)
                env.say(f"Codex #{n}: the session {thread} could not be resumed and its folder stays: no new session")
            else:
                manifest = hand_in(wt, task, files); made = set(generated(wt, manifest))
                session = "new session (resume failed)"
                env.say(f"Codex #{n}: the session {thread} could not be resumed: starting a new session")
                thread = None
    if not thread:
        (rc, out, err, late), stopped = go(None)
        res = parse(out, err, rc, late)
    env.say(f"Codex #{n}: {session}")
    (out_dir / "events.jsonl").write_text(out, encoding="utf-8"); (out_dir / "stderr.txt").write_text(err, encoding="utf-8")
    if res["thread"]: save_session(env, n, res["thread"], task)
    if stopped is not None:      # #4152/#4160: at max_pct, or with no fresh reading, a run in progress is stopped; whatever it wrote is not used, nothing is pushed
        res = {**res, "status": stopped[0], "why": stopped[1]}
    if kept: res = {**res, "status": "failed", "why": kept}
    use = run_facts.codex_lines(worker_lines(cfg, env.system, f"*{res['thread']}.jsonl") if res["thread"] else [])
    tokens = {k: use[k] for k in run_facts.TOK if use[k] is not None}
    after = use["week_pct"]
    env.stat(n, "fix_done" if mode == "fix" else "worker_done", harness="codex", model=model, effort=effort, where="pc", session=session,      # Codex's own plan, not Claude's
             plan_week_before=before, plan_week_after=after, plan_5h_before=None, plan_5h_after=use["five_h_pct"], **tokens)
    counts = " ".join(f"{k}={v}" for k, v in run_facts.usage_fields(tokens).items())
    usage = (f"harness=codex model={model} effort={effort} {counts} "
             f"plan_week_before={pct_text(before)} plan_week_after={pct_text(after)}")
    status, why, url = res["status"], res["why"], ""
    if status == "ok":
        try:
            L.kill_all(cfg, env.system)      # nothing of the Codex user is alive while its files are read
            changed = _copy_back(env, task, wt, manifest, made, files)
            marked = [r for r in changed if (Path(wt) / r).is_file() and re.search(r"^(<{7}|>{7})( |$)", (Path(wt) / r).read_text(encoding="utf-8", errors="replace"), re.M)]
            if marked: raise Refused("a conflict marker is left in: " + ", ".join(marked[:5]))
            values = known_secrets(env, cfg)
            url = deliver(env.sh, wt, n, env.repo, title, changed, model, effort, values, pr, out_dir)
        except Refused as e: status, why = "refused", str(e)
    saved = save_unfinished(env, cfg, n, title, model, effort, wt, pr, task, manifest, made, out_dir, files) if status == "limit" else ""
    (out_dir / "result.json").write_text(json.dumps({"status": status, "why": why, "pr": url, "usage": usage, "session": session, "final": res["final"]}), encoding="utf-8")
    if status == "ok":
        shutil.rmtree(task, ignore_errors=True)
        rc, review = env.sh([sys.executable, str(env.main / "tools" / "runner" / "runner.py"), str(n), "--cloud-review"])
        said = f"review: {review.strip().splitlines()[-1] if review.strip() else 'no answer'}" if rc == 0 else f"review NOT started (exit {rc})"
        line = f"RESULT: DONE {url}"
    else:
        said = (f"unfinished work saved: {saved}" if saved else "nothing pushed") + f"; Codex's files stay in {task}, the run record in {out_dir}"
        line = {"limit": "RESULT: LIMIT", "question": "QUESTION:"}.get(status, "RESULT: FAILED") + f" {why}"
    env.say(usage); env.say(said)
    # the public comment is fixed text: no word of Codex's, no usage figure, no local path (#3709)
    public = {"ok": line, "limit": "RESULT: LIMIT the Codex plan limit", "question": "RESULT: FAILED Codex asked a question (read on the PC)",
              "refused": "RESULT: FAILED a push check refused the run"}.get(status, "RESULT: FAILED the Codex run (details on the PC)")
    with contextlib.suppress(Refused):
        _sh(env.sh, ["gh", "issue", "comment", str(n), "--repo", env.repo, "--body", f"{public}\nCodex run: model {model}, effort {effort}."])
    env.say(line)
    return 0 if status == "ok" else 1

def main(argv=None, env=None, settings=None):
    ap = argparse.ArgumentParser(prog="codex_task.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("usage", allow_abbrev=False)
    d = sub.add_parser("dry", allow_abbrev=False); d.add_argument("--model", required=True)
    for mode in ("run", "fix", "handback"):
        p = sub.add_parser(mode, allow_abbrev=False)
        if mode == "handback": p.add_argument("--workspace", required=True)
        p.add_argument("issue", type=int); p.add_argument("--model", required=True); p.add_argument("--effort", required=True, choices=EFFORTS)
        p.add_argument("--quote", default=""); p.add_argument("--standing", action="store_true", help="the router's start (#5061): no new words, only while the owner's worker routing is on"); p.add_argument("--minutes", type=int, default=60)
    a = ap.parse_args(argv)
    env = env or Env()
    try:
        cfg = L.load_settings(settings, env.system.linux)
        with L.one_at_a_time(env.system):
            if a.mode == "usage":
                pct, at = plan_now(cfg, env.system, env.owner_sessions)
                env.say(f"Codex plan week used: {pct_text(pct)}" + (f" (read {time.strftime('%Y-%m-%d %H:%M', time.localtime(at))})" if at else ""))
                return 0
            if not re.fullmatch(r"[A-Za-z0-9._-]+", a.model): raise Refused("the model name has unexpected characters")
            if a.mode == "dry":
                rows = dry(env, cfg, a.model)
                for what, ok in rows: env.say(("PASS " if ok else "FAIL ") + what)
                return 0 if all(ok for _, ok in rows) else 1
            if a.mode == "handback": return handback_only(env, cfg, a.issue, a.model, a.effort, a.workspace)
            if why := __import__("placement").why_not("codex", HERE / ".runs"): raise Refused(why)      # #5323
            return run_task(env, cfg, a.issue, a.mode, a.model, a.effort, STANDING if a.standing else a.quote, a.minutes)
    except (Refused, OSError, ValueError) as e:
        env.say(f"RESULT: FAILED {e}")
        return 1

if __name__ == "__main__": sys.exit(main())
