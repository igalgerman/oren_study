"""#4343 the ONE action log of the task-hygiene parts: `.runs/groom_log.jsonl`, one JSON line per automatic close, fold, rewrite, split, hold or label change.
log_action(kind, issue, source, why, undo) -> id ("" when it could not be written; never raises). The daily owner summary (hygiene_summary.py) is built from this file.
undo = a dict with everything a reversal needs (old body, old labels, closed members, hold lines, children filed ...). Numbers and plain words only: no play data, no kid's name.
read(since_epoch=0, path=None) -> list of entries, oldest first. Privacy: why and undo pass scrub.scrub before they are written."""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

KINDS = ("close", "fold", "rewrite", "split", "hold", "label")
NAME = "groom_log.jsonl"

def _path(path=None):
    if path: return Path(path)
    R = sys.modules.get("runner")      # #5283: file.py must not load the runner just to find the run folder
    return (R.RUNS if R else Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")) / NAME

def _clean(v):
    import scrub
    if isinstance(v, str): return scrub.scrub(v)
    if isinstance(v, dict): return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return v

def log_action(kind, issue, source, why, undo=None, now=None, path=None, owner_task=False, title=""):
    """owner_task: the issue is the owner's own (the summary lists those apart and never groups them). title: what the task is (the summary names a task by it)."""
    try:
        if kind not in KINDS: raise ValueError(f"unknown kind {kind!r}; one of {', '.join(KINDS)}")
        now = time.time() if now is None else now
        p = _path(path); p.parent.mkdir(parents=True, exist_ok=True)
        rid = f"{int(now)}-{int(issue)}-{kind}"
        line = {"id": rid, "ts": now, "kind": kind, "issue": int(issue), "source": str(source), "why": _clean(str(why))[:300],
                "undo": _clean(undo or {}), "owner_task": bool(owner_task), "title": _clean(str(title or ""))[:120]}
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return rid
    except ValueError: raise
    except Exception: return ""

def read(since_epoch=0, path=None):
    out = []
    try:
        for l in _path(path).read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("ts", 0) >= since_epoch: out.append(d)
    except OSError: pass
    return out

def mark(d, now=None, path=None):
    """One marker line (no `kind`), e.g. {"undone": id, "issue": n} or {"immune": n}: kept in the same file, ignored by the summary's action list. Never raises."""
    try:
        p = _path(path); p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f: f.write(json.dumps({**d, "ts": time.time() if now is None else now}, ensure_ascii=False) + "\n")
        return True
    except Exception: return False

def immune(path=None):
    """The set of issue numbers an undo made immune (#4343 section 4.9: the groomer never acts on them again without new evidence)."""
    return {int(d["immune"]) for d in read(0, path) if isinstance(d.get("immune"), int)}
