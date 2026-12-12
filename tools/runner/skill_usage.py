"""#1597 skill usage check: which skills did a worker/reviewer session really load, and did a required one go unused or fail to load?
Deterministic, no model call. Two inputs, one row shape (ts, session, role, used, failed, missing; names only):
 - LOCAL session: its transcript lines (assistant `message.content` blocks `tool_use` name=Skill input.skill, answered by a `tool_result`
   with `is_error`) -> row_for(); written by the Stop hook (.claude/hooks/usage_record.py).
 - CLOUD session (its transcript never reaches this machine): the `SKILLS-USED:` / `SKILL-LOAD-FAILED:` lines the prompts make it write in its
   comment -> row_from_comments(); the runner calls note_comments() when it reads that session's RESULT / VERDICT comment. A cloud comment
   with no SKILLS-USED line counts as 'used nothing' (so a required skill is missing).
One row per (session, role): a later row replaces the earlier one (the last Stop of a session wins, no double counting).
Pure: scan(), role_of(), check(). tick() raises ONE alarm per 3 h when a row has a missing skill (watchdog -> alerts).
Usage: python3 skill_usage.py <transcript.jsonl>   (prints the row; exit 1 when a required skill is missing)"""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
DAY = 86400
# role -> skills it MUST have loaded (short names; 'mattpocock-skills:tdd' counts as 'tdd'). Same list as FLOW.md / test_role_skills.py.
REQUIRED = {"worker": ["tdd", "pr"], "worker-bug": ["diagnosing-bugs", "tdd", "pr"], "worker-review": [], "reviewer": ["code-review"], "reviewer-light": []}
# first-prompt markers (the runner prompts); a light review (docs-only, #1478) says "Skip the code-review skill"
MARKERS = (("reviewer", "fresh, read-only reviewer"), ("worker", "unattended worker for GitHub issue"))

def short(name):
    """'mattpocock-skills:tdd' and the project copy 'mp-tdd' both count as 'tdd'."""
    n = str(name or "").split(":")[-1].strip().lower()
    return n[3:] if n.startswith("mp-") else n

def role_of(first_prompt):
    """pure: first prompt -> 'worker' | 'worker-bug' | 'worker-review' (read-only review issue: no skill needed) | 'reviewer' | 'reviewer-light'
    | '' (anything else is not checked)."""
    p = first_prompt or ""
    for role, m in MARKERS:
        if m in p[:600]:
            if role == "reviewer" and "Skip the code-review skill" in p: return "reviewer-light"
            if role == "worker" and "This is a read-only review issue" in p: return "worker-review"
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

MARK = r"^[\s>*_`#-]*"   # #2830: a bullet, quote, bold or backtick before the label still counts
USED = re.compile(MARK + r"SKILLS-USED[\s*_`]*:[\s*_`]*(.*)$", re.M)
FAILED = re.compile(MARK + r"SKILL-LOAD-FAILED[\s*_`]*:[\s*_`]*(.*)$", re.M)

def nobr(m): return re.sub(r"\([^)]*\)", " ", m)   # drop bracket remarks

def row_from_comments(role, bodies, session="", now=None):
    """pure (#1597, cloud): the session's own comment bodies -> the record line. SKILLS-USED lines = used (a name also on a
    SKILL-LOAD-FAILED line is failed, not used); no SKILLS-USED line = nothing used. None when the role is not checked."""
    if role not in REQUIRED: return None
    text = "\n".join(str(b or "") for b in bodies)
    # #2830: only skill names count; a remark on the line (in brackets or plain words) is not a skill
    known = {x for v in REQUIRED.values() for x in v}
    raw = lambda rx: {n for m in rx.findall(text) for x in re.split(r"[,\s]+", nobr(m)) if x.strip("`.;")
                      for n in [short(x.strip("`.;"))] if n in known}
    # #1724: compare the names as written (without the plugin prefix): the plugin name failing and its project copy mp-<name> loading is the
    # accepted fallback, so a failure only cancels a use of the SAME name
    # #1939: a failed PLUGIN name (with a 'plugin:' prefix) is the accepted fallback case: it never cancels a use (workers write short names)
    pre = {x.strip("`.;").split(":")[-1].lower() for m in FAILED.findall(text) for x in re.split(r"[,\s]+", nobr(m)) if ":" in x.strip("`.;")}
    f_raw, u_raw = raw(FAILED) - pre, raw(USED)
    failed = sorted({short(x) for x in f_raw | pre}); used = sorted({short(x) for x in u_raw - f_raw})
    return {"ts": int(now or time.time()), "session": str(session)[:40], "role": role, "used": used, "failed": failed,
            "missing": check(role, used), "src": "comment"}

def record(line, runs=None):
    """append the row; a row of the same (session, role) is replaced (one row per session, the last one wins)."""
    if not line: return None
    runs = Path(runs or RUNS); runs.mkdir(parents=True, exist_ok=True); f = runs / "skill_usage.jsonl"
    keep = []
    try:
        for l in f.read_text(encoding="utf-8").splitlines():
            try: r = json.loads(l)
            except ValueError: continue
            if not (line.get("session") and r.get("session") == line["session"] and r.get("role") == line["role"]): keep.append(r)
    except OSError: pass
    keep.append(line)
    f.write_text("".join(json.dumps(r) + "\n" for r in keep), encoding="utf-8")
    return line

def note_comments(task_or_role, bodies, session, runs=None, now=None):
    """runner hook (cloud): task prompt (or a role name) + the session's comment bodies -> record the row. Never raises."""
    try:
        role = task_or_role if task_or_role in REQUIRED else role_of(task_or_role)
        return record(row_from_comments(role, bodies, session, now), runs)
    except Exception: return None

def alarm_text(lines, now=None, since=DAY):
    """pure: rows of the last `since` seconds -> ONE alarm line naming roles, skills and counts (no issue text), or ''."""
    now = now or time.time(); n, miss = 0, {}
    for r in lines:
        if now - r.get("ts", 0) > since or not r.get("missing"): continue
        n += 1
        for s in r["missing"]: miss[(r.get("role"), s)] = miss.get((r.get("role"), s), 0) + 1
    if not miss: return ""
    return f"ALARM (skills): {n} session(s) ended without a required skill: " + ", ".join(f"{role} without {s} x{c}" for (role, s), c in sorted(miss.items()))

def load_state(p):
    """#2566: .runs/skill_usage_state.json ({alarm_at}); {} when missing or torn."""
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(alarm=None, now=None, runs=None, log=print):
    """watchdog hook: at most one alarm per 3 h. Never raises."""
    now = now or time.time(); runs = Path(runs or RUNS)
    try:
        try: lines = [json.loads(l) for l in (runs / "skill_usage.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        except OSError: lines = []
        txt = alarm_text(lines, now)
        st_p = runs / "skill_usage_state.json"
        st = load_state(st_p)
        if txt and now - st.get("alarm_at", 0) >= 3 * 3600:
            st["alarm_at"] = now; (alarm or (lambda r, s, t: print(t)))("SKILL-USAGE", "", txt)
            runs.mkdir(parents=True, exist_ok=True); st_p.write_text(json.dumps(st), encoding="utf-8")
        return txt
    except Exception as e: log(f"skill usage: {e!r}"); return ""

if __name__ == "__main__":
    r = row_for(read_rows(sys.argv[1]) if len(sys.argv) > 1 else [], "cli")
    print(json.dumps(r)); sys.exit(1 if r and r["missing"] else 0)
