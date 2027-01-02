"""#3647: the verdict of a cloud review that is NOT in the lane flow (a hand `runner.py --cloud-review`, the watchdog's review_gap_tick, or a lane review
whose wait ended before its comment came) is written to review_log too, so merge_ok / merge.py see the head as reviewed and no second review is paid for.
How: every such start writes a row to RUNS/hand_reviews.jsonl (PR, head, model, effort, when). `settle` reads the PR's comments and, for each start,
logs the first TRUSTED `VERDICT:` comment made after that start (any time later: a late comment counts) with the start's model + effort.
#5927: a start with no verdict after review_claim.TTL_S is dead: the stuck ladder shows its PR (`dead`), and settle_pending looks once more and then stops reading it.
Only a start this runner noted counts; a comment with no such start, from an untrusted author, older than the start or naming another head never does.
Plain functions; never raise on I/O."""
import hashlib, json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
import repos, review_claim, review_log, trust
from reviewed_head import reviewed_head
from runner_review import stuck_line

_KINDS = {"PASS-NOTES": "notes", "PASS": "pass", "PURPLE": "purple", "FIX": "fix"}

def _file(runs=None): return Path(runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / "hand_reviews.jsonl"

def iso(now=None, plus=0):
    """ISO UTC second of `now` (default: the clock) + `plus` seconds, the same text GitHub's createdAt compares as."""
    return datetime.fromtimestamp((time.time() if now is None else now) + plus, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _epoch(s):
    try: return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError): return 0

_ROWS = {}  # path -> (file version, parsed rows)


def _rows(runs=None):
    path = _file(runs)
    try:
        stat = path.stat()
        version = stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size
        kept = _ROWS.get(path)
        if kept and kept[0] == version:
            return kept[1]
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        _ROWS.pop(path, None)
        return []
    out = []
    for line in lines:
        try: row = json.loads(line)
        except ValueError: continue
        if isinstance(row, dict): out.append(row)
    _ROWS[path] = version, out
    return out


def _append(row, runs=None):
    try:
        f = _file(runs); f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as h: h.write(json.dumps(row) + "\n")
        return True
    except (OSError, ValueError, TypeError): return False

def note(pr, head, n, model, effort, how, since=None, runs=None, arm="", scope="", scope_reason="", repo=""):
    """A cloud review was started by this runner (how = hand | gap | lane) for `head` of PR `pr` with model + effort. since = ISO UTC start (default now).
    No head or model = nothing to log later (False). Never raises."""
    if not head or not model or not effort: return False
    since = since or iso()
    repo = repo or repos.pr_repo()
    return _append({**({"repo": repo} if scope or repo != repos.INFRA else {}), "id": f"{pr}:{head}:{since}:{how}", "pr": int(pr), "head": head, "n": n, "model": model, "effort": effort, "how": how, "since": since, **({"arm": arm} if arm else {}),
                    **({"scope": scope, "scope_reason": scope_reason} if scope else {})}, runs)      # #5615: arm = the trial half, for the review_log row

def _here(start):
    """#6801: is this start's PR in the repo this thread reads now? (no `repo` in the row = the factory's)"""
    return (start.get("repo") or repos.INFRA) == repos.pr_repo()

def pending(runs=None):
    """The noted starts whose verdict is not logged yet."""
    rs = _rows(runs)
    done = {r.get("done") for r in rs if r.get("done")}
    return [dict(r) for r in rs if r.get("id") and r["id"] not in done]

def _too_old(st, now=None): return (time.time() if now is None else now) - _epoch(st.get("since")) >= review_claim.TTL_S

def live(runs=None, now=None):
    """#5927: {(pr, head)} of the starts still inside the review timeout with no verdict logged."""
    return {(s["pr"], s["head"]) for s in pending(runs) if not _too_old(s, now)}

def dead(runs=None, now=None):
    """#5927: {(pr, head)} whose started review gave no verdict within the timeout and has no newer start still running."""
    rs = _rows(runs)
    done = {r["done"]: r for r in rs if r.get("done")}
    old = {(r["pr"], r["head"]) for r in rs if r.get("id") and (done[r["id"]].get("expired") if r["id"] in done else _too_old(r, now))}
    return old - live(runs, now)

def _verdict_kind(line):
    m = re.match(r"VERDICT:\s*(PASS-NOTES|PASS|PURPLE|FIX)\b", (line or "").strip())
    return _KINDS[m.group(1)] if m else ""

def _already_logged(st, runs):
    """The lane flow logged a real verdict for this head after the start: no second row. A `none` row (the wait ended without a verdict) does not count."""
    t = _epoch(st["since"])
    return any(r.get("pr") == st["pr"] and r.get("head") == st["head"] and r.get("kind") in ("review", "rereview") and r.get("ts", 0) >= t
               and r.get("verdict") in review_log.COVERED + ("fix",) for r in review_log.rows(runs))

def settle(pr, comments, head_now="", runs=None):
    """PR `pr`'s comments (gh JSON: author, createdAt, body) + its current head -> the number of review_log rows written for the starts noted for it."""
    import remote
    mine = [s for s in pending(runs) if s["pr"] == int(pr) and _here(s)]
    if not mine: return 0
    used = {r.get("comment") for r in _rows(runs) if r.get("done") and r.get("pr") == int(pr) and r.get("comment")}
    trusted = [c for c in trust.only(comments) if c.get("createdAt")]
    wrote = 0
    for st in mine:
        if _already_logged(st, runs):
            _append({"done": st["id"], "pr": st["pr"], "logged": False}, runs); continue
        for c in sorted(trusted, key=lambda c: c["createdAt"]):
            key = c["createdAt"] + ":" + hashlib.sha1((c.get("body") or "").encode("utf-8")).hexdigest()[:12]
            if c["createdAt"] < st["since"] or key in used: continue
            line = remote.verdict_from([c.get("body") or ""])[0]
            kind = _verdict_kind(line)
            if not kind: continue
            named = reviewed_head(c.get("body"))
            if named is not None:
                if not named or not st["head"].lower().startswith(named): continue        # it names another (or only an earlier) head
            elif head_now and head_now != st["head"]: continue                           # the head moved since the start: not this head's review
            import small_review
            scope = small_review.reported(st, c.get("body"))
            if not review_log.record(st["pr"], st["head"], st["model"], st["effort"], "review", kind, runs,
                                     task=st.get("n"), arm=st.get("arm", ""), narrow=scope.get("scope") == "delta",
                                     scope=scope.get("scope", ""), scope_reason=scope.get("scope_reason", ""), repo=scope.get("repo", "") if scope.get("scope") else ""):      # #6801 notes the repo of every game start; in review_log it marks a scoped review only
                continue
            used.add(key); wrote += 1
            _append({"done": st["id"], "pr": st["pr"], "logged": True, "comment": key}, runs)
            break
    return wrote

def settle_blocked(pr, comments, runs=None):
    """#6546: a hand / gap start whose reviewer posted `RESULT: STUCK review of PR #<pr>` (on the issue or the PR) has ended: it is closed like a dead one and
    its claim is freed, so the next review is not refused for TTL_S. -> starts closed."""
    closed = 0
    for st in pending(runs):
        if st["pr"] != int(pr) or not _here(st) or st.get("how") not in ("hand", "gap"): continue
        if not any((c.get("createdAt") or "") >= st["since"] and re.search(rf"review of PR #{int(pr)}\b", stuck_line(c.get("body"))) for c in trust.only(comments)): continue
        _append({"done": st["id"], "pr": st["pr"], "logged": False, "expired": "the reviewer is stuck"}, runs)
        review_claim.release_head(runs or _file().parent, pr, st["head"], st["how"])
        closed += 1
    return closed

def settle_pending(read, runs=None, now=None, issue_read=None):
    """#4720: settle only the PRs that have a pending start, each from its own small read `read(pr) -> (comments, head)` (None = unreadable, skipped).
    No whole PR-list read is needed, so a slow list read can never keep a finished hand review out of review_log. #5927: a start past the timeout that this last read did not settle is closed. -> rows written. Never raises."""
    wrote = 0
    for repo, pr in sorted({(s.get("repo") or repos.INFRA, s["pr"]) for s in pending(runs)}):      # #6801: the same number in two repos = two PRs
        try:
            with repos.in_repo(repo):
                got = read(pr)
                if not got: continue
                wrote += settle(pr, got[0] or [], head_now=got[1] or "", runs=runs)
                notes = list(got[0] or [])
                for n in {s.get("n") for s in pending(runs) if s["pr"] == pr and _here(s) and s.get("how") in ("hand", "gap")}:      # #6546: the STUCK post goes to the issue
                    if issue_read and n: notes += issue_read(n) or []
                settle_blocked(pr, notes, runs)
                for st in pending(runs):
                    if st["pr"] == pr and _here(st) and _too_old(st, now): _append({"done": st["id"], "pr": pr, "logged": False, "expired": "no verdict within the review timeout"}, runs)
        except Exception: continue
    return wrote
