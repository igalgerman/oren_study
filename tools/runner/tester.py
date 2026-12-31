"""#618: test levels and the Tester role (FLOW.md, Reviewer + Tester sections).

The reviewer ends its comment with `TEST: T0|T1|T2|T3` (missing = T2). After a review PASS, T2+ gets a cloud Tester session
`test-<n>` (Sonnet; Opus for T3) that first writes 3-5 scenarios from the Acceptance list alone (#5906), then plays them, the changed flows
+ the regression tour on the PR's local preview (#6163: oren2/ci/local_preview.js in its own session) and posts `TEST: PASS` or `TEST: FAIL <repro>` on the PR. FAIL goes back to the worker like a RED review (#303 loop).
After deploy the scripted tour (oren2/ci/tour.js) runs on production; a fail -> the commit status `deploy-tour`, and the watchdog
(deploy_watch.py, #815) opens a P0 bug in INFRA (tour_fail_actions)."""
import json, os, re, subprocess, sys, time, uuid
from contextlib import contextmanager
from pathlib import Path

import atomic_io
import hygiene_flags, remote, trust, utf8run

UNDO_TITLE = "Live tour failed after deploy"    # #3501: the title of the post-deploy tour's bug issue; with the express label and TESTER_MARK it marks the automatic undo (budget_zero.is_undo)
TESTER_MARK = "<!-- found-by: tester -->"   # #618: in every bug the tester / the post-deploy tour opens (dashboard count)

def tour_fail_actions(repro, sha, merge_title, prev, game=True):
    """Post-deploy tour failed on production -> the P0 bug issue to open. undo (an express revert of that change,
    the /undo of .claude/commands/undo.md through the normal flow) only when the tour passed on the previous deploy
    (prev = 'pass') AND that merge changed a game file (game; #1541: a tooling-only merge shipped nothing, a revert cannot fix the site); otherwise the bug was there before, a revert would not fix it. (#815: moved from oren2/ci/deploy_ci.py.)"""
    undo = prev == "pass" and bool(game)
    title = f"{UNDO_TITLE} {sha[:7]}"
    body = (f"The post-deploy regression tour (oren2/ci/tour.js) failed on https://oren-game.pages.dev after deploy {sha[:7]} ({merge_title}).\n\n"
            f"Repro: {repro}\n\n")
    if undo:
        body += ("The tour passed on the previous deploy, so that change is undone (/undo):\n\n## Acceptance\n"
                 f"- [ ] `git revert --no-edit {sha}` on a lane branch, PR to main with `Fixes` this issue, normal tests -> merge -> deploy\n"
                 "- [ ] reopen the issue of that change with a comment linking this one\n\nOut of scope: fixing the bug itself (the reopened issue does that).\n")
    elif not game:
        body += (f"{sha[:7]} changed no game file (or its files could not be read), so it is NOT undone: a revert cannot fix the live site. "
                 "Orchestrator: check which build is live and fix forward.\n")
    else:
        body += "The tour also failed (or did not run) on the previous deploy, so no undo: fix forward.\n"
    labels = ["P0", "bug"] + (["express", "ready-for-agent", "pack"] if undo else [])
    return {"title": title, "body": body + "\n" + TESTER_MARK, "labels": labels, "undo": undo}

LEVELS = ("T0", "T1", "T2", "T3")
DEFAULT = "T2"
HEAD_MOVED = ("tester refused: head moved", "PR head moved while waiting for the tester")      # #6748: the runner reviews the new head; no blocked task
LEVEL = re.compile(r"^\s*TEST:\s*(T\d)\s*$", re.M | re.I)
RESULT = re.compile(r"^\s*TEST:\s*(PASS|FAIL)\b.*", re.M)

TOUR = ("the daily path: 3 missions (open each, play one to the end)",
        "voice on a question + help -> read (both are heard)",
        "the music/sound button (music off, stays off on the next screen, back on)",
        "a story with questions (open, answer one)",
        "the parent panel live update (kid progress shows up on the parent panel without a reload)",
        "a parent message reaching the kid",
        "the time limit and +minutes (play ends at the limit; +minutes from the parent lets the kid go on)")
FIT = ("no duplicate or competing buttons", "one main action per screen", "the same back / sound / help controls as the other screens",
       "consistent voice and Hebrew nikud", "no conflict with an open PR on the same screen")

def parse_level(text):
    """The reviewer's last `TEST: Tn` line -> T0..T3; none or an unknown level -> T2."""
    hits = [h.upper() for h in LEVEL.findall(text or "")]
    return hits[-1] if hits and hits[-1] in LEVELS else DEFAULT

# #746: a PR that touches sync, speech or the home redraw is always T3 (two devices at once), whatever the reviewer wrote.
# The one list: files (the save server) and patterns on the changed lines (the game code in oren2/*.js, index.html).
# #1482: only the shared code itself counts (the sync events and calls, the DEFINITIONS of say/sayNext/sayOne/hush, the home redraw).
# Ordinary uses did match before: `O.sayNow=...` sets what a question says (every mission has it) and `hush()` is called on every
# screen change, so nearly every game PR was raised to T3 (two browsers, Opus). A mission that only sets its own sentence is T1/T2.
T3_FILES = re.compile(r"(^|/)cf/functions/api/save/")
T3_CODE = re.compile(r"emit\(\s*['\"]synced['\"]|on\(\s*['\"]synced['\"]|\bfamPull\b|\bfamNow\b|\bmergeIn\b|"
                     r"\bfunction\s+(say|sayNext|sayOne|hush)\b|\b(?:const|let|var)\s+(say|sayNext|sayOne|hush)\s*=|"
                     r"\bO\.quiet\s*\(\s*home\b|\bfunction\s+home\b")

def touches_t3(diff):
    """Pure: a unified diff (`gh pr diff`) -> True when a file in T3_FILES changes or an added/removed line matches T3_CODE.
    The built copy oren2/cf/public/index.html is skipped (same lines as oren2/index.html)."""
    path = ""
    for ln in (diff or "").splitlines():
        if ln.startswith("diff --git"):
            path = ln.split(" b/", 1)[-1]
            if T3_FILES.search(path): return True
        elif ln[:1] in "+-" and ln[:3] not in ("+++", "---") and not path.startswith("oren2/cf/public/") and T3_CODE.search(ln): return True
    return False

def raise_level(level, diff):
    """The reviewer's level, raised to T3 when the diff touches sync/speech/home-redraw code."""
    return "T3" if touches_t3(diff) else level

GAME_PATHS = ("oren2/", "tools/console/")   # #3642: the owner console is a screen with a UI: a reviewer TEST: T2/T3 on it keeps its tester, never lowered to T0

def touches_game(diff):
    """#1478: Pure: True when the PR's unified diff changes a file under oren2/ (the game). A pack-only PR (tools, docs, workflows) has no game to play."""
    return any(ln.startswith("diff --git") and ln.split(" b/", 1)[-1].startswith(GAME_PATHS) for ln in (diff or "").splitlines())

def lower_level(level, diff):
    """#1478: the tester runs only when the PR changes oren2/: a readable diff with no oren2/ file is T0 (CI only), whatever the reviewer wrote.
    An unreadable or empty diff keeps the level."""
    return level if "diff --git" not in (diff or "") or touches_game(diff) else "T0"

def effective_level(review, diff):
    """The one rule for the level a PR is tested at (#746, #1478): the reviewer's `TEST: Tn` raised to T3 by sync/speech/home-redraw code in the diff, then
    lowered to T0 when a readable diff changes no oren2/ file. Used by gate() (the runner) and by merge_rules (the merge workflow, #862)."""
    return lower_level(raise_level(parse_level(review), diff), diff)

def needs_test(level): return level not in ("T0", "T1")   # #2481: T1 (one screen, no shared code) goes to CI only; T2 and T3 keep the tester
def model_for(level):
    """T1/T2 Sonnet, T3 Opus; effort medium (#714: runner.floors, via with_effort in the runner)."""
    return "opus" if level == "T3" else "sonnet"
def session_name(n): return f"test-{n}"
def preview_url(pr): return "http://localhost:8788"   # #6163: the tester starts it itself (local_preview.js), with a temporary database; nothing of a PR is on Cloudflare

MAIN_URL = "http://localhost:8789"    # #6464: main's preview, beside the PR's
def main_rule(main_start, tasks):
    """#6464: a fault main has too does not fail the PR. The same words for every tester; only how main is started and the open tasks are read differ."""
    return ("\nFAULT ALSO ON MAIN (#6464): a fault that is outside the Acceptance list (points the owner added in the comments count as the list) and also happens on main "
            "does not make a FAIL. This holds for your scenarios, the regression tour and the fit check. "
            f"Prove it: {main_start}, a local preview of current main beside the PR's preview (`PREVIEW READY {MAIN_URL}`), and do the same steps at the same screen size there. "
            "Its scenario line reads `-> pass (fault also on main)`; your report names the main commit and what was seen there, with one line for each such fault: "
            "`MAIN-FAULT: <short name> | main: <commit> | task: <#number of an open task for it, else new> | repro: <steps, screen size> | seen on main: <what you saw>`. "
            "These stay `TEST: FAIL`: a missed Acceptance point (also when main has it too), a fault the PR adds or makes worse, and a fault not shown on main "
            "(main could not be run, or did not show the same symptom). "
            f"Find an open task for it in {tasks}. The factory files or comments the task from your line: do not file it yourself.")

def play(level, url):
    """What a tester does on the preview, the same for every tester (a cloud session, or Codex #6174)."""
    two = ("This is T3: use two browsers at once, the kid on the laptop (1366x768) and the parent on the phone (390x844), "
           "same test family, and play every kid <-> parent step across them. " if level == "T3" else "")
    tour = "".join(f"\n  {i}. {t}" for i, t in enumerate(TOUR, 1))
    return ("Test only there (and on main's preview, only for FAULT ALSO ON MAIN below): never deploy, and never test on the live site or any other address. Voice clips there are one stand-in sound, so judge that a line is asked for and played, not how it is spoken. "
            f"The preview site is {url}. Always open the game as {url}/?auto=1 (#1604: the mark that keeps tester sessions out of the play log numbers). "
            "With Playwright (require('playwright'), chromium.launch()) in a real browser, at desktop 1366x768 AND phone 390x844: "
            "play your scenarios and the changed flows like the kid (6-7, taps, no reading) and like the parent. " + two +
            "Use a throwaway test family code, never a real family. Then the fixed regression tour of the core experience: first the scripted "
            f"part, `node oren2/ci/tour.js {url}` (the same tour runs on production after deploy), then play it yourself:" + tour +   # game-tree-ok (#1378): prompt text for a session that starts in the GAME checkout
            "\nFit check (on the changed screens and the tour): " + "; ".join(FIT))

def prompt(n, pr, level, url, repo=None, head=""):
    repo = repo or remote.repos.pr_repo()          # #792: the PR may be in GAME
    return (f"You are the Tester (#618) for PR #{pr} (issue #{n}) in {repo}, unattended in a cloud session. Change NO files in the repo, "
            f"push nothing. Read CLAUDE.md. Test level {level}. "
            f"Scenarios first (#5906): from the issue (`python3 tools/runner/view.py issue {n}` (trusted authors only)) read only the issue's `## Acceptance` list "
            "(plus Acceptance points the owner added in the issue comments) and write 3-5 scenarios (steps + expected result) to a file in your scratch dir. "
            "At least one scenario is a case the Acceptance list does not name. Until they are written do not open the PR: no diff, PR body, comments, branch or preview. "
            f"Only after that, open the PR: the rest of the issue and the diff (`gh pr diff {pr} --repo {repo}`). Do not drop or soften a scenario because of the code. "
            f"Then start the PR's preview in this session, from the repo folder, as a background command that keeps running: `node oren2/ci/local_preview.js --pr {pr}` "   # game-tree-ok (#1378): prompt text for a session that starts in the GAME checkout
            f"(#6163: the PR's real page and server code with a temporary database of its own; it is ready when it prints `PREVIEW READY {url} <commit>`, and that commit must be the PR's head; a restart begins with an empty database). "
            + play(level, url) + " (list the open PRs with "
            f"`gh pr list --repo {repo}` and look for one on the same screen). Fit issues are FAIL only for wrong behaviour; "
            "polish goes as a note to the rolling 'Polish backlog' issue of the lane. "
            + main_rule(f"`git fetch origin main && git worktree add --detach <scratch dir>/main origin/main`, then from that folder, as a second background command, `node oren2/ci/local_preview.js --port 8789`",   # game-tree-ok (#1378): prompt text for a session that starts in the GAME checkout
                        f"`gh api 'repos/{repo}/issues?state=open&per_page=100&page=1'` (and the next pages)") + " "
            f"Right when you start playing, post a one-line PR comment `STATUS: <what you are testing>` (`gh pr comment {pr} --repo {repo} --body \"STATUS: ...\"`), and another if the runner asks for one: it is how the runner sees you are alive (#1396). "
            f"Post ONE result comment on the PR (`gh pr comment {pr} --repo {repo} --body-file <file>`, file in your scratch dir) with the "
            "screenshots (attach or link them), each scenario with pass or fail (`SCENARIO 1: <steps> -> pass|fail`; wrong behaviour in one is FAIL, except a fault also on main) and, on its own last line, `TEST: PASS` or `TEST: FAIL <exact repro steps>` (no backticks). "
            + (f"Test head {head}. If the preview reports a different commit, stop without posting a TEST line. "
               f"Begin the result comment with `Tested head {head}`. " if head else "")
            + remote.NO_MERGE)

def parse_result(line):
    m = re.match(r"\s*TEST:\s*(PASS|FAIL)\b\s*(.*)$", line or "", re.S)
    return (m.group(1).lower(), m.group(2).strip()) if m else ("none", "")

def result_from(comments):
    """Latest FAIL if present, otherwise latest PASS, with its comment body."""
    passed = ("", "")
    for body in reversed(comments):
        for hit in reversed(list(RESULT.finditer(body or ""))):
            line = hit.group(0).strip()
            if hit.group(1) == "FAIL": return line, body
            if not passed[0]: passed = line, body
    return passed


def pr_snapshot(pr, gh):
    """Read the head and trusted-result inputs together. A failed read cannot authorize a start."""
    try:
        rc, out = gh("pr", "view", str(pr), "--json", "number,state,isDraft,headRefOid,commits,comments")
        data = json.loads(out) if not rc else {}
        if isinstance(data, dict) and data.get("headRefOid") and isinstance(data.get("comments"), list):
            return data
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


def head_time(pj):
    return max((c.get("committedDate", "") for c in pj.get("commits") or []), default="")


def snapshot_status(pj, on_head, compare):
    """One result for starts, waits, resumes and merge gates. An unreadable older FAIL stands."""
    head, committed = pj.get("headRefOid", ""), head_time(pj)
    comments = trust.only(pj.get("comments") or [])
    selected = ("", "")
    for c in reversed(comments):
        body, at = c.get("body", ""), c.get("createdAt", "")
        line, _ = result_from([body])
        kind, _ = parse_result(line)
        if kind == "none" or (kind == "pass" and selected[0]): continue
        same = True if on_head(body, at, committed, head) else compare(body, at, head)
        if kind == "fail" and same is not False:
            selected = line, body
            break
        if same: selected = line, body
    line, body = selected
    return {"state": "done" if line else "working", "line": line, "body": body,
            "comments": [c.get("body", "") for c in comments]}


@contextmanager
def _claim_file(runs, repo, pr):
    # The guard file stays in place so every process locks the same file, even during expiry.
    path = Path(runs) / "tester_claims" / repo.replace("/", "_") / f"{int(pr)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".guard").open("a+b") as guard:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(guard.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(guard.fileno(), fcntl.LOCK_EX)
        yield path


def _read_claim(path):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError: return {}


def claim(runs, repo, pr, read, result, on_head, expected="", ttl=5400, clock=time.time, *, head_unchanged=None):
    """Reserve a tester before starting either provider. Returns (state, snapshot, result, token)."""
    try:
        with _claim_file(runs, repo, pr) as path:
            pj = read()
            if not pj: return "unreadable", {}, {}, ""
            if pj.get("state") != "OPEN" or pj.get("isDraft"): return "not ready", pj, {}, ""
            head = pj["headRefOid"]
            if expected and head != expected and not (head_unchanged and head_unchanged(expected, head)):
                return "head moved", pj, {}, ""
            now = clock()
            previous = _read_claim(path)
            if previous:
                answered = any(
                    result_from([c.get("body", "")])[0]
                    and on_head(c.get("body", ""), c.get("createdAt", ""), previous["since"], previous["head"])
                    for c in trust.only(pj.get("comments") or [])
                )
                if answered or previous["until"] <= now:
                    path.unlink()
                    previous = {}
            st = result(pj)
            if st["line"]: return "answered", pj, st, ""
            if previous: return "running", pj, st, ""
            token = uuid.uuid4().hex
            since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
            atomic_io.write_text(path, json.dumps({"token": token, "head": head, "since": since, "until": now + ttl}))
            return "go", pj, st, token
    except (OSError, ValueError, KeyError):
        return "claim unavailable", {}, {}, ""


def release(runs, repo, pr, token):
    """Only the current holder may release its claim."""
    with _claim_file(runs, repo, pr) as path:
        if _read_claim(path).get("token") == token:
            path.unlink()


def status(pr, run=remote.sh, since=None):
    """The tester's result comment on the PR since this round -> {state: done|working, line, body} (like remote.review_status)."""
    rc, out = remote.rest(run, "pr", "view", pr, "--repo", remote.repos.pr_repo(), "--json", "comments")      # #2438: REST, no GraphQL
    try: comments = [c.get("body", "") for c in trust.only(json.loads(out).get("comments", [])) if not since or c.get("createdAt", "") >= since] if rc == 0 else []
    except ValueError: comments = []
    line, body = result_from(comments)
    return {"state": "done" if line else "working", "line": line, "body": body, "comments": comments}

def fail_red(line, body="", level=""):
    """A `TEST: FAIL <repro>` -> the red text the #303 FIX loop takes (like a reviewer's VERDICT: FIX)."""
    return f"VERDICT: FIX tester{f' ({level})' if level else ''} found: {parse_result(line)[1]}\n\n{(body or '')[-3000:]}"

# ---------------------------------------------------------------- #6464: a fault main has too ends in exactly one open task
MAIN_LINE = re.compile(r"^[ \t]*(?:[-*>][ \t]*)?`?MAIN-FAULT:[ \t]*(.+?)`?[ \t]*$", re.M)
MAIN_FIELD = re.compile(r"\|\s*(main|task|repro|seen on main)\s*:", re.I)
MARKED = "fault also on main"

def main_faults(body):
    """pure: the `MAIN-FAULT:` lines of a tester's comment. A line with no main commit or no repro is not shown on main: not one of them."""
    out = []
    for line in MAIN_LINE.findall(body or ""):
        title, *rest = MAIN_FIELD.split(line)
        f = {k.lower(): v.strip() for k, v in zip(rest[::2], rest[1::2])}
        sha, task = re.match(r"[0-9a-f]{7,40}\b", f.get("main", "")), re.match(r"#(\d+)", f.get("task", ""))
        if title.strip() and sha and f.get("repro"):
            out.append({"title": title.strip()[:100], "main": sha[0], "task": int(task[1]) if task else 0, "repro": f["repro"], "seen": f.get("seen on main", "")})
    return out

def _game_project():
    """-> (the game project's name, the repo its issues are in), from projects.toml."""
    import projects
    reg = projects.load()
    name = next(k for k, v in projects.projects(reg).items() if v.get("kind") == "game")
    return name, projects.issue_repo(name, reg)

def _file_cmd(kind, project, *args): return [sys.executable, str(Path(__file__).resolve().parents[1] / "file.py"), kind, "--project", project, "--wait", *args]

def _cmd(cmd):
    p = utf8run.run(cmd, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def _file_one(pr, f, key, state, run):
    """One fault -> the number of its open task: the one the tester or an earlier PR knows gets a comment, else tools/file.py files one. A failure raises."""
    project, repo = _game_project()
    def file(kind, *args): return run(_file_cmd(kind, project, *args))
    seen = f"Repro: {f['repro']}\nMain commit: {f['main']}\nSeen on main: {f['seen'] or 'the same symptom'}\nPR: #{pr}"
    def comment(n):
        rc, out = file("comment", "--issue", str(n), "--body", f"The tester saw this fault on PR #{pr} too, and main has it.\n\n{seen}")
        if rc: raise OSError(f"comment on #{n}: {out[-200:]}")
        return n
    for n in (f["task"], state["task"].get(key)):
        if not n: continue
        rc, out = run(["gh", "api", f"repos/{repo}/issues/{n}"])
        if rc and "404" not in out: raise OSError(f"issue #{n} could not be read: {out[-200:]}")
        issue = {} if rc else json.loads(out)
        if issue.get("state") == "open" and "pull_request" not in issue: return comment(n)
    body = (f"Problem: a fault on main, found by the tester while it tested PR #{pr}: {f['title']}.\n\nIf never done: the fault stays on main.\n\n{seen}\n\n"
            f"## Acceptance\n- [ ] The repro steps no longer show the fault.\n- [ ] An automatic test fails when the fault is back.\n\n{TESTER_MARK}")
    title = f"Fault also on main: {f['title']}"
    for t in (title, f"{title} (again, PR #{pr})"):
        rc, out = file("issue", "--title", t, "--body", body, "--label", "bug", "--label", "needs-triage")
        new = re.search(r"/issues/(\d+)", out)
        if not rc and new: return int(new[1])
        dup = re.search(r"duplicate of #(\d+) \((\w+)\)", out)
        if not dup: break
        if dup[2] == "OPEN": return comment(int(dup[1]))
    raise OSError(f"file.py filed no task: {out[-200:]}")

def file_main_faults(pr, body, run=None, tell=None, runs=None, sleep=time.sleep, tries=3):
    """File the faults a tester result shows on main, once per PR and fault -> the task numbers. Never raises and never holds the PR: a filing that
    fails is tried again (here, and on the next read of the result), and then the orchestrator gets one line with the repro."""
    faults = main_faults(body)
    if not faults and MARKED not in (body or "").lower(): return []
    run, tell, done = run or _cmd, tell or print, []
    try:
        if runs is None:
            import rundir
            runs = rundir.runs()
        with _claim_file(runs, "main_faults", 0) as path:      # one lock and one file for every PR: two readers cannot both file
            path = path.parent / "state.json"
            state = {"done": {}, "task": {}, "told": [], **_read_claim(path)}
            save = lambda: atomic_io.write_text(path, json.dumps(state))
            def once(mark, text):
                if mark not in state["told"]:
                    tell(" ".join(text.split())); state["told"].append(mark); save()
            if not faults:
                once(f"{pr}:no line", f"PR #{pr}: the tester says a fault is also on main but gave no usable MAIN-FAULT line: read its comment and file the task (#6464)")
            for f in faults:
                key = " ".join(re.findall(r"\w+", f["title"].lower()))
                got = state["done"].setdefault(f"{pr}:{key}", {"task": 0, "named": False})
                for attempt in range(tries):
                    try:
                        if not got["task"]:
                            got["task"] = state["task"][key] = _file_one(pr, f, key, state, run); save()
                        if not got["named"]:      # the PR names the task
                            _name_on_pr(pr, got["task"], f, run); got["named"] = True; save()
                        break
                    except Exception as e:
                        if attempt + 1 < tries: sleep(10); continue
                        what = f"its task is #{got['task']} but the PR was not told" if got["task"] else "no task could be filed"
                        once(f"{pr}:{key}", f"PR #{pr}: fault also on main, {what} ({str(e)[:150]}): {f['title']} | main {f['main']} | repro: {f['repro']} (#6464)")
                if got["task"]: done.append(got["task"])
    except Exception as e:
        tell(" ".join(f"PR #{pr}: faults also on main were not filed ({e!r:.150}): {'; '.join(f['title'] + ' | repro: ' + f['repro'] for f in faults)} (#6464)".split()))
    return done

def _name_on_pr(pr, task, f, run):
    rc, out = run(_file_cmd("comment", _game_project()[0], "--issue", str(pr), "--body", f"Runner: a fault also on main is tracked in #{task}: {f['title']} (#6464)."))
    if rc: raise OSError(f"comment on PR #{pr}: {out[-200:]}")

def gate(review, run_tester, diff="", existing=None, pr=None, tell=None):
    """Pure order after a review PASS: T0 and T1 -> merge; T2+ -> run_tester(level) -> (body, line); PASS -> merge,
    FAIL -> fix (the red text for the #303 loop), no line -> blocked. -> (step, level, text)."""
    level = effective_level(review, diff)   # #746 + #1478: no oren2/ file in the diff -> T0
    if existing and parse_result(existing["line"])[0] == "fail":
        if pr: file_main_faults(pr, existing["body"], tell=tell)      # #6464
        return "fix", level, fail_red(existing["line"], existing["body"], level)
    if not needs_test(level): return ("merge", level, "")
    body, line = (existing["body"], existing["line"]) if existing and existing["line"] else run_tester(level)
    kind, repro = parse_result(line)
    if pr and kind != "none": file_main_faults(pr, body, tell=tell)      # #6464: beside the verdict, never in its way
    if kind == "pass": return ("merge", level, line)
    if kind == "fail": return ("fix", level, fail_red(line, body, level))
    return ("blocked", level, body or "tester gave no TEST line")

HOLD_FROM = 1798329600   # #6245: 27 Dec 2026 02:00 Israel (00:00 UTC), when Cloudflare's daily limit starts again
def hold(pr, now):
    """#6245 (owner): why the tester of PR pr must not start now ('' = it may): from HOLD_FROM nobody plays a Cloudflare preview. preview_url is the site the
    tester would get, so the hold ends by itself when the local preview (PR 6173) is on main. Switch: hygiene flag `tester-hold`."""
    from d1_meter_tick import cf_tests_resume_at
    if cf_tests_resume_at(now=now):      # #6247: 80 percent of the daily requests used, no flag turns this off
        return ("Runner: this PR waits for its test: the factory's Cloudflare tests are stopped, 80 percent of the daily request limit is used. "
                "The test starts by itself after 00:00 UTC (#6247).")
    if now < HOLD_FROM or ".pages.dev" not in preview_url(pr) or not hygiene_flags.on("tester-hold"): return ""
    return ("Runner: this PR waits for its test: tests on Cloudflare previews are paused so the live game does not run out of its daily limit (#6245). "
            "The test starts by itself once the local preview (PR 6173) is on main.")

OWNER = re.compile(r"!\[[^\]]*\]\(|<img\b|\bOwner\b")

def bug_sources(issues):
    """Dashboard (#618): bug issues found by the tester (TESTER_MARK) vs reported by the owner from the live game (a photo or 'Owner')."""
    out = {"tester": 0, "owner": 0}
    for i in issues:
        if "bug" not in [l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []]: continue
        b = i.get("body") or ""
        if TESTER_MARK in b: out["tester"] += 1
        elif OWNER.search(b): out["owner"] += 1
    return out
