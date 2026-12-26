"""#1597 skill usage check: which skills did a worker/reviewer session really load, and did a required one go unused or fail to load?
Deterministic, no model call. Two inputs, one row shape (ts, session, role, used, failed, missing; names only):
 - LOCAL session: its transcript lines (assistant `message.content` blocks `tool_use` name=Skill input.skill, answered by a `tool_result`
   with `is_error`) -> row_for(); written by the Stop hook (.claude/hooks/usage_record.py).
 - CLOUD session (its transcript never reaches this machine): the `SKILLS-USED:` / `SKILL-LOAD-FAILED:` lines the prompts make it write in its
   comment -> row_from_comments(); the runner calls note_comments() when it reads that session's RESULT / VERDICT comment. A cloud comment
   with no SKILLS-USED line counts as 'used nothing' (so a required skill is missing). #4630: a worker ended by the quiet-PR rule is read after
   the grace for its last comment; with no comment at all no row is written (no evidence either way).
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
# first-prompt markers (the runner prompts); a light review (docs-only, #1478) says "Skip the code-review skill"; a one-context review (#5615) needs no skill either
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
            if role == "reviewer" and ("Skip the code-review skill" in p or "ONE CONTEXT (A/B trial" in p): return "reviewer-light"      # #5615: the one-context prompt forbids the skill (review_cut.ONE_CONTEXT_MARK)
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

def check(role, used, new_pr=None, code=None):
    """pure: -> required skills that were never loaded (empty = fine).
    #3836: `pr` (the PR body skill) is only required when the run opened a NEW PR; new_pr False (a verify-only round on an open PR, a task that needs no PR) never misses it.
    #5233: `tdd` is only required when the run wrote code commits (fix rounds too); code False (verify-only, re-spec, label-only) never misses it.
    None = unknown (an old row, an unreadable PR) = required as before. diagnosing-bugs and code-review are counted whatever new_pr / code say."""
    off = {"pr": new_pr, "tdd": code}
    return [s for s in REQUIRED.get(role, []) if s not in used and off.get(s) is not False]

def pushed_code(pr, since):
    """pure (#5233, cloud): did the run add code commits to its PR? pr = the run's PR dict ({} = no PR, None = unreadable), since = ISO UTC session start.
    A merge commit (main into the lane) is no code. -> True | False | None (unknown)."""
    if pr is None or (pr and "commits" not in pr): return None
    return any((c.get("committedDate") or "") >= since and not str(c.get("messageHeadline") or "").startswith("Merge ") for c in pr.get("commits") or [])

PR_CREATE = re.compile(r"\bgh\s+pr\s+create\b|\bfile\.py\s+pr\b|\bgh\s+api\b[^|;&\n]*?\brepos/[^/\s]+/[^/\s]+/pulls(?=[\s'\"]|$)[^|;&\n]*?\s-[fF]\s")      # #4870: also a PR opened by REST (gh api .../pulls -f ...)

def opened_pr(rows):
    """pure (#4630): did this transcript run `gh pr create` (or `tools/file.py pr`)? Only then is the pr skill required for a local session:
    a fix round ('no new PR') or a resume on an open PR never opens one."""
    for d in rows:
        c = (d.get("message") or {}).get("content") if isinstance(d, dict) else None
        if not isinstance(c, list): continue
        for b in c:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash" and PR_CREATE.search(str((b.get("input") or {}).get("command") or "")): return True
    return False

COMMIT = re.compile(r"(?<![\w-])git(?:\s+-[Cc]\s+\S+)*\s+commit(?![\w-])")

def committed_code(rows):
    """pure (#5233, local): did this transcript run `git commit`? (A `git merge` of main is no code commit.)"""
    for d in rows:
        c = (d.get("message") or {}).get("content") if isinstance(d, dict) else None
        if not isinstance(c, list): continue
        for b in c:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash" and COMMIT.search(str((b.get("input") or {}).get("command") or "")): return True
    return False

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
    return {"ts": int(now or time.time()), "session": str(session), "role": role, "used": used, "failed": failed, "missing": check(role, used, opened_pr(rows), committed_code(rows))}   # #5233: tdd only after a commit; #4630: pr only when it ran `gh pr create`; #3836: the FULL session id (a cut id made two sessions share a row)

MARK = r"^[\s>*_`#-]*"   # #2830: a bullet, quote, bold or backtick before the label still counts
USED = re.compile(MARK + r"SKILLS-USED[\s*_`]*:[\s*_`]*(.*)$", re.M)
FAILED = re.compile(MARK + r"SKILL-LOAD-FAILED[\s*_`]*:[\s*_`]*(.*)$", re.M)

def nobr(m): return re.sub(r"\([^)]*\)", " ", m)   # drop bracket remarks

def row_from_comments(role, bodies, session="", now=None, new_pr=None, code=None):
    """pure (#1597, cloud): the session's own comment bodies -> the record line. SKILLS-USED lines = used (a name also on a
    SKILL-LOAD-FAILED line is failed, not used); no SKILLS-USED line = nothing used. None when the role is not checked."""
    if role not in REQUIRED: return None
    text = "\n".join(str(b or "") for b in bodies)
    # #2830: only skill names count; a remark on the line (in brackets or plain words) is not a skill
    known = {x for v in REQUIRED.values() for x in v}
    toks = lambda rx: [x.strip("`.;") for m in rx.findall(text) for x in re.split(r"[,\s]+", nobr(m)) if x.strip("`.;")]
    raw = lambda rx: {n for x in toks(rx) for n in [short(x)] if n in known}
    # #1724: compare the names as written (without the plugin prefix): the plugin name failing and its project copy mp-<name> loading is the
    # accepted fallback, so a failure only cancels a use of the SAME name
    # #1939: a failed PLUGIN name (with a 'plugin:' prefix) is the accepted fallback case: it never cancels a use (workers write short names)
    pre = {x.split(":")[-1].lower() for x in toks(FAILED) if ":" in x}
    f_raw, u_raw = raw(FAILED) - pre, raw(USED)
    failed = sorted({short(x) for x in f_raw | pre}); used = sorted({short(x) for x in u_raw - f_raw})
    row = {"ts": int(now or time.time()), "session": str(session), "role": role, "used": used, "failed": failed,
           "missing": check(role, used, new_pr, code), "src": "comment"}
    if new_pr is not None: row["new_pr"] = bool(new_pr)      # #3836: False = this run opened no new PR (mp-pr not required)
    if code is not None: row["code"] = bool(code)            # #5233: False = no code commit (mp-tdd not required)
    return row

LEGACY_ID = 40   # #3836: rows written before the fix hold the session id cut to 40 chars

def same_session(a, b):
    """pure (#3836): the same session id; a legacy row (id cut to 40 chars) is the same session as the full id that starts with it."""
    a, b = str(a or ""), str(b or "")
    if not a or not b: return False
    return a == b or (len(a) == LEGACY_ID and b.startswith(a)) or (len(b) == LEGACY_ID and a.startswith(b))

def record(line, runs=None):
    """append the row; a row of the same (session, role) is replaced (one row per session, the last one wins)."""
    if not line: return None
    runs = Path(runs or RUNS); runs.mkdir(parents=True, exist_ok=True); f = runs / "skill_usage.jsonl"
    keep = []
    try:
        for l in f.read_text(encoding="utf-8").splitlines():
            try: r = json.loads(l)
            except ValueError: continue
            if not (same_session(r.get("session"), line.get("session")) and r.get("role") == line["role"]): keep.append(r)
    except OSError: pass
    keep.append(line)
    f.write_text("".join(json.dumps(r) + "\n" for r in keep), encoding="utf-8")
    return line

def note_comments(task_or_role, bodies, session, runs=None, now=None, new_pr=None, code=None):
    """runner hook (cloud): task prompt (or a role name) + the session's comment bodies -> record the row. Never raises."""
    try:
        role = task_or_role if task_or_role in REQUIRED else role_of(task_or_role)
        return record(row_from_comments(role, bodies, session, now, new_pr, code), runs)
    except Exception: return None

def alarm_text(lines, now=None, since=DAY):
    """pure: rows of the last `since` seconds -> ONE alarm line naming roles, skills and counts (no issue text), or ''."""
    now = now or time.time(); n, miss = 0, {}
    for r in lines:
        if now - r.get("ts", 0) > since or not r.get("missing"): continue
        # #4630: a legacy comment row (no new_pr mark, written before #3836) had `pr` required whatever the run did: do not count it
        miss_r = [s for s in r["missing"] if not (s == "pr" and r.get("src") == "comment" and "new_pr" not in r)]
        if not miss_r: continue
        n += 1
        for s in miss_r: miss[(r.get("role"), s)] = miss.get((r.get("role"), s), 0) + 1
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
