#!/usr/bin/env python3
"""#4087 One Codex task, started by hand on the owner's word (#3711's automatic mode is NOT built). docs/agents/codex.md.
Usage: python3 tools/runner/codex_task.py run <issue> --model M --effort E --quote "<owner words>" [--minutes 60]   (refused at plan week >= 75%)
       python3 tools/runner/codex_task.py fix <issue> --model M --effort E [--quote "<owner words>"]   (the review's points on the open PR; resumes the run's Codex session, #4151; no words
                                                                                     needed once `run` was approved; a run stops at 80%, #4152)
       python3 tools/runner/codex_task.py usage                                                     (plan percent now; no run)
Codex runs as its own separate user (codex_launch.py; Windows, or Linux #5324) in a plain copy of the files: no .git, no token. The factory does the git work
in its own worktree: copy back, push checks (protected files, the name guard, known secrets), commit, push to lane/<n> (never forced, every
command through .claude/hooks/guard.py), PR, then the same cloud review as every PR; the runner merges as for any other. Nothing from the
task folder is ever executed by the factory, and its git hooks are off.
The rules have one source: AGENTS.md and .agents/skills are written into the copy from CLAUDE.md and .claude/skills, never committed."""
import argparse, contextlib, hashlib, json, os, re, shutil, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / ".claude" / "hooks"))
import no_lane as NL, pr_rest, providers as P
import codex_launch as L, gitid, israel_time, run_facts, safety_box as B, scrub
from safety_box import NO_HOOKS, guarded as _sh, leaks, secret_values

EFFORTS = ("low", "medium", "high", "xhigh", "max")
TEMP_DIR = ".codex-tmp"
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

# #6182 the copy in, the checked copy back and the known secrets are the shared safety box (safety_box.py); here is what only Codex has
BOX = B.Box("Codex", TEMP_DIR, own_dirs=(".agents", ".codex"), settings=(L.SETTINGS, L.LOCK), generated=generated)
hand_in, hand_back, clear_folder, _put = BOX.hand_in, BOX.hand_back, BOX.clear_folder, B._put
def private_texts(folder, extra=()): return B.private_texts(folder, extra, BOX.settings)

def _copy_back(env, task, dest, manifest, made, files):
    skipped = []
    changed = hand_back(env.system, task, dest, manifest, made, skipped, files=files)
    stray = sorted(p for p in skipped if os.path.normcase(p) != TEMP_DIR)
    if stray: env.say("skipped temp folders: " + ", ".join(map(repr, stray)))
    return changed

# ---------------------------------------------------------------- the run
def prompt(n, issue_text, points="", who="Codex", temp=TEMP_DIR, reading=()):
    fix = f"\n\nThis is a FIX run on the open pull request of this task. Fix exactly these review points:\n{points}\n" if points else ""
    if reading:      # #6755: the reading stays with the role that can read
        fix += ("\n\nThese Acceptance points need a live reading, GitHub, server logs or a browser. The reading itself is NOT your job and no reason for "
                "`RESULT: FAILED`: do all code and tests they ask for, and leave the rest.\n" + "".join(f"- {p}\n" for p in reading))
    return (f"You are a worker ({who}) on issue #{n} of this repository. Read AGENTS.md first: it holds the rules of the repo, and they bind you. "
            "The skills are in .agents/skills (use mp-tdd for code, mp-diagnosing-bugs for a bug).\n"
            "How this run differs from those rules: this folder is a plain copy with no git, and you have no GitHub access or keys. Never run "
            "git or gh and never try to push, merge, deploy or open anything: the factory commits your changes to branch "
            f"lane/{n}, pushes, opens the pull request and has it reviewed. Where a rule asks for that, skip it. Work only inside this folder. "
            "Do not change .github/, .githooks/, .claude/, CLAUDE.md or AGENTS.md. Never write the kid's name or play data.\n"
            f"Keep all temp and backup files in {temp}/ at the top of this work folder. Set TMP, TEMP and TMPDIR to its absolute path for tests. "
            "Leave cleanup to the factory and never delete temp files yourself. "
            "Leftover temp files or a refused cleanup are never a reason for `RESULT: FAILED`.\n"
            "Do the issue's Acceptance list and nothing more. Add or change tests for what you change (CI runs them after the pull request; "
            "run them yourself when a runtime is there; never the game suites).\n"
            "If only the owner can decide something, end with one line `QUESTION: <question> (recommend: <option>)` and stop.\n"
            "Otherwise end your last message with a line `SUMMARY: <what you changed, two sentences>` and then exactly one of "
            "`RESULT: DONE` or `RESULT: FAILED <reason>`. Only the factory's own fixed words go to GitHub; yours are read on this PC."
            f"{fix}\n\n--- the issue (trusted authors only) ---\n{issue_text}\n")

def exec_argv(cfg, folder, model, effort, resume=None, browser=False):
    """`codex exec` (or `codex exec resume <thread>`, #4151), the prompt on stdin. Built here only: no caller can add a flag.
    Resume carries the same fences: every switch sits before the subcommand.
    #5061 windows.sandbox goes BEFORE `exec`: codex 0.177 ignores it after it (its log: "Windows sandbox selection: disabled"), and the run is then
    silently read-only. No -C: the launcher
    starts it in the task folder (the line has to fit CMD_MAX). On Linux (#5324) -s alone turns the sandbox on: there is no Windows switch.
    browser (#6174) = a tester run: its sandbox has the network and the path of the browser; every other run has neither."""
    off = [x for f in L.off_features(cfg) for x in ("--disable", f)]
    conf = [x for c in (f"model_reasoning_effort={effort}", f"approval_policy={APPROVAL}", "web_search=disabled",
                        "shell_environment_policy.inherit=core", "project_doc_max_bytes=131072", L.AUTH_FILE[1],
                        *([L.NET, "shell_environment_policy.set={" + ", ".join(f'{k}="{v}"' for k, v in L.BROWSER_ENV.items()) + "}"] if browser else [])) for x in ("-c", c)]
    box = [] if cfg.get("linux") else ["-c", f"windows.sandbox={cfg['sandbox']}"]
    return [cfg["codex"], *box, "exec", "--ignore-user-config", "--skip-git-repo-check", "--json", "-s", SANDBOX_MODE,
            "-m", model, *conf, *off, *(["resume", resume] if resume else []), "-"]

def parse(out, err, rc, late, judge=False):
    """#3709 -> {status: ok | limit | question | failed, kind, why, final, thread}. A zero exit alone is never success.
    judge (#6174): the last message is a review or a test comment, with no RESULT line; codex_judge.py checks it."""
    thread, final, errors, warned, completed, failed, started = None, "", [], [], False, False, False
    tokens = dict.fromkeys(run_facts.TOK, 0)
    for line in out.splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if not isinstance(e, dict): continue
        kind = e.get("type")
        if kind == "thread.started": thread, started = e.get("thread_id"), True
        elif kind == "turn.completed":
            completed = True
            usage = e.get("usage")
            if isinstance(usage, dict):
                cached = usage.get("cached_input_tokens", 0)
                inp, output = usage.get("input_tokens"), usage.get("output_tokens")
                if all(type(v) is int and v >= 0 for v in (cached, inp, output)):
                    tokens["input"] += max(0, inp - cached)
                    tokens["output"] += output
                    tokens["cache_read"] += cached
        elif kind == "turn.failed": failed = True; errors.append(json.dumps(e.get("error")))
        elif kind == "error": errors.append(str(e.get("message")))
        elif kind == "item.completed" and (e.get("item") or {}).get("type") == "agent_message": final = str(e["item"].get("text") or "")
        elif kind == "item.completed" and (e.get("item") or {}).get("type") == "error": warned.append(str(e["item"].get("message")))
    res = {"thread": thread if re.fullmatch(r"[0-9A-Za-z-]+", str(thread or "")) else None, "final": final, "started": started, "tokens": tokens}
    said = RESULT_RE.findall(final)
    if NO_HOST_RE.search("\n".join(errors + warned)): return {**res, "status": "failed", "kind": "no_host", "why": NO_HOST}      # #5997: before what Codex says of it
    if late: return {**res, "status": "failed", "kind": "timeout", "why": "timed out"}
    if rc != 0 or failed or not completed:
        hit = LIMIT_RE.search("\n".join(errors + [err]))
        if hit: res["until"] = limit_until("\n".join(errors + [err]))      # #6755
        return {**res, "status": "limit" if hit else "failed", "kind": "limit" if hit else "exit",
                "why": f"plan limit ({hit.group(0)})" if hit else f"codex exit {rc}, no completed turn"}
    if judge: return {**res, "status": "ok", "kind": "judge", "why": ""}
    if q := QUESTION_RE.search(final): return {**res, "status": "question", "kind": "question", "why": q.group(1).strip()}
    if not said: return {**res, "status": "failed", "kind": "missing_result", "why": "no RESULT line"}
    word, rest = said[-1]
    return {**res, "status": "ok" if word == "DONE" else "failed", "kind": "reported",
            "why": "" if word == "DONE" else rest.strip() or "Codex reports FAILED"}

# ---------------------------------------------------------------- the hour a limit message names (#6755)
TRY_IN = re.compile(r"try again in((?:[\s,]*(?:and )?\d+ ?(?:days?|hours?|minutes?|mins?|seconds?)\b)+)", re.I)
TRY_AT = re.compile(r"try again (?:at|after) (?:(?P<mon>[A-Z][a-z]{2})[a-z]* (?P<day>\d{1,2})(?:st|nd|rd|th)?,? (?P<year>\d{4}),? (?:at )?)?(?P<h>\d{1,2}):(?P<m>\d{2})(?: ?(?P<ap>[AaPp])[Mm])?")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

def machine_zone():
    """The zone Codex writes its hours in: the machine's own (it runs with an empty environment), not the TZ the factory sets (#5688). None = the clock of this process."""
    if os.name == "nt": return None
    try:
        from zoneinfo import ZoneInfo
        with open("/etc/localtime", "rb") as f: return ZoneInfo.from_file(f)
    except (OSError, ValueError): return None

def limit_until(text, now=None, zone=...):
    """-> the unix time named in a limit message, or None (no hour, or one that cannot be a plan window)."""
    from datetime import datetime, timedelta
    now = time.time() if now is None else now
    until = None
    if m := TRY_IN.search(text):
        unit = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        until = now + sum(int(v) * unit[u[0].lower()] for v, u in re.findall(r"(\d+) ?([A-Za-z]+)", m[1]))
    elif m := TRY_AT.search(text):
        here = datetime.fromtimestamp(now, machine_zone() if zone is ... else zone)
        hour = int(m["h"]) % 12 + (12 if m["ap"].lower() == "p" else 0) if m["ap"] else int(m["h"])
        try:
            when = here.replace(hour=hour, minute=int(m["m"]), second=0, microsecond=0)
            if m["mon"]: when = when.replace(year=int(m["year"]), month=MONTHS.index(m["mon"]) + 1, day=int(m["day"]))
            elif when.timestamp() < now - 120: when += timedelta(days=1)      # the minute is cut off: just past is no tomorrow
        except ValueError: return None
        until = when.timestamp()
    return until if until and now < until <= now + 8 * 86400 else None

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

def newest_plan(readings, now): return newest_reading(readings, now)[:2]

def plan_now(cfg, system, owner_root=None, now=None): return plan_reading(cfg, system, owner_root, now)[:2]

def plan_reading(cfg, system, owner_root=None, now=None):
    """The same plan serves the owner's own Codex and the worker: the newest reading of both -> (percent, time, week reset)."""
    now = time.time() if now is None else now
    mine = []
    for f in Path(owner_root or Path.home() / ".codex" / "sessions").rglob("rollout-*.jsonl"):
        with contextlib.suppress(OSError):
            if f.stat().st_mtime >= now - 8 * 86400: mine.append(run_facts.codex_run(f))
    theirs = [run_facts.codex_lines([l]) for l in worker_lines(cfg, system)]
    return newest_reading(mine + theirs, now)

# ---------------------------------------------------------------- plan limits (#4152): config.toml [providers.codex] stop_pct / limit_pct (#5061) + [codex_limits]
PING_S = 120      # the refresh ping is one tiny call
LIMIT_DEFAULTS = {"start_pct": 75, "max_pct": 80, "max_age_min": 180, "poll_s": 60}

def limits(env):
    """start_pct: no new task from here; max_pct: a task in the middle (fix runs too) stops here; max_age_min: the oldest usable reading."""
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

def approval_file(runs, n): return Path(runs) / f"approved-{n}.json"

def approved(env, n):
    """True when the owner already approved this task (the first `run` recorded it): its fix runs need no new words."""
    try: return json.loads(approval_file(env.runs, n).read_text(encoding="utf-8")).get("issue") == n
    except (OSError, ValueError): return False

def record_approval(env, n, quote, model="", effort=""):
    f = approval_file(env.runs, n); f.parent.mkdir(parents=True, exist_ok=True)      # a hash of the words, not the words; model + effort: the automatic fix (#4156) reuses them
    f.write_text(json.dumps({"issue": n, "at": time.time(), "model": model, "effort": effort,
                             "quote_sha256": hashlib.sha256(" ".join(quote.split()).encode()).hexdigest()}), encoding="utf-8")
    handed_file(env.runs, n).unlink(missing_ok=True); fix_file(env, n).unlink(missing_ok=True)      # #6272: a new start on the owner's word is Codex's again

def approval(env, n):
    """-> the recorded approval of task n ({} when none)."""
    try: return json.loads(approval_file(env.runs, n).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

# #4156: fix rounds of a task, counted only when a fix run pushed a new head to the PR branch (#6272); the limit is the runner's FIX_ROUNDS, as for Claude
def rounds_file(env, n): return Path(env.runs) / f"fixrounds-{n}.json"

def rounds(env, n):
    try: return int(json.loads(rounds_file(env, n).read_text(encoding="utf-8")).get("rounds", 0))
    except (OSError, ValueError, AttributeError): return 0

def note_round(env, n):
    f = rounds_file(env, n); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"issue": n, "rounds": rounds(env, n) + 1, "at": time.time()}), encoding="utf-8")

# #6272: a fix run that started is marked until it pushed. A mark whose run is over = nothing pushed: codex_auto.py hands the PR to Claude, once (`handed`)
def fix_file(env, n): return Path(env.runs) / f"fixrun-{n}.json"

def handed_file(runs, n): return Path(runs) / f"toclaude-{n}.json"

def start_fix_mark(env, n):
    f = fix_file(env, n); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"issue": n, "pid": os.getpid(), "at": time.time()}), encoding="utf-8")

def end_fix_mark(env, n): fix_file(env, n).write_text(json.dumps({"issue": n, "pid": 0, "at": 0}), encoding="utf-8")

def fix_mark(env, n):
    try: return json.loads(fix_file(env, n).read_text(encoding="utf-8"))
    except FileNotFoundError: return None
    except (OSError, ValueError): return {"issue": n, "pid": 0, "at": 0}      # half written: its run died

def note_handed(env, n, why=""):
    handed_file(env.runs, n).write_text(json.dumps({"issue": n, "at": time.time(), "why": why}), encoding="utf-8"); fix_file(env, n).unlink(missing_ok=True)

def parked_nothing(env, n):
    """#6755: True when the task left Codex because a fix run found nothing left to change (a delivered fix is `handed` too)."""
    try: return json.loads(handed_file(env.runs, n).read_text(encoding="utf-8")).get("why") == NOTHING
    except (OSError, ValueError, AttributeError): return False

def handed(env, n): return handed_file(env.runs, n).exists()

NOTHING = "nothing left to change"
# #6755: what Codex's own FAILED words are about. Its words only CHOOSE from this fixed list, the first that fits; none of them is ever posted
REASONS = ((NOTHING, re.compile(r"nothing (?:left )?to (?:change|do)\b(?!\s+with\b)|already (?:done|implemented|fixed|in place|on main)|no changes? (?:are |is )?(?:needed|required)", re.I)),
           ("a tool program is missing", re.compile(r"no module named|command not found|is not recognized|not installed|missing (?:tool|program|command)|\bENOENT\b", re.I)),
           ("needs live data, GitHub, server logs or a browser", re.compile(r"server logs?|\bGitHub\b|\bgh\b|browser|network|internet|live (?:data|site|server|reading)", re.I)),
           ("a test or a build failed", re.compile(r"\btests?\b|\bbuild\b|assert", re.I)))
# a text that also names a failure or a missing tool is no statement of nothing to change: in doubt the task goes on to Claude
FAILED_TOO = re.compile(r"\bfail|\berrors?\b|\bbroken\b|\bcrash|\bmissing\b|\bnot (?:found|installed|recognized|available)\b|no module named|\bENOENT\b|\bcannot\b|\bcan't\b|\bcould not\b|\bunable\b|\bbut\b|\bhowever\b", re.I)

def public_line(status, kind, why=""):
    """#6272, pure: the RESULT line that goes to GitHub for a run that pushed nothing: chosen by parse's kind from a fixed list, never a word of Codex's, a figure or a path."""
    if status == "limit" or kind == "stopped": return "RESULT: LIMIT plan limit"
    if kind == "nochange": return "RESULT: FAILED " + NOTHING
    said = next((w for w, rx in REASONS if rx.search(why) and not (w == NOTHING and FAILED_TOO.search(why))), "") if kind == "reported" and status == "failed" else ""
    word = said or {"question": "question", "refused": "push check"}.get(status) or {"timeout": "timed out", "no_host": "tool host missing", "missing_result": "no RESULT line",
                                                                             "exit": "Codex ended early", "kept": "Codex ended early", "factory": "stopped by a factory check"}.get(kind, "Codex reported FAILED")
    return "RESULT: FAILED " + word

def next_step(status, kind, mode, by_hand, until=None, claude_now=False):
    """Pure (#6755): who goes on with a task whose run pushed nothing, and when. A fix run and a sampled start (claude_now) go to Claude at
    once, whatever ended them: the hour of a limit message then only holds back Codex."""
    if kind == "nochange": return "the orchestrator, today: close it with proof, or write what is missing"
    asked = "; the question is in the run record on the server" if status == "question" else ""
    hour = f"{israel_time.fmt(until)} Israel time" if until else ""
    if mode == "fix" or (claude_now and not by_hand):
        who = "a Claude lane takes over this PR, now" if mode == "fix" else "a Claude worker, now"
        return who + (f"; no Codex run before {hour} (the hour in the limit message)" if hour else "") + asked
    if hour: return f"the runner, after {hour} (the hour in the limit message)"
    if status == "limit": return f"the runner, in about {P.BLOCK_MIN['limit']} min"
    if kind == "stopped": return "the runner, when the Codex plan has room again"
    if by_hand: return "whoever started this run by hand, now"
    return "a Claude worker, at the next runner pass" + asked

def note_limit(env, res):
    """#6755: a limit message that names an hour: no Codex run of any kind (worker, review, test, one call) starts before it."""
    if res["kind"] == "limit" and res.get("until"):
        P.note_block("codex", "local", "limit", res["why"], Path(env.runs).parent, until=res["until"], named=True)

def tell(env, n, line, nxt, model, effort):
    """The ONE comment of a run that pushed nothing: fixed words, through the scrub."""
    body = scrub.scrub_all(f"{line}. Next: {nxt}. (Codex run: model {model}, effort {effort}.)")
    with contextlib.suppress(Refused): _sh(env.sh, ["gh", "issue", "comment", str(n), "--repo", env.repo, "--body", body])

# a run the factory itself had to end wrote no line of its own (provider_run)
ENDED = "RESULT: FAILED Codex run did not end. Next: a Claude worker, at the next runner pass."
TOLD = "(the task was told why)"

class NoChange(Refused):
    """#6755: Codex said DONE and there is nothing to commit."""

def watch(env, cfg, n, run, lim):
    """Run `run()` (the Codex start, blocking) while polling the plan: at max_pct, or with no fresh reading on two polls in a row (#4160),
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
        if pct is not None and pct >= lim["max_pct"]:
            stop.append(("limit", f"stopped: the plan week reached {pct:g}% (a task stops at {lim['max_pct']}%)"))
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
def prepare(sh, main, n, mode, repo, who="Codex"):
    """The factory's own worktree for lane/<n> -> (path, the open PR number or None)."""
    br, wt = f"lane/{n}", Path(main).parent / f"wt-{who.lower()}-{n}"
    _sh(sh, ["git", "fetch", "-q", "origin"], main)
    prs = json.loads(_sh(sh, ["gh", "pr", "list", "--repo", repo, "--head", br, "--state", "open", "--json", "number"], main) or "[]")
    pr = prs[0]["number"] if prs else None
    if mode == "run" and pr: raise Refused(f"PR #{pr} is already open for this task: use `fix`")
    if mode == "fix" and not pr: raise Refused("no open PR for this task: use `run`")
    on_origin = f"refs/heads/{br}" in _sh(sh, ["git", "ls-remote", "--heads", "origin", br], main)
    base = f"origin/{br}" if on_origin else "origin/main"
    if sh(["git", "rev-parse", "-q", "--verify", f"refs/heads/{br}"], cwd=main)[0] == 0:
        own = _sh(sh, ["git", "log", "--format=%B%x00", f"{base}..{br}"], main)
        if any(f"{who} run:" not in m for m in own.split("\0") if m.strip()):
            raise Refused(f"the local branch {br} holds commits that are not pushed and not {who}'s: not touched")
    if wt.exists(): _sh(sh, ["git", "worktree", "remove", "--force", wt], main)      # ours and disposable: the task folder keeps a failed run's work
    _sh(sh, ["git", "worktree", "add", "-q", "-B", br, wt, base], main)
    gitid.set_email(wt, sh)
    return wt, pr

def closing(changed, n, reading=False):
    """A game change needs a live proof before its issue closes (#1343): Refs, else Fixes. reading (#6755): points Codex could not read stay, so the merge closes nothing."""
    if reading: return f"Refs #{n}\n\nLIVE-PROOF: the task's live-reading points are not done by this run; they stay with the role that can read."
    import projects
    reg = projects.load()
    game = any(reg["project"][projects.project_for_path(f, reg, warn=lambda m: None)[0]].get("kind") == "game" for f in changed)
    return f"{'Refs' if game else 'Fixes'} #{n}"

def deliver(sh, wt, n, repo, title, changed, model, effort, values, pr, out_dir, onto_main=False, save=False, who="Codex", reading=False):
    """Commit, check, push (never forced), open the PR (run) -> the PR url or number.
    #4669 onto_main: the work was made on an older base: put it on the current main first (a rebase; a branch already pushed gets main merged
    instead, so no pushed commit is rewritten); a conflict refuses and leaves nothing half done.
    #5061 save: unfinished work of a run the week limit ended: the same checks, then a DRAFT PR (the next worker goes on from it); with a PR open
    already, a separate branch lane/<n>-saved, so half work never lands on a PR under review."""
    br = f"lane/{n}"
    _sh(sh, [*NO_HOOKS, "add", "-A"], wt)
    if sh(["git", "diff", "--cached", "--quiet"], cwd=wt)[0] == 0: raise NoChange(f"{who} reported DONE but changed nothing")
    msg = Path(out_dir) / "commit.txt"
    msg.write_text(f"{title} (#{n})\n\n{who} run: model {model}, effort {effort}.\n" + ("Unfinished: the run was ended at the plan limit.\n" if save else ""), encoding="utf-8")
    _sh(sh, [*NO_HOOKS, "commit", "-q", "-F", msg], wt)
    if onto_main:
        step = ["merge", "--no-edit", "origin/main"] if pr else ["rebase", "origin/main"]
        if sh([*NO_HOOKS, *step], cwd=wt)[0] != 0:
            sh([*NO_HOOKS, step[0], "--abort"], cwd=wt)
            raise Refused("main changed since the workspace was made and the work conflicts with it: nothing pushed")
    B.push_checks(sh, wt, values)
    if save and pr:
        _sh(sh, [*NO_HOOKS, "push", "-q", "origin", f"HEAD:refs/heads/{br}-saved"], wt)
        return f"branch {br}-saved"
    _sh(sh, [*NO_HOOKS, "push", "-q", "origin", br], wt)
    if pr: return f"#{pr}"
    how = "by hand on the owner's word" if who == "Codex" else "by the provider router"
    body = Path(out_dir) / "pr.md"      # no word of Codex's goes to GitHub: it could carry what the push checks cannot see
    body.write_text(f"{who} run (model {model}, effort {effort}), started {how}. The diff is the description.\n\n"
                    + (f"Unfinished: the run was ended at the plan limit; the next worker goes on from here.\n\nRefs #{n}\n" if save else f"{closing(changed, n, reading)}\n"), encoding="utf-8")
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
        self.runs, self.private, self.owner_sessions = R.RUNS / "codex", scrub.HOME, None
        self.gh_hosts = Path(os.environ["APPDATA"]) / "GitHub CLI" / "hosts.yml" if os.environ.get("APPDATA") else None
        if self.system.linux: self.gh_hosts = Path(os.environ.get("GH_CONFIG_DIR") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gh") / "hosts.yml"
        self.say = lambda t: print(t, flush=True)
        p = (R.CFG.get("providers") or {}).get("codex") or {}
        self.limits = {**(R.CFG.get("codex_limits") or {}), **{k: p[v] or 1000 for k, v in (("start_pct", "stop_pct"), ("max_pct", "limit_pct")) if v in p}}      # 0 = no line, as in providers.over()
        on = p.get("enabled") is True and p.get("local") is True
        self.roles = {r for r in P.ROLES if on and r in p.get("roles", P.ROLES) and P.routed(R.CFG, r)}      # #6174: the steps the owner's row takes off "claude" (router, or Codex itself, #6177)
        self.standing = p.get("enabled") is True and p.get("local") is True and P.routed(R.CFG, "worker")      # the owner's row: router, or Codex itself (#6177)
    def plan(self, cfg): return plan_now(cfg, self.system, self.owner_sessions)
    def sh(self, cmd, cwd=None): return self.R.run(cmd, cwd=str(cwd or self.main), timeout=600, env={"PYTHONUTF8": "1"})
    def merged_hold(self, n):
        """#6583: '' or why issue n's merged PR holds a new build (runner.after_hold, the lanes' own rule)."""
        body = json.loads(_sh(self.sh, ["gh", "issue", "view", n, "--repo", self.repo, "--json", "body"])).get("body")
        return self.R.after_hold(int(n), body=body)
    def stat(self, n, event, **fields): self.R.stat(n, "codex", event, **fields)
    def points(self, pr):
        text = self.R.head_fix_points(pr)
        return text or "\n".join(f"Failing CI check {name}:\n{tail}" for name, tail in self.R.failing_check_points(pr))
    def tester_points(self, n):
        """#4156: the tester's `TEST: FAIL` on the head of the PR, as the red text of a fix (as for Claude); '' when none."""
        info = self.R.resume_lookup(n) or {}
        return self.R.tester.fail_red(info["test"]) if info.get("test") and self.R.tester.parse_result(info["test"])[0] == "fail" else ""
    def ci_going(self, n, pr):
        """#6272: True while the fix would come from a failed check whose CI log cannot be read yet. A review FIX and a tester FAIL do not wait."""
        review = self.R.head_fix_points(pr)
        if review and not self.R.precheck.only_ci_failed(self.R.remote.verdict_from([review])[0]): return False
        if self.tester_points(n): return False
        try: return self.R.ci_run_going(pr)
        except pr_rest.ChecksUnread: return False      # the fix run itself says the checks cannot be read (#5949)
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
    manifest = {r: hashlib.sha256((Path(wt) / r).read_bytes()).hexdigest() for r in files if BOX.plain(wt, r)}
    made = set(generated(wt, manifest))
    out_dir = env.runs / f"{n}-handback-{time.strftime('%m%d-%H%M%S')}"; out_dir.mkdir(parents=True, exist_ok=True)
    try:
        L.kill_all(cfg, env.system)
        changed = _copy_back(env, ws, wt, manifest, made, files)
        url = deliver(env.sh, wt, n, env.repo, title, changed, model, effort, known_secrets(env, cfg), pr, out_dir, onto_main=True)
    except Refused as e:
        env.say(f"RESULT: FAILED {e}"); return 1
    handoff_after_delivery(env, n)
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
    gh = [env.gh_hosts] if env.gh_hosts else []
    token = env.sh(["gh", "auth", "token"], cwd=env.main)
    return BOX.known_secrets(auth if rc == 0 else "", env.private, [env.main / ".env", *gh], token[1] if token[0] == 0 else "")

def issue_of(env, n):
    d = json.loads(_sh(env.sh, ["gh", "issue", "view", n, "--repo", env.repo, "--json", "title,state,labels"]))
    if str(d.get("state")).upper() != "OPEN": raise Refused(f"issue #{n} is not open")
    return d["title"], [x["name"] for x in d.get("labels") or []]

def _hand_file(runs, n):
    return Path(runs) / f"hand-{n}.json"


def _hand_events(env, n):
    # Keep one line per issue event so ghcache can paginate even on pages
    # with no hand events. @json emits compact NDJSON on older gh versions.
    out = _sh(env.sh, ["gh", "api", "--paginate", "--jq", ".[] | @json",
                       f"repos/{env.repo}/issues/{n}/events?per_page=100"])
    events = (json.loads(line) for line in out.splitlines() if line.strip())
    return sorted((e for e in events if (e.get("label") or {}).get("name") == NL.HAND
                   and e.get("event") in ("labeled", "unlabeled")), key=lambda e: e["id"])


def claim_hand(env, n, pr=None):
    """Keep live Codex work out of lanes and bind the claim to its label event."""
    import atomic_io

    _, labels = issue_of(env, n)
    path = _hand_file(env.runs, n)
    add = not NL.no_lane(labels)
    claim = _read_hand(path) if NL.HAND in labels else {}
    if add:
        events = _hand_events(env, n)
        baseline = events[-1]["id"] if events else 0
    claim.update(pid=os.getpid(), started=time.time(), pr=pr)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(path, json.dumps(claim))
    if not add:
        return
    _sh(env.sh, ["gh", "issue", "edit", n, "--repo", env.repo, "--add-label", NL.HAND])
    try:
        emitted = [e for e in _hand_events(env, n) if e["id"] > baseline]
        if len(emitted) == 1 and emitted[0]["event"] == "labeled":
            event = emitted[0]
            actor = event.get("actor") or {}
            if actor.get("type") == "Bot" and actor.get("id"):
                claim.update(actor=actor["id"], event=event["id"])
                atomic_io.write_text(path, json.dumps(claim))
                return
        env.say(f"Codex #{n}: no unique App hand event confirmed")
    except (Refused, OSError, ValueError) as e:
        env.say(f"Codex #{n}: could not confirm the hand event: {e}")


def _read_hand(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def active_hands(runs, alive):
    return {int(path.stem.split("-")[1]) for path in Path(runs).glob("hand-*.json")
            if (pid := _read_hand(path).get("pid")) and alive(pid)}


def adopt_hand(env, n):
    """A `hand` with no recorded event (set by the runner for this Codex start, or by a start from before the claim) is still Codex's own when the App set it
    on a task with an approved Codex run or an extra slot. A person's `hand` and a park (`blocked`) stay."""
    import provider_run

    path = _hand_file(env.runs, n)
    claim = _read_hand(path)
    if "actor" in claim or not (approved(env, n) or provider_run.is_extra(n, Path(env.runs).parent)):
        return
    data = json.loads(_sh(env.sh, ["gh", "issue", "view", n, "--repo", env.repo, "--json", "labels"]))
    labels = {x["name"] for x in data.get("labels") or []}
    if NL.HAND not in labels or NL.held(labels):
        return
    events = _hand_events(env, n)
    latest = events[-1] if events else {}
    actor = latest.get("actor") or {}
    if latest.get("event") == "labeled" and actor.get("type") == "Bot" and actor.get("id"):
        import atomic_io

        claim.update(actor=actor["id"], event=latest["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(path, json.dumps(claim))


def release_hand(env, n, *, keep_record=False):
    """Remove only our claim. A subsequent unlabel/relabel belongs to somebody else."""
    path = _hand_file(env.runs, n)
    claim = _read_hand(path)
    if "actor" in claim:
        events = _hand_events(env, n)
        latest = events[-1] if events else {}
        if latest.get("event") == "labeled" and (latest.get("actor") or {}).get("id") == claim["actor"]:
            owned = latest["id"] == claim["event"] if "event" in claim else (
                sum(e["id"] > claim["after"] for e in events) == 1)
        else:
            owned = False
        if not latest or ("event" in claim and latest["id"] < claim["event"]):
            raise Refused("the Codex hand label event is not visible yet")
        if owned:
            _sh(env.sh, ["gh", "issue", "edit", n, "--repo", env.repo, "--remove-label", NL.HAND])
    if not keep_record:
        path.unlink(missing_ok=True)


def handoff_after_delivery(env, n):
    try:
        # The normal lane owns the next PR step. Keep the Codex auto-fix
        # pass from racing it after the hand claim is released.
        adopt_hand(env, n)
        if "actor" in _read_hand(_hand_file(env.runs, n)):
            note_handed(env, n)
        release_hand(env, n)
    except (Refused, OSError, ValueError) as e:
        env.say(f"Codex #{n}: hand label cleanup will retry: {e}")


def handoff_failed_fix(env, n, handoff):
    """Use the existing fix fallback with label provenance when this run recorded it."""
    try:
        adopt_hand(env, n)
        release_hand(env, n, keep_record=True)
        if not handoff(n, remove_hand=False):
            return False
        _hand_file(env.runs, n).unlink(missing_ok=True)
        return True
    except (Refused, OSError, ValueError):
        return False


def reconcile_hands(env, cache, alive):
    """Retry missed handoffs for a dead worker whose lane PR exists or merged, and release once an open `hand` task from before the claim record."""
    import world_map as WM

    for i in cache.get("open") or []:
        n = i["number"]
        # No claim record = from before it. No Codex run is going: the caller holds the one-at-a-time lock.
        if not NL.is_hand_work(i.get("labels")) or _read_hand(_hand_file(env.runs, n)).get("pid") or not approved(env, n):
            continue
        # Its PR may be older than the cache's PR list: ask by branch.
        try:
            prs = json.loads(_sh(env.sh, ["gh", "pr", "list", "--repo", env.repo, "--head", f"lane/{n}", "--state", "all", "--json", "state,isDraft"]))
        except (Refused, ValueError):
            continue
        if any(p.get("state") in ("OPEN", "MERGED") and not p.get("isDraft") for p in prs):
            handoff_after_delivery(env, n)
    for pr in cache.get("prs") or []:
        if pr.get("state") not in ("OPEN", "MERGED") or pr.get("isDraft"):
            continue
        match = re.fullmatch(r"lane/(\d+)", pr.get("headRefName") or "")
        if not match:
            continue
        n = int(match[1])
        claim = _read_hand(_hand_file(env.runs, n))
        if not claim.get("pid") or alive(claim["pid"]):
            continue
        if claim.get("pr") == pr["number"] or WM._ep(pr.get("createdAt")) >= int(claim["started"]):
            handoff_after_delivery(env, n)


STANDING = "standing order #5061"      # the router's start: allowed only while the owner's switch [role_routing] worker is off "claude"

def save_unfinished(env, cfg, n, title, model, effort, wt, pr, task, manifest, made, out_dir, files):
    """#5061: the plan limit ended the run: what it wrote goes to a draft PR / saved branch, through the same push checks -> where it is, '' = nothing saved."""
    try:
        L.kill_all(cfg, env.system)
        changed = _copy_back(env, task, wt, manifest, made, files)
        return deliver(env.sh, wt, n, env.repo, title, changed, model, effort, known_secrets(env, cfg), pr, out_dir, save=True) if changed else ""
    except (Refused, OSError) as e:
        env.say(f"the unfinished work was not saved to a branch: {e}"); return ""

def may_start(env, cfg, n, mode, model):
    """Every check before a run, the same for a worker, a review, a test (#6174) and one model call (#6180) -> (the plan percent now, the limits). Refuses with the reason."""
    L.need_host(cfg, env.system)      # #5997: before the ping, which is a model call too
    held = P.blocked(P.state(Path(env.runs).parent), "codex", "local", "", time.time())      # #6755: before the ping too
    if held and held.get("named"): raise Refused(f"the Codex plan limit holds until {israel_time.fmt(held['until'])} (named in the limit message): refused")
    lim = limits(env)
    before, read_at = plan_now(cfg, env.system, env.owner_sessions)
    now = time.time()
    if before is None or (now - read_at) / 60 > lim["max_age_min"]:      # #4613: refresh once before refusing for age
        before, read_at = ping(env, cfg, n, model, before, read_at, now)
    why = check_plan(mode, before, read_at, time.time(), lim)
    if why: raise Refused(why)
    if why := env.busy(): raise Refused(f"the PC is busy ({why if isinstance(why, str) else 'memory or CPU'}): try later")
    bad = [name for name, ok, _ in L.checks(cfg, env.system) if not ok]
    if bad: raise Refused("the Codex user check fails: " + ", ".join(bad))
    return before, lim

def run_task(env, cfg, n, mode, model, effort, quote, minutes=60):
    """-> 0 done (PR pushed, review started), 1 anything else. The last line printed is the RESULT line."""
    env.running = False
    try: return _run(env, cfg, n, mode, model, effort, quote, minutes)
    except Exception:      # #6755: a factory step broke after Codex started: the task still says so
        if env.running:
            import provider_run
            tell(env, n, public_line("failed", "factory"), next_step("failed", "factory", mode, quote not in ("", STANDING), claude_now=provider_run.claude_next(n, Path(env.runs).parent)), model, effort)
            env.say(TOLD)      # provider_run writes no second line when the process then dies
        raise

def _run(env, cfg, n, mode, model, effort, quote, minutes):
    import owner_task, provider_run
    title, _ = issue_of(env, n)
    if mode == "run" and (held := env.merged_hold(n)): raise Refused(held)      # #6583: no new build on a task whose PR is merged, also not by hand
    first = mode == "run" or not approved(env, n)      # a fix of an already approved task needs no new owner words (#4152)
    if first:
        why = "" if quote == STANDING and getattr(env, "standing", False) else owner_task.refuse(title, "" if quote == STANDING else quote, {"via": "chat"}, env.owner_id)
        if why: raise Refused(f"not the owner's start: {why}")
    before, lim = may_start(env, cfg, n, mode, model)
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
    if mode == "fix" and not conflict and env.ci_going(n, pr): raise Refused("the CI run of the failed check is still going: its log cannot be read yet")      # #6272
    claim_hand(env, n, pr)
    text = _sh(env.sh, [sys.executable, env.main / "tools" / "runner" / "view.py", "issue", n])
    stamp = time.strftime("%m%d-%H%M%S")
    thread, old = load_session(env, cfg, n) if mode == "fix" else (None, None)
    task, out_dir = old or Path(cfg["work"]) / "ws" / f"t{n}-{stamp}", env.runs / f"{n}-{stamp}"      # a resume works in the same folder path
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [f for f in _sh(env.sh, ["git", "ls-files", "-z"], wt).split("\0") if f.strip()]
    if mode == "fix": start_fix_mark(env, n)      # #6272: from here on, ending with nothing pushed hands the PR to Claude
    clear_folder(task, env.system, files, env.say)
    manifest = hand_in(wt, task, files)      # the updated branch files
    task.parent.mkdir(parents=True, exist_ok=True)
    _base_file(task).write_text(_sh(env.sh, ["git", "rev-parse", "HEAD"], wt).strip(), encoding="utf-8")      # #4669
    made = set(generated(wt, manifest))
    reading = provider_run.reading_points(text.split("\n--- ", 1)[0])      # #6755: the body only, no comment
    ask = prompt(n, text, points, reading=reading)
    (out_dir / "prompt.txt").write_text(ask, encoding="utf-8")
    if first: record_approval(env, n, quote, model, effort)
    if mode == "fix": start_fix_mark(env, n)      # again: a new approval clears the mark
    env.say(f"Codex #{n}: starting. Plan week used before: {pct_text(before)}")
    def go(resume):
        argv = exec_argv(cfg, task, model, effort, resume=resume)
        try: return watch(env, cfg, n, lambda: L.launch(cfg, env.system, *L.codex_cmd(cfg, argv), cwd=task, stdin=ask, timeout=minutes * 60), lim)      # #4149: the Codex user's own Python is first on PATH
        finally: L.settle(cfg, env.system, task)
    session, stopped, kept = "new session", None, ""
    env.running = True
    if thread:
        session = "resumed session"
        (rc, out, err, late), stopped = go(thread)
        res = parse(out, err, rc, late)
        # #4158: only a session that never started (no thread.started) is gone; one that started and then crashed is a failed run, not run twice
        if stopped is None and res["kind"] == "exit" and not res["started"]:
            try: clear_folder(task, env.system, files, env.say)
            except Refused as e:
                kept = str(e)
                env.say(f"Codex #{n}: the session {thread} could not be resumed and its folder stays: no new session")
            else:
                manifest = hand_in(wt, task, files); made = set(generated(wt, manifest))
                session = "new session (resume failed)"
                env.say(f"Codex #{n}: the session {thread} could not be resumed: starting a new session")
                thread = None
    worker_timing = {}
    if not thread:
        started_at = time.monotonic()
        (rc, out, err, late), stopped = go(None)
        elapsed = time.monotonic() - started_at
        res = parse(out, err, rc, late)
        if mode == "run" and stopped is None and res["status"] == "ok":
            worker_timing["worker_elapsed_s"] = elapsed
    env.say(f"Codex #{n}: {session}")
    (out_dir / "events.jsonl").write_text(out, encoding="utf-8"); (out_dir / "stderr.txt").write_text(err, encoding="utf-8")
    if res["thread"]: save_session(env, n, res["thread"], task)
    if stopped is not None:      # #4152/#4160: at max_pct, or with no fresh reading, a run in progress is stopped; whatever it wrote is not used, nothing is pushed
        res = {**res, "status": stopped[0], "kind": "stopped", "why": stopped[1]}
    if kept: res = {**res, "status": "failed", "kind": "kept", "why": f"old folder: {kept}"}
    use = run_facts.codex_lines(worker_lines(cfg, env.system, f"*{res['thread']}.jsonl") if res["thread"] else [])
    tokens = {k: use[k] for k in run_facts.TOK if use[k] is not None}
    if any(res["tokens"].values()): tokens = res["tokens"]  # per invocation, including a resumed turn
    after = use["week_pct"]
    env.stat(n, "fix_done" if mode == "fix" else "worker_done", harness="codex", model=model, effort=effort, where="pc", session=session,      # Codex's own plan, not Claude's
             plan_week_before=before, plan_week_after=after, plan_5h_before=None, plan_5h_after=use["five_h_pct"], **tokens, **worker_timing)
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
            url = deliver(env.sh, wt, n, env.repo, title, changed, model, effort, values, pr, out_dir, reading=bool(reading))
            if mode == "fix": note_round(env, n); fix_file(env, n).unlink(missing_ok=True)      # #6272: the new head is on the PR branch
        except NoChange as e: status, why, res = "refused", str(e), {**res, "kind": "nochange"}
        except Refused as e: status, why = "refused", str(e)
    if status == "failed" and res["kind"] == "reported" and public_line(status, "reported", why) == public_line(status, "nochange"):
        res, why = {**res, "kind": "nochange"}, f"{NOTHING}: {why}"
    elif res["kind"] != "nochange" and why.lower().startswith(NOTHING): why = "Codex: " + why      # these first words are the factory's: provider_run parks on them
    note_limit(env, res)
    saved = save_unfinished(env, cfg, n, title, model, effort, wt, pr, task, manifest, made, out_dir, files) if status == "limit" else ""
    (out_dir / "result.json").write_text(json.dumps({"status": status, "why": why, "pr": url, "usage": usage, "session": session, "final": res["final"]}), encoding="utf-8")
    if status == "ok":
        handoff_after_delivery(env, n)
        shutil.rmtree(task, ignore_errors=True)
        rc, review = env.sh([sys.executable, str(env.main / "tools" / "runner" / "runner.py"), str(n), "--cloud-review"])
        said = f"review: {review.strip().splitlines()[-1] if review.strip() else 'no answer'}" if rc == 0 else f"review NOT started (exit {rc})"
        line = f"RESULT: DONE {url}"
    else:
        said = (f"unfinished work saved: {saved}" if saved else "nothing pushed") + f"; Codex's files stay in {task}, the run record in {out_dir}"
        line = {"limit": "RESULT: LIMIT", "question": "QUESTION:"}.get(status, "RESULT: FAILED") + f" {why}"
    env.say(usage); env.say(said)
    env.running = False
    # the public comment is fixed text: no word of Codex's, no usage figure, no local path (#3709)
    if status == "ok":
        with contextlib.suppress(Refused):
            _sh(env.sh, ["gh", "issue", "comment", str(n), "--repo", env.repo, "--body", f"{line}\nCodex run: model {model}, effort {effort}."])
    else:
        if res["kind"] == "nochange":      # #6755: a decision, not another run
            if mode == "fix": note_handed(env, n, NOTHING)
            with contextlib.suppress(Refused):
                _sh(env.sh, ["gh", "issue", "edit", str(n), "--repo", env.repo, "--add-label", "blocked", "--add-label", "needs-orchestrator", "--remove-label", "ready-for-agent"])
                # the claim is forgotten once the task is parked: `hand` stays, so neither reconcile_hands nor auto_resume starts another run
                if mode == "fix": _hand_file(env.runs, n).unlink(missing_ok=True)
        tell(env, n, public_line(status, res["kind"], why), next_step(status, res["kind"], mode, quote not in ("", STANDING), res.get("until") if status == "limit" else None, provider_run.claude_next(n, Path(env.runs).parent)), model, effort)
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
