"""#2660: a PR whose `name-check` (kidname workflow, #791/#2131) is red gets a comment and a fresh-branch redo by itself, within the hour.
The redo = a cloud session that makes a NEW branch from main with ONE clean commit (the diff of the old PR, replayed without the real name),
opens a new PR and closes the old one with a link to it. Pure decide(); tick() reads PRs through gh and starts the redo through `start`.
Privacy (#786/#791): the comment, the branch name and every log line carry only PR/issue numbers, never the name (not even a path or count).
State: .runs/name_redo.json {pr: {at, head}}: one redo per PR; a PR that is itself a redo (branch lane/<n>-redo, body 'Redo of #<pr>') is never redone again."""
import json, re, time
import pr_list
from pathlib import Path

CHECK = "name-check"
REDO_BRANCH = re.compile(r"-redo\d*$")
REDO_BODY = re.compile(r"Redo of #\d+", re.I)
FIELDS = "number,headRefName,body,isDraft,statusCheckRollup"
EVERY_S = 3600 // 2     # the watchdog ticks often; a PR is looked at at least every 30 min -> started within 1 h

def issue_of(p):
    m = re.match(r"^lane/(\d+)", p.get("headRefName") or "") or re.search(r"(?:fix(?:es)?|close[sd]?|resolve[sd]?)\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", p.get("body") or "", re.I)
    return int(m[1]) if m else None

def is_red(p):
    """True when the name-check is completed with a failure (pending / green / absent = False)."""
    for c in p.get("statusCheckRollup") or []:
        if (c.get("name") or c.get("context")) == CHECK and (c.get("conclusion") or c.get("state") or "").upper() in ("FAILURE", "ERROR", "TIMED_OUT", "STARTUP_FAILURE"):
            return True
    return False

def is_redo(p):
    return bool(REDO_BRANCH.search(p.get("headRefName") or "") or REDO_BODY.search(p.get("body") or ""))

def decide(prs, state):
    """-> [PR numbers] to redo: red name-check, not itself a redo, not redone yet (state)."""
    return [p["number"] for p in prs if is_red(p) and not is_redo(p) and str(p["number"]) not in state]

def comment_text(pr, branch):
    return (f"Runner (#2660): the name-check of this PR is red. A cloud session now makes a fresh branch `{branch}` from main with one clean commit "
            f"and opens a new PR; this PR will be closed with a link to it. Nothing to do here.")

def redo_branch(p):
    n = issue_of(p)
    return f"lane/{n}-redo" if n else f"lane/pr{p['number']}-redo"

def redo_prompt(p, branch):
    n = p["number"]
    return (f"Redo of PR #{n} (#2660). Its name-check is red: some commit of its branch holds the kid's real name. Do NOT read, print or quote the name anywhere "
            f"(no comment, commit message, branch name or log). Steps: 1) `git fetch origin main pull/{n}/head`; 2) `git checkout -b {branch} origin/main`; "
            f"3) apply the PR's final diff as ONE commit (`git diff origin/main...FETCH_HEAD | git apply`, then `git add -A`), message 'Redo of #{n}'; if the final diff itself holds the name, remove it; "
            f"4) run `python3 tools/name_guard.py origin/main..HEAD` until it passes and lists no place (a place in an already pushed commit is listed without failing: then start again on a new branch name); rebuild with `python3 build_talents.py` in oren2/ when the PR touched the game; "   # game-tree-ok (#2660): prompt text for a cloud session, reads nothing
            f"5) push `{branch}`, open a PR to main whose body starts with 'Redo of #{n}' and keeps the old body's `Fixes` lines (never the name); "
            f"6) close PR #{n} with a comment linking the new PR (`gh pr close {n} --comment ...`). Never merge. Post RESULT: DONE <new PR url> on the issue.")

def list_prs(gh):
    return pr_list.read(gh, FIELDS)                                    # #3274: a refused (too large) read retries on the small form; None = unreadable

def still_red(gh, n):
    """#5068: the list may be up to 5 min old (pr_list.reusing); a redo is a paid session, so the ONE PR it is about to redo is read live first. Unreadable = not now (the next pass asks again)."""
    rc, out = gh("pr", "view", str(n), "--json", "statusCheckRollup")
    try: return rc == 0 and is_red(json.loads(out))
    except (ValueError, TypeError, AttributeError): return False

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(gh, start, path, now=None, log=lambda s: None):
    """One pass. start(pr, branch, prompt) -> True when the redo session started. A gh error does nothing; a failed start is tried again next pass.
    Returns the PR numbers started."""
    prs = list_prs(gh)
    if prs is None: return []
    state, done = _load(path), []
    by = {p["number"]: p for p in prs}
    for n in decide(prs, state):
        p = by[n]; br = redo_branch(p)
        if not still_red(gh, n): continue
        if not start(p, br, redo_prompt(p, br)):
            log(f"#2660 PR #{n}: name-check red, redo not started (will retry)")
            continue
        state[str(n)] = {"at": time.time() if now is None else now, "head": br}
        gh("pr", "comment", str(n), "--body", comment_text(n, br))
        log(f"#2660 PR #{n}: name-check red -> redo session started on {br}")
        done.append(n)
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return done
