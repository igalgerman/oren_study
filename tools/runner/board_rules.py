"""#4486 Build 3b: board upkeep rules 9, 20, 27, 28, 32, 33, 34 (35 is status_comment.py, the date script of 33 is date_check.py). Owner decisions of 16 Dec 2026.
Script only, zero tokens: it gathers the facts and makes PROPOSALS in the groomer's schema (groom.proposal, source "script"). Every proposal then goes the groomer's normal road:
evidence check by script, group permission, memory, caps, the Opus reviewer (the second key), apply with the backup log and undo (groom.run / groom_apply). Nothing here
writes to GitHub. Switch: flag `board-rules` (off | log | on), lands off; the groomer's own mode still decides shadow or apply.
  Rule 28 (root cause) and 9 (same screen or tool, small tasks) and 20 (review follow-up notes): MERGE-INTO groups of at most 5 problems (the survivor is the oldest task); a stuck item
  (blocked, running, waits on an open task, has an open PR) is taken out so the rest can go. Rule 28 is newer and wins: a task with an explicit `Root cause:` line is grouped ONLY by it.
  Rule 20 also drops the cosmetic follow-up notes (CLOSE for rule 4, need N3) and groups the real ones by subject (the file the note names).
  Rule 27: a noisy alarm nobody acted on in 30 days, counted from its real age (`born`, stamped by alerts.py): listed first (one line to the orchestrator), removed the day after if it
  still qualifies (alerts.remove_rule), then its tasks are closed (rule 27, evidence type alarm). Never idle, money (usage, budget), privacy, secrets, kid-safety, SOS, main-red.
  Rule 32: a `Due:` date moved 3 or more times: an owner task is raised one step (P0 stays P0, never asked); other tasks go to the proposer with "what is left?" and its answer is checked.
  Rule 33 results (date_check.py): a passed check is a CLOSE proposal (evidence type check). Rule 34: 10 or more comments = a short current-state note on top, updated by each new comment.
Limits (acceptance): owner, game and protected tasks are never merged or closed by these groups; money, privacy, secrets and kid-safety tasks are looked at only. Test: test_board_rules.py."""
import re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_flags as HF

MAX_GROUP = 5                          # rules 9, 20, 28: at most 5 problems in one task (the survivor counts)
NOISY_DAYS, NOISY_MIN_RAISES = 30, 10  # rule 27
LIST_WAIT_S = 20 * 3600                # rule 27: listed first; removed in a later run, the day after
MOVES = 3                              # rule 32
NOTE_AT = 10                           # rule 34
NOTE_MAX = 900
SEC = "## Merged from #"
STUCK_LABELS = {"blocked", "in-progress", "ready-for-human", "someday", "later", "needs-orchestrator"}
RC_RE = re.compile(r"(?im)^\W*root[- ]cause:\s*(.+?)\s*$")
COSMETIC = re.compile(r"\b(?:cosmetic|nitpick|nit|typo|whitespace)\b", re.I)
SEV_RE = re.compile(r"FINDING:\s*([1-5])\b")
DUE_RE = re.compile(r"(?im)^[\s*_>-]*Due:?[*_]*:?\s+(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2})\b")      # the same line as due.py (#241)
NOTE_RE = re.compile(r"\A<!-- state-note n=(\d+) -->\n.*?<!-- /state-note -->\n", re.S)
MERGE_RULES = (9, 20, 28)

def mode(): return HF.state("board-rules")
def on(): return mode() != "off"

# ---------- small helpers ----------
def comments_of(i):
    c = i.get("comments")
    if isinstance(c, dict): c = c.get("nodes")
    return [x for x in c or [] if isinstance(x, dict)]

def comment_count(i):
    c = i.get("comments")
    if isinstance(c, dict): return max(int(c.get("totalCount") or 0), len(c.get("nodes") or []))
    if isinstance(c, int): return c
    return len(comments_of(i))

def strip_note(body): return NOTE_RE.sub("", body or "", count=1)

def _prio(i): return G._prio_of(i)

# ---------- rules 28 / 9 / 20: merge by root cause, screen or subject ----------
def root_cause(i):
    m = RC_RE.search(strip_note(i.get("body")))
    return G._norm(m[1]) if m else None

def is_followup(i): return "followup" in (i.get("labels") or []) or str(i.get("title") or "").startswith("Follow-up")

def cosmetic_line(i):
    """The line that makes a follow-up note cosmetic only (severity 5 or a cosmetic word, and no finding of level 1-4), or ''."""
    body = strip_note(i.get("body"))
    if not is_followup(i) or any(int(m[1]) < 5 for m in SEV_RE.finditer(body)): return ""
    for l in body.splitlines():
        s = l.strip()
        if s and (re.search(r"FINDING:\s*5\b", s) or COSMETIC.search(s)) and len(G._norm(s).split()) >= 6: return s
    return ""

def subject_of(i):
    """The screen, tool or file a task is about: the first file it names, else its sub: / area: label."""
    import world_map as WM
    fs = WM.files_named(strip_note(i.get("body")))
    if fs: return fs[0]
    return next((l for l in sorted(i.get("labels") or []) if l.startswith(("sub:", "area:"))), None)

def is_small(i):
    b = strip_note(i.get("body"))
    return len(G.points(b)) <= 2 and len(b.split()) <= 150

def eligible(n, ctx):
    """Open, an ordinary task (not the owner's, not game, not protected, not running), and not stuck: it can be merged now."""
    i = ctx["issues"].get(n) or {}
    if i.get("state") != "OPEN" or n in ctx["running"] or ctx["blockers"].get(n) or i.get("open_pr"): return False
    if set(i.get("labels") or []) & STUCK_LABELS: return False
    return G.group_in(ctx, n) == "ordinary"

def key_of(i):
    """-> (rule, key) or None. Rule 28 first (an explicit root cause is the only way such a task is grouped); then rule 20 (follow-up notes by subject); then rule 9 (small tasks by screen)."""
    rc = root_cause(i)
    if rc: return 28, "rc:" + rc
    if is_followup(i):
        s = subject_of(i); return (20, "fu:" + s) if s else None
    if is_small(i):
        s = subject_of(i); return (9, "scr:" + s) if s else None
    return None

def groups(ctx):
    """-> [(rule, key, [numbers])] of 2 or more eligible tasks, oldest first. A cosmetic note is not in any group (it is dropped instead)."""
    by = {}
    for n in sorted(ctx["open"]):
        i = ctx["issues"].get(n) or {}
        if not eligible(n, ctx) or cosmetic_line(i): continue
        k = key_of(i)
        if k: by.setdefault(k, []).append(n)
    return [(r, key, ns) for (r, key), ns in sorted(by.items()) if len(ns) >= 2]

def section(m):
    pts = G.points(strip_note(m.get("body")))
    first = next((l.strip() for l in strip_note(m.get("body")).splitlines() if l.strip() and not l.lstrip().startswith(("#", "-", "*", "<!--"))), "")
    return f"{SEC}{m['number']}: {G._one(m.get('title'), 120)}\n" + (f"Problem: {G._one(first, 200)}\n" if first else "") + "".join(p + "\n" for p in pts)

def merge_proposals(ctx):
    """Rules 28, 9, 20: MERGE-INTO proposals. One per merged task; every one carries the member's section (`append`) so the survivor's text is built from its live body at apply time."""
    out = []
    for rule, key, ns in groups(ctx):
        ns = list(ns)
        while len(ns) >= 2:
            s = ctx["issues"][ns[0]]; room = MAX_GROUP - 1 - strip_note(s.get("body")).count(SEC)
            take = ns[1:1 + max(room, 0)]
            if not take: ns = ns[1:]; continue
            for m in take:
                mi = ctx["issues"][m]; sec = section(mi); body = strip_note(s.get("body"))
                p = G.proposal(m, "MERGE-INTO", rule, [{"type": "issue", "ref": s["number"]}], f"rule {rule}: the same {'root cause' if rule == 28 else 'subject'} as #{s['number']} ({key.split(':', 1)[1][:60]})",
                               source="script", target=s["number"], new_text=body.rstrip("\n") + "\n\n" + sec)
                p["append"] = sec; out.append(p)
            ns = ns[1 + len(take):]
    return out

def same_group(a, b):
    ka, kb = key_of(a), key_of(b)
    return bool(ka) and ka == kb

def cosmetic_proposals(ctx):
    """Rule 20: a cosmetic follow-up note is dropped (a close for rule 4, cosmetic only), with the quoted words as proof."""
    out = []
    for n in sorted(ctx["open"]):
        i = ctx["issues"].get(n) or {}
        line = cosmetic_line(i) if eligible(n, ctx) else ""
        if line: out.append(G.proposal(n, "CLOSE", 4, [{"type": "quote", "ref": line}], "rule 20: a cosmetic follow-up note is dropped", source="script", harm="H0", need="N3"))
    return out

# ---------- rule 27: noisy alarms ----------
def alarms_from_alerts(st, now=None):
    """The alerts.json state -> [{rule, born, acted_at, raises}] per alarm rule (the oldest born, the latest acted_at, the number of raises)."""
    by = {}
    for key, it in (st.get("items") or {}).items():
        if not isinstance(it, dict): continue
        r = str(key).split("|")[0]; e = by.setdefault(r, {"rule": r, "born": None, "acted_at": None, "raises": int((st.get("counts") or {}).get(r, 0))})
        b, a = it.get("born"), it.get("acted_at")
        if isinstance(b, (int, float)): e["born"] = b if e["born"] is None else min(e["born"], b)
        if isinstance(a, (int, float)): e["acted_at"] = a if e["acted_at"] is None else max(e["acted_at"], a)
    return sorted(by.values(), key=lambda e: e["rule"])

def noisy_alarms(alarms, now):
    """Rule 27: raised often, older than 30 days by its real age, and not acted on in 30 days. Exempt: idle, money, privacy, secrets, kid-safety, SOS, main-red (alerts.never_removed)."""
    import alerts
    out = []
    for a in alarms:
        b = a.get("born")
        if not isinstance(b, (int, float)) or now - b < NOISY_DAYS * 86400: continue          # no known age = does not qualify; a young alarm never does
        if int(a.get("raises") or 0) < NOISY_MIN_RAISES or alerts.never_removed(a["rule"]): continue
        if isinstance(a.get("acted_at"), (int, float)) and now - a["acted_at"] < NOISY_DAYS * 86400: continue
        out.append({"rule": a["rule"], "born": b, "raises": a["raises"], "age_days": int((now - b) / 86400)})
    return sorted(out, key=lambda c: c["rule"])

def alarm_step(cands, st, now):
    """List first, remove in a later run. st = the board state ({listed, removed}). -> (newly listed, to remove now)."""
    listed = st.setdefault("listed", {}); gone = st.setdefault("removed", {})
    names = {c["rule"] for c in cands}
    for r in list(listed):
        if r not in names: listed.pop(r)                                                    # it stopped qualifying (someone acted): off the list
    new, rm = [], []
    for c in cands:
        if c["rule"] in gone: continue
        if c["rule"] not in listed: listed[c["rule"]] = now; new.append(c)
        elif now - listed[c["rule"]] >= LIST_WAIT_S: rm.append(c)
    for c in rm: listed.pop(c["rule"], None); gone[c["rule"]] = now
    return new, rm

def alarm_task_closes(ctx):
    """Rule 27: the tasks of a removed alarm are closed (they stay open until the alarm is gone)."""
    import alerts
    out = []
    for rule in sorted(ctx.get("removed_alarms") or ()):
        if alerts.never_removed(rule): continue
        pat = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(rule)}(?![A-Za-z0-9-])")
        for n in sorted(ctx["open"]):
            i = ctx["issues"].get(n) or {}
            if not ({"alarm", "creator:alarm"} & set(i.get("labels") or [])) or not pat.search(f"{i.get('title') or ''}\n{i.get('body') or ''}"): continue
            if G.group_in(ctx, n) in G.LOOKED_AT_ONLY: continue
            out.append(G.proposal(n, "CLOSE", 27, [{"type": "alarm", "ref": rule}], f"rule 27: the alarm {rule} was removed (noisy, nobody acted on it in 30 days)", source="script", harm="H1"))
    return out

# ---------- rule 32: a due date moved 3 or more times ----------
def track_due(ctx, st, now):
    """Every change of an open task's `Due:` text is one move. The first sight is the baseline (0 moves)."""
    d = st.setdefault("due", {})
    for n in ctx["open"]:
        m = DUE_RE.search((ctx["issues"].get(n) or {}).get("body") or "")
        if not m: continue
        text = " ".join(m[1].split()); e = d.get(str(n))
        if not e: d[str(n)] = {"cur": text, "moves": 0}
        elif e.get("cur") != text: e["moves"] = int(e.get("moves") or 0) + 1; e["cur"] = text
    for k in [k for k in d if int(k) not in set(ctx["open"])]: d.pop(k)
    return d

def moved_often(st, ctx):
    return sorted(int(k) for k, v in (st.get("due") or {}).items() if isinstance(v, dict) and int(v.get("moves") or 0) >= MOVES and int(k) in set(ctx["open"]))

def step_up(p):
    """One step more urgent (P3 -> P2 -> P1 -> P0); P0 stays P0 (None)."""
    r = G._prio_rank(p)
    return G.PRIOS[r - 1] if r > 0 else None

def due_proposals(ctx, st):
    """Rule 32, owner tasks: check what is left (the script has the facts) and raise the priority one step; never a question to the owner."""
    out = []
    for n in moved_often(st, ctx):
        if G.group_in(ctx, n) != "owner": continue
        up = step_up(_prio(ctx["issues"][n]))
        left = [x for x in G.points(ctx["issues"][n].get("body")) if re.match(r"\s*(?:-|\*|\d+[.)])\s*\[ \]", x)]
        rest = f"; still open ({len(left)}): " + " | ".join(G._one(x, 70) for x in left[:4]) if left else "; no open Acceptance point"
        if up: out.append(G.proposal(n, "PRIORITY", 32, [], f"rule 32: the due date moved {st['due'][str(n)]['moves']} times: priority one step up" + rest, source="script", priority=up))
    return out

def due_request(ctx, st):
    """Rule 32, other tasks: the proposer is asked what is left; the script then checks the answer (verify)."""
    rows = [f"#{n} (moved {st['due'][str(n)]['moves']} times, {_prio(ctx['issues'][n])})" for n in moved_often(st, ctx) if G.group_in(ctx, n) in ("ordinary", "careful", "game")]
    if not rows: return ""
    return ("\n\nDUE DATE MOVED 3 OR MORE TIMES (rule 32; check what is left of each): " + ", ".join(rows) + ". Answer one line each: CLOSE (rule 1 or 3, with proof) if it is done; "
            "SHELF with rule 32 and harm H0 if nothing is harmed without it; PRIORITY one step more urgent with rule 32 only if something really breaks without it; else RUN.")

# ---------- rule 33: a passed date check closes its task ----------
def check_closes(ctx):
    out = []
    for k, e in sorted((ctx.get("date_checks") or {}).items(), key=lambda kv: int(kv[0])):
        n = int(k); i = ctx["issues"].get(n) or {}
        if e.get("result") != "pass" or i.get("state") != "OPEN" or G.group_in(ctx, n) in ("protected", "running", "shelf"): continue
        out.append(G.proposal(n, "CLOSE", 33, [{"type": "check", "ref": e["date"]}], f"rule 33: the check after {e['date']} passed", source="script", harm="H2"))
    return out

# ---------- rule 34: the current-state note on top ----------
def note_text(i, ctx, n_comments):
    cs = comments_of(i); labs = sorted(i.get("labels") or [])
    last = next((str(c.get("body") or "").strip().splitlines()[0] for c in reversed(cs) if re.match(r"\s*(?:RESULT|VERDICT|QUESTION|STATUS|TEST):", str(c.get("body") or ""))), "")
    if not last and cs: last = (str(cs[-1].get("body") or "").strip().splitlines() or [""])[0]
    bl = ctx["blockers"].get(i["number"]) or []; prs = ctx["prs_open"].get(i["number"]) or []
    shown = [l for l in labs if l in G.PRIOS or l in STUCK_LABELS or l in ("ready-for-agent", "core", "pack")]
    body = (f"<!-- state-note n={n_comments} -->\n**Where it stands now** (automatic, updated with each new comment; {n_comments} comments): " + ", ".join(shown or ["open"])
            + ("; waits for " + ", ".join(f"#{b}" for b in bl[:4]) if bl else "") + ("; open PR " + ", ".join(f"#{p}" for p in prs[:3]) if prs else "")
            + (f"\nLast result: {G._one(G._scrub(last), 220)}" if last else "") + "\n<!-- /state-note -->\n")
    return body[:NOTE_MAX]

def with_note(i, ctx):
    n = comment_count(i); note = note_text(i, ctx, n)
    if not note.endswith("<!-- /state-note -->\n"): note = note[:NOTE_MAX - 22].rstrip() + "\n<!-- /state-note -->\n"
    return note + strip_note(i.get("body"))

def note_proposals(ctx, skip=()):
    out = []
    for n in sorted(ctx["open"]):
        i = ctx["issues"].get(n) or {}
        if n in skip or comment_count(i) < NOTE_AT or G.group_in(ctx, n) in G.LOOKED_AT_ONLY: continue
        m = NOTE_RE.match(i.get("body") or "")
        if m and int(m[1]) == comment_count(i): continue
        out.append(G.proposal(n, "NOTE", 34, [], f"rule 34: {comment_count(i)} comments: a short current-state note on top", source="script", new_text=with_note(i, ctx)))
    return out

def note_ok(p, i):
    """The check by script: the new text is the old text with ONLY the note on top added or replaced."""
    nt = p.get("new_text") or ""
    return bool(NOTE_RE.match(nt)) and len(NOTE_RE.match(nt)[0]) <= NOTE_MAX and strip_note(nt) == strip_note(i.get("body"))

# ---------- all of it ----------
def proposals(ctx, st):
    """-> script proposals, one per issue (the first rule that names it wins). Needs ctx["removed_alarms"], ctx["date_checks"] (empty when unknown)."""
    used, out = set(), []
    merges = merge_proposals(ctx); targets = {p["target"] for p in merges}
    for batch in (cosmetic_proposals(ctx), check_closes(ctx), alarm_task_closes(ctx), due_proposals(ctx, st), merges, note_proposals(ctx, skip=targets)):
        for p in batch:
            if p["issue"] in used: continue
            used.add(p["issue"]); out.append(p)
    return out
