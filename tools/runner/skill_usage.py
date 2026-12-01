"""#1597 skill usage check: which skills did a worker/reviewer session really load, and did a required one go unused or fail to load?
Deterministic, no model call. Input: the session's transcript lines (hook transcript) or its cloud events (same dict shape:
assistant `message.content` blocks `tool_use` name=Skill input.skill, answered by a `tool_result` with `is_error`). Output: names only.
Pure: scan(), role_of(), check(). Records: .runs/skill_usage.jsonl (ts, session, role, used, failed, missing), written by the Stop hook
(.claude/hooks/usage_record.py). tick() raises ONE alarm per 3 h when a row has a missing skill (watchdog -> alerts).
Usage: python3 skill_usage.py <transcript.jsonl>   (prints the row; exit 1 when a required skill is missing)"""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
DAY = 86400
# role -> skills it MUST have loaded (short names; 'mattpocock-skills:tdd' counts as 'tdd'). Same list as FLOW.md / test_role_skills.py.
REQUIRED = {"worker": ["tdd", "pr"], "worker-bug": ["diagnosing-bugs", "tdd", "pr"], "reviewer": ["code-review"], "reviewer-light": []}
# first-prompt markers (the runner prompts); a light review (docs-only, #1478) says "Skip the code-review skill"
MARKERS = (("reviewer", "fresh, read-only reviewer"), ("worker", "unattended worker for GitHub issue"))

def short(name): return str(name or "").split(":")[-1].strip().lower()

def role_of(first_prompt):
    """pure: first prompt -> 'worker' | 'worker-bug' | 'reviewer' | 'reviewer-light' | '' (anything else is not checked)."""
    p = first_prompt or ""
    for role, m in MARKERS:
        if m in p[:600]:
            if role == "reviewer" and "Skip the code-review skill" in p: return "reviewer-light"
            if role == "worker" and "This is a BUG" in p: return "worker-bug"
            return role
    return ""

def scan(rows):
    """pure: dict rows -> (used, failed) as sorted short names. A Skill call answered by an error is failed, not used."""
    calls, errs = {}, set()
    for d in rows:
        c = (d.get("message") or {}).get("content") if isinstance(d, dict) else None
        if not isinstance(c, list): continue
        for b in c:
            if not isinstance(b, dict): continue
            if b.get("type") == "tool_use" and b.get("name") == "Skill":
                calls[b.get("id")] = short((b.get("input") or {}).get("skill"))
            elif b.get("type") == "tool_result" and b.get("is_error"): errs.add(b.get("tool_use_id"))
    ok = {n for i, n in calls.items() if i not in errs and n}
    bad = {n for i, n in calls.items() if i in errs and n}
    return sorted(ok), sorted(bad - ok)

def check(role, used):
    """pure: -> required skills that were never loaded (empty = fine)."""
    return [s for s in REQUIRED.get(role, []) if s not in used]

def first_prompt(rows):
    for d in rows:
        if isinstance(d, dict) and d.get("type") == "user":
            c = (d.get("message") or {}).get("content")
            if isinstance(c, str): return c
            if isinstance(c, list):
                t = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                if t.strip(): return t
    return ""

def read_rows(path):
    out = []
    try:
        for l in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try: out.append(json.loads(l))
            except ValueError: continue
    except OSError: pass
    return out

def row_for(rows, session="", now=None):
    """pure: transcript rows -> the record line, or None when the session is not a worker/reviewer."""
    role = role_of(first_prompt(rows))
    if not role: return None
    used, failed = scan(rows)
    return {"ts": int(now or time.time()), "session": str(session)[:40], "role": role, "used": used, "failed": failed, "missing": check(role, used)}

def record(line, runs=None):
    if not line: return None
    runs = Path(runs or RUNS); runs.mkdir(parents=True, exist_ok=True)
    with open(runs / "skill_usage.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(line) + "\n")
    return line

def alarm_text(lines, now=None, since=DAY):
    """pure: rows of the last `since` seconds -> ONE alarm line naming roles, skills and counts (no issue text), or ''."""
    now = now or time.time(); n, miss = 0, {}
    for r in lines:
        if now - r.get("ts", 0) > since or not r.get("missing"): continue
        n += 1
        for s in r["missing"]: miss[(r.get("role"), s)] = miss.get((r.get("role"), s), 0) + 1
    if not miss: return ""
    return f"ALARM (skills): {n} session(s) ended without a required skill: " + ", ".join(f"{role} without {s} x{c}" for (role, s), c in sorted(miss.items()))

def tick(alarm=None, now=None, runs=None, log=print):
    """watchdog hook: at most one alarm per 3 h. Never raises."""
    now = now or time.time(); runs = Path(runs or RUNS)
    try:
        try: lines = [json.loads(l) for l in (runs / "skill_usage.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        except OSError: lines = []
        txt = alarm_text(lines, now)
        st_p = runs / "skill_usage_state.json"
        try: st = json.loads(st_p.read_text(encoding="utf-8"))
        except (OSError, ValueError): st = {}
        if txt and now - st.get("alarm_at", 0) >= 3 * 3600:
            st["alarm_at"] = now; (alarm or (lambda r, s, t: print(t)))("SKILL-USAGE", "", txt)
            runs.mkdir(parents=True, exist_ok=True); st_p.write_text(json.dumps(st), encoding="utf-8")
        return txt
    except Exception as e: log(f"skill usage: {e!r}"); return ""

if __name__ == "__main__":
    r = row_for(read_rows(sys.argv[1]) if len(sys.argv) > 1 else [], "cli")
    print(json.dumps(r)); sys.exit(1 if r and r["missing"] else 0)
