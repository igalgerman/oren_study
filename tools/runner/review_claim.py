"""#3494 / #5578 One claim per PR and diff, taken by EVERY review start (runner pass, resume, re-review, watchdog gap review, by hand) before it starts.
The key is the PR's own diff (not the head sha): a head that only moved line numbers or rebuilt files is the same review. `take` answers
'go' (the caller holds the claim and may start), 'held' (another start's review is running: start nothing) or 'pass' (this diff already has a review PASS:
start nothing; the PASS row is carried to the new head). A claim ends when released, when a verdict is logged for it, or after TTL_S.
State: .runs/review_claims/<pr>_<key>.lock = {"who", "at", "local"} (the live claim), <pr>_<key>.json = {"heads": [...]} (heads seen with this diff;
ids and times only). Never raises: any doubt = 'go' (the review runs)."""
import hashlib, json, os, time
from pathlib import Path
import review_cut, review_log

TTL_S = 7200            # a bit over the 5400 s review wait (runner.REVIEW_WAIT_S) plus its start retries

def _dir(runs): return Path(runs) / "review_claims"
def _lock(runs, pr, key): return _dir(runs) / f"{int(pr)}_{key}.lock"
def _read(p):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def diff_key(diff, head):
    """The claim key of a `gh pr diff` text: hunk line numbers, blob ids (kept for binary files) and built files are dropped; changed AND context lines
    count. No readable diff = keyed by the head sha."""
    out = []
    for part in review_cut._drop_built(diff if str(diff or "").startswith("diff --git ") else "").split("\ndiff --git "):
        lines = part.rstrip("\n").split("\n")
        binary = any(l.startswith(("Binary files", "GIT binary patch")) for l in lines)
        out += ["@@" if l.startswith("@@") else l for l in lines if binary or not l.startswith("index ")]
    text = "\n".join(out).replace("diff --git ", "").strip()
    return "d" + hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16] if text else str(head or "")[:40]

def _verdicts(runs, pr, heads):
    return [r for r in review_log.rows(runs) if r.get("pr") == int(pr) and r.get("head") in heads and r.get("kind") in ("review", "rereview")
            and r.get("verdict") in review_log.COVERED + ("fix",)]

def _carry_pass(runs, pr, head, row):
    """The merge gate reads the review log per head: copy the PASS row of the same diff to `head` (same model and effort, never upgraded)."""
    if not head or review_log.last_on_head(pr, head, runs): return
    if review_log.record(pr, head, row.get("model"), row.get("effort"), "review", row.get("verdict"), runs, narrow=bool(row.get("narrow")), level=row.get("level", ""), repo=row.get("repo", ""), task=row.get("task")):
        review_log._mark_carried(pr, head, row.get("head"), runs)

def take(runs, pr, head, diff, who, local=False, now=None):
    """-> ('go' | 'held' | 'pass', key). `local` = the reviewer is a process of this run (it dies with it: the same `who` may then start again)."""
    try:
        key = diff_key(diff, head)
        if not key: return "go", ""
        now = time.time() if now is None else now; _dir(runs).mkdir(parents=True, exist_ok=True)
        book = _dir(runs) / f"{int(pr)}_{key}.json"
        heads = (_read(book) or {}).get("heads", [])
        if head and head not in heads:
            heads = heads + [head]; book.write_text(json.dumps({"heads": heads}), encoding="utf-8")
        done = _verdicts(runs, pr, heads)
        if done and done[-1].get("verdict") in review_log.PASSES:
            _carry_pass(runs, pr, head, done[-1])
            return "pass", key
        p = _lock(runs, pr, key)
        for _ in range(2):
            try:
                fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)       # atomic: of two starters at once, one wins
                with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump({"who": who, "at": now, "local": bool(local)}, f)
                return "go", key
            except FileExistsError:
                c = _read(p)
                if c is None: return "held", key                             # being written by the winner right now
                at = float(c.get("at", now))
                dead = now - at > TTL_S or any(r.get("ts", 0) >= int(at) for r in done) or (c.get("local") and c.get("who") == who)
                if not dead: return "held", key
                p.unlink(missing_ok=True)                                    # ended or dead claim: take it (one more try)
        return "held", key
    except Exception: return "go", ""

def claimed_at(runs, pr, key):
    """#6256: ISO UTC start of the live claim, the time its review's comments count from; '' when unknown."""
    try: return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(_read(_lock(runs, pr, key))["at"])))
    except (TypeError, KeyError, ValueError): return ""

def release(runs, pr, key, who):
    """Free the claim of `who` (its review ended, or nothing started). -> True when `who` held it."""
    try:
        p = _lock(runs, pr, key)
        if not key or (_read(p) or {}).get("who") != who: return False
        p.unlink(missing_ok=True); return True
    except Exception: return False

def release_head(runs, pr, head, who):
    """#6546: free the claim of `who` on the diff that `head` was claimed for (its review ended blocked). -> True when one was freed."""
    freed = False
    for book in _dir(runs).glob(f"{int(pr)}_*.json"):
        if head in (_read(book) or {}).get("heads", []): freed = release(runs, pr, book.stem.split("_", 1)[1], who) or freed
    return freed

def release_mine(runs, who):
    """A run ended: free every claim it still holds. -> how many."""
    n = 0
    try:
        for p in _dir(runs).glob("*.lock"):
            if (_read(p) or {}).get("who") == who: p.unlink(missing_ok=True); n += 1
    except Exception: pass
    return n
