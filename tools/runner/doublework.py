"""#843: one session per issue. Pure rules + the log that feeds the dashboard line `double work: N (24 h)`.
The runner pass never starts a second worker on an issue that already has fresh work (a branch with a commit in the last 2 h,
or a live cloud session), and two open PRs for one issue keep one (review PASS, else the older) and draft the other."""
import json, re, time

FRESH_H = 2

def is_issue_branch(name, n):
    return name == f"lane/{n}" or name.startswith(f"claude/github-issue-{n}-")

def fresh_branch(branches, n, now, epoch, hours=FRESH_H):
    """Pure: branches = [(name, iso commit date)] -> the name of an issue-n branch with a commit in the last `hours` h, else ''."""
    for name, iso in branches:
        t = epoch(iso or "")
        if is_issue_branch(name, n) and t > 0 and now - t <= hours * 3600: return name
    return ""

LIVE_MIN = 20   # #2751: a cloud session with no comment for this long is stale (never hold an issue for hours)
REFUSED = ("Runner: cloud start refused", "Runner: cloud start network error")

CANARY = "Canary run"   # #3523: the canary's own trigger comment is not a sign of life of a worker

def live_session(comments, now, current_run, state_from, epoch, hours=LIVE_MIN / 60, merged=False):
    """Pure: the issue comments (gh JSON) -> True when this run has no RESULT/QUESTION line yet, the start was not refused
    (#2751: the refusal comment ends the run) and its newest comment is younger than `hours` h (default 20 min: older = stale).
    #3523: merged=True (a PR of this run merged) ends the run even with no RESULT line; a "Canary run" comment never counts as life."""
    if merged: return False
    cur = current_run(comments)
    if not cur or not (cur[0].get("body") or "").startswith("Runner: started ("): return False
    if state_from([c.get("body", "") for c in cur], None)["state"] != "working": return False
    if any((c.get("body") or "").startswith(REFUSED) or ((c.get("body") or "").startswith("Runner:") and "back in the queue" in (c.get("body") or "")) for c in cur): return False   # #2833: a requeue comment ends the run too
    t = max((epoch(c.get("createdAt", "")) for c in cur if not (c.get("body") or "").startswith(CANARY)), default=0)
    return t > 0 and now - t <= hours * 3600

def skip_fresh(chosen, probe):
    """Pure: probe(n) -> why text or '' (fresh branch / live session). -> (issues to start, [(n, why)] skipped)."""
    keep, skipped = [], []
    for c in chosen:
        why = probe(c["number"])
        if why: skipped.append((c["number"], why))
        else: keep.append(c)
    return keep, skipped

def ready_orders(issues):
    """Pure (#5597): [(n, body)] of the ready owner orders (label names): they keep the files they name, also one marked as waiting for a file (#5830, auto_wait)."""
    import auto_wait
    return [(i["number"], i.get("body") or "") for i in issues if "owner-order" in i["labels"] and "in-progress" not in i["labels"]
            and (("ready-for-agent" in i["labels"] and "blocked" not in i["labels"]) or auto_wait.file_marked(i))]

def keep_one(prs):
    """Pure: the open PRs of ONE issue [{number, createdAt, verdict}] (verdict = the head's VERDICT line or '') -> (keep, [drop]).
    Keep the one with a review PASS, else the oldest. Never closes anything: the caller drafts the rest."""
    if len(prs) < 2: return (prs[0] if prs else None), []
    ok = [p for p in prs if (p.get("verdict") or "").startswith("VERDICT: PASS")]
    pool = ok or prs
    keep = min(pool, key=lambda p: (p.get("createdAt", ""), p.get("number", 0)))
    return keep, [p for p in prs if p is not keep]

CLOSE_WORDS = r"(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)"   # #2594: the ONE closing-keyword regex (remote.fixes adds refs on top)

def closed_issues(body, repo):
    """Pure: the issues a PR body closes: Closes/Fixes/Resolves #n (any case, also `Fixes: #n`) or the full ref `repo#n` (not Refs)."""
    return [int(x) for x in re.findall(rf"\b{CLOSE_WORDS}\s*:?\s+(?:#|{re.escape(repo)}#)(\d+)", body or "", re.I)]

def log_double(runs, n, what, ts=None):
    """Append one record to .runs/doublework.jsonl (what: 'skipped start' | 'drafted PR')."""
    try:
        runs.mkdir(parents=True, exist_ok=True)
        with open(runs / "doublework.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(ts or time.time()), "issue": n, "what": what}) + "\n")
    except OSError: pass

def count_24h(runs, now=None):
    """Double-work events of the last 24 h (the dashboard number)."""
    now = now or time.time()
    try: lines = (runs / "doublework.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return 0
    n = 0
    for l in lines:
        try: n += json.loads(l).get("ts", 0) > now - 86400
        except ValueError: pass
    return n

def draft_comment(n, keep, why):
    return (f"Runner (#{n}): two open PRs for this issue. Keeping #{keep} ({why}); this one is marked as draft. "
            f"Nothing is closed: the code stays here until the kept PR is merged.")

# #2881: two issues that build the same change must not run at once.
PATH_RE = r"(?<![\w/.])((?:[\w.-]+/)+[\w.-]+\.(?:js|mjs|ts|tsx|css|html|py|md|json|jsonl|toml|sh|cmd|ps1|sql|svg|txt|yml|yaml))\b"

ROOT_MD = r"(?<![\w/.-])[A-Z]+\.md\b"      # CLAUDE.md, FLOW.md: read on a Files line only

def files_of(text):
    """Pure: the file paths an issue text names (dir/file.ext). #5068 (g4): the groomer's guessed Files line is not read here: a guess never makes a task wait.
    #5758: the author's own `Files:` line decides (a path only mentioned elsewhere, 'as X does', locks nothing); with no such line, every path in the text counts."""
    import churn
    body = churn.strip_guess(text)
    own = "\n".join(l for l in body.splitlines() if churn.FILES_ANY.match(l))
    return set(re.findall(PATH_RE, own)) | set(re.findall(ROOT_MD, own)) or set(re.findall(PATH_RE, body))

SAME_FILE = "names the same file"      # #5047: the words that tell a same-file refusal from a live session

def red_p0(labels):
    """#5576: the fix of a red main = labels P0 AND main-red (names or REST label dicts). It skips the same-file wait."""
    return {"P0", "main-red"} <= {l.get("name") if isinstance(l, dict) else l for l in labels or ()}

# #5758: files many tasks touch in different places. SHARED (lists, config, docs, the CI file, the script template) never make a task wait: a conflict there is a small one the resolve step fixes.
# SLOTS: the big files hold this many tasks at once (24 Dec: 20 ready tasks named runner.py and ran one by one while 17 lanes stood empty). Every other file: one task.
SHARED = re.compile(r"^(docs/.+\.md|tools/owner_scripts/(registry\.json|TEMPLATE\.py)|tools/runner/config\.toml|\.github/workflows/tests\.yml)$")
SLOTS = {"tools/runner/runner.py": 3, "tools/runner/watchdog.py": 3}

def overlap_why(n, body, others, what="is in progress and", one=False):
    """Pure: others = [(number, body)] of in-progress items. -> why issue n must wait ('' = no overlap): one of them names the same file or the same
    `rule` words (the Acceptance title is not compared, only named files). The caller does not start n now, so only one runs (#5268: no Blocked by line).
    #5758: a SHARED file never counts; a SLOTS file is taken when that many different issues name it. one=True: every file has one place (a waiting owner order keeps its files)."""
    mine = {f for f in files_of(body) if not SHARED.match(f)}
    if not mine: return ""
    users = {}
    for m, b in others:
        if m == n: continue
        for f in sorted(mine & files_of(b)):
            users.setdefault(f, set()).add(m)
            if len(users[f]) >= (1 if one else SLOTS.get(f, 1)): return f"#{m} {what} {SAME_FILE} {f}"
    return ""
