"""#3494 One review start per PR head. The review log (#4356, review_cut.skip_head) skips a head that already HAS a verdict; two starters that reach the same head
before that verdict is logged (the process() review and the watchdog gap review, a minute apart) both ran. The first starter takes a claim here (key = PR + head sha),
the second sees it and starts nothing. Same owner asking again = still its own; a claim older than TTL_S (the review timeout) is dead; release() frees it
when the review ended with no verdict. State: .runs/review_claims/<pr>_<sha>.json = {"who", "at"} (ids and times only). Never raises: any doubt = claimed (the review runs)."""
import json, os, time
from pathlib import Path

TTL_S = 5400            # a bit over the 3600 s review wait plus its start retries

def _file(runs, pr, sha): return Path(runs) / "review_claims" / f"{int(pr)}_{str(sha)[:40]}.json"

def claim(runs, pr, sha, who, now=None):
    """-> True when `who` may start the review of this head (first, again, or the old claim is dead), False when another starter holds a live claim."""
    try:
        if not sha: return True
        now = time.time() if now is None else now; p = _file(runs, pr, sha); p.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)       # atomic: of two starters at once, one wins
                with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump({"who": who, "at": now}, f)
                return True
            except FileExistsError:
                try: c = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError): return False                   # being written by the winner right now
                if c.get("who") == who: return True
                if now - float(c.get("at", now)) <= TTL_S: return False
                p.unlink(missing_ok=True)                                    # dead claim: take it (one more try)
        return False
    except Exception: return True

def release(runs, pr, sha, who):
    """The review of this head ended with no verdict: free the claim so the next start may review it. -> True when `who` held it."""
    try:
        p = _file(runs, pr, sha)
        if json.loads(p.read_text(encoding="utf-8")).get("who") != who: return False
        p.unlink(missing_ok=True); return True
    except Exception: return False
