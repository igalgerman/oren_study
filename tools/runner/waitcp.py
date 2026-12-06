"""#2471: checkpoint for waiting sessions. A session that only waits (idle review, parked question, waiting CI) saves a checkpoint
(what it waits for, the state it needs, its model) and ends; an event (PR verdict, CI result, owner answer) starts it again at the right
step with the same model, so it burns nothing while it waits. Pure + one small file per issue (.runs/<n>/wait_checkpoint.json).
A lost or broken checkpoint is rebuilt from the issue / PR by the caller's `rebuild(n)`; if that fails too, the step is 'review' (safe) and
nothing blocks. Never kills a process: it only says whether a session MAY stop (should_stop); the caller ends its own session.
Out of scope: control sessions (orchestrator, inbox, inspector, executor). Counts only, no message text."""
import json, os, re, time
from pathlib import Path

RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
FILE = "wait_checkpoint.json"
KINDS = ("idle_review", "parked_question", "waiting_ci")
SAFE_STEP = "review"

def save(n, kind, waits_for, state, model, runs=None, now=None):
    """Write the checkpoint of issue n. -> the record."""
    cp = {"kind": kind, "waits_for": waits_for, "state": state or {}, "model": model or "", "at": int(now or time.time())}
    d = Path(runs or RUNS) / str(n); d.mkdir(parents=True, exist_ok=True)
    (d / FILE).write_text(json.dumps(cp), encoding="utf-8")
    return cp

def should_stop(session, checkpoint_saved):
    """Pure: only a session that is waiting, of a named kind, with its checkpoint saved may stop. Anything else is never stopped."""
    if not isinstance(session, dict) or not checkpoint_saved: return False
    return session.get("state") == "waiting" and session.get("kind") in KINDS

def _take(n, runs):
    p = Path(runs or RUNS) / str(n) / FILE
    try: cp = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): cp = None
    try: p.unlink(missing_ok=True)
    except OSError: pass
    return cp if isinstance(cp, dict) and cp.get("kind") in KINDS else None

def step_for(kind, event):
    """Pure: waiting kind + event -> the step to start at."""
    t = (event or {}).get("type")
    if t == "verdict":
        v = str(event.get("verdict") or "").upper()
        if "VERDICT: FIX" in v or "VERDICT: RED" in v: return "fix"
        if "VERDICT: PASS" in v and kind == "idle_review": return "merge"      # a PASS never skips the tester or CI wait of another kind
        return SAFE_STEP
    if t == "ci":
        return "fix" if event.get("result") in ("failure", "failed", "red") else SAFE_STEP
    if t == "owner_answer": return "worker" if kind == "parked_question" else SAFE_STEP
    return SAFE_STEP

def on_event(n, event, runs=None, rebuild=None):
    """An event for issue n: read (once) its checkpoint, else rebuild it from the issue / PR, else the safe default. Never raises.
    -> {step, model, kind, from: checkpoint|rebuilt|default, state}; the model is the checkpoint's, so the reviewer stays the same."""
    cp, src = _take(n, runs), "checkpoint"
    if cp is None:
        try:
            cp, src = rebuild(n) if rebuild else None, "rebuilt"
            if not (isinstance(cp, dict) and cp.get("kind") in KINDS): cp = None
        except Exception: cp = None
    if cp is None: return {"step": SAFE_STEP, "model": "", "kind": "", "from": "default", "state": {}}
    return {"step": step_for(cp["kind"], event), "model": cp.get("model", ""), "kind": cp["kind"], "from": src, "state": cp.get("state") or {}}

def tokens_by_kind(records, since=0):
    """Pure: usage records ({ts, wait: kind, tokens}) -> {kind: tokens} for ts >= since; records without a named kind are not counted."""
    out = {k: 0 for k in KINDS}
    for r in records or []:
        if isinstance(r, dict) and r.get("wait") in out and r.get("ts", 0) >= since and isinstance(r.get("tokens"), (int, float)):
            out[r["wait"]] += int(r["tokens"])
    return out

def line(m):
    return "WAITING tokens (last 24 h): " + ", ".join(f"{k} {m.get(k, 0)}" for k in KINDS)

def windows(events):
    """Pure: stats events -> [(issue, kind, start_ts, end_ts)] from `wait_save` to the next `wait_resume` of the same issue (open window: end = None)."""
    ev = sorted((e for e in events or [] if isinstance(e, dict) and e.get("event") in ("wait_save", "wait_resume") and isinstance(e.get("ts"), (int, float))), key=lambda e: e["ts"])
    open_, out = {}, []
    for e in ev:
        n = e.get("issue")
        if e["event"] == "wait_save" and e.get("wait") in KINDS:
            if n in open_: out.append((n, *open_.pop(n), e["ts"]))
            open_[n] = (e["wait"], e["ts"])
        elif e["event"] == "wait_resume" and n in open_:
            out.append((n, *open_.pop(n), e["ts"]))
    out += [(n, k, t, None) for n, (k, t) in open_.items()]
    return out

def tag_records(records, events):
    """Pure: usage records (role '#n ...', ts, tokens) inside a wait window of issue n get `wait: kind`, so the tokens burned while waiting are counted per kind.
    Records are copied; a record that already has `wait` or lies in no window is returned as it is."""
    win = windows(events)
    out = []
    for r in records or []:
        if not isinstance(r, dict) or r.get("wait"): out.append(r); continue
        m = re.match(r"#(\d+)\b", str(r.get("role") or ""))
        k = next((k for n, k, a, b in win if m and n == int(m.group(1)) and a <= r.get("ts", 0) and (b is None or r.get("ts", 0) <= b)), None)
        out.append({**r, "wait": k} if k else r)
    return out
