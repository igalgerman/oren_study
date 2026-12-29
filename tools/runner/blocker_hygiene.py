"""#5067 (owner, 21 Dec 2026: "it big bug.. need to fix so we wont have it anymore"): the backlog may never look full while nothing can start.
Every watchdog pass, from the shared gh cache (no model, no read of its own except for an edit):
  a. a closed issue leaves the 'Blocked by' line it stands in (the body is read live just before the edit, one short note, EDITS_MAX per pass);
  b. review() lists the held ROOT blockers (they block others, nothing open blocks them), the chains (a blocker that is itself blocked) and the holds with no written reason: the
     recovery actions are in stuck_ladder.py and the combined backlog alarm is in watchdog.py.
never_blocks() is the ONE rule for what can block at all: a rolling list never closes and a `later` issue is put aside, so neither may hold other work (runner.pending_nums, the board, the filing check).
Pure: review(), strip_closed(), tick() with every effect passed in. State .runs/blocker_hygiene.json {last, skip: {issue: time}}: an issue the live read could not clean is not read again for a day; a missing or bad file starts again."""
import no_lane as NL
import json, re
from pathlib import Path

STATE = "blocker_hygiene.json"
EVERY_S, EDITS_MAX, SKIP_S = 60, 5, 86400
ROLLING = ("Polish backlog (", "Follow-up (")
HOLDS = ("later", *sorted(NL.NO_LANE), "blocked", "ready-for-human", "needs-info")
AUTO = "auto-wait"      # = auto_wait.MARK (#5830)
RUNS_NOW = ("in-progress", "owner-worker")      # work that goes on, or an owner task with its own checks (owner_task.py)
REASON = re.compile(r"^[\s>*-]*(?:Hold:|Parked\b|Blocked by\b|Due:|Waits for\b|OWNER-ACTION:)[ \t]*\S+", re.I | re.M)
LINE = re.compile(r"^[ \t>*-]*blocked by", re.I)      # exactly runner.blockers: line.lstrip(" \t-*>").lower().startswith("blocked by")

def names(i): return {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}
def rolling(i): return "followup" in names(i) or bool(names(i) & {NL.LIST, NL.MAILBOX}) or str(i.get("title") or "").startswith(ROLLING)   # #5068: the marker label counts as well as the title
def never_blocks(i): return rolling(i) or ("later" in names(i) and not KEEP_BLOCKING.search(i.get("body") or ""))
REF = re.compile(r"([\w.-]+/[\w.-]+)?#(\d+)(?:\s*,\s*|\s+and\s+)?")      # #12 (a local number) or owner/repo#12 (another repo: never a local blocker, #5068)
def refs(ln): return [int(n) for pre, n in REF.findall(ln) if not pre]
def in_line(body): return [n for ln in (body or "").splitlines() if LINE.match(ln) for n in refs(ln)]      # = runner.blockers and board._blockers (a test keeps them equal)
AUTO_DEPENDENCY = re.compile(r"Waits for #\d+(?:, #\d+)* \(auto\)")
READING = re.compile(r"(?im)^Waits for:[ \t]*(?:a )?(?:live )?reading\b|^Waits for:[ \t]*(?:a |the )?live (?:proof|check)\b")
KEEP_BLOCKING = re.compile(r"(?im)^Block dependents:[ \t]*\S")
DEPENDENCY_ONLY = re.compile(r"^[ \t>*-]*blocked by[ \t]*:?[ \t]*$", re.I)


def local_dependency(line):
    """A plain list of local blockers, with no prose or foreign references."""
    return bool(refs(line)) and bool(DEPENDENCY_ONLY.fullmatch(REF.sub(
        lambda m: m[0] if m[1] else "", line).strip(" ,.;\t")))


def line_hold(body):
    """True when a 'Blocked by' line says more than issue references: a hold that no closed number ends."""
    return any(LINE.match(line) and not DEPENDENCY_ONLY.fullmatch(REF.sub("", line).strip(" ,.;\t"))
               for line in (body or "").splitlines())


def dated_live_point(body):
    """A `Due:` line and an open `LIVE` Acceptance point: once merged, only that dated reading is left."""
    import due
    import precheck

    unticked = re.sub(r"(?m)^[ \t]*[-*+][ \t]+\[[xX]\].*$", "", body or "")
    return bool(due.due_of(body)) and any(
        point.lstrip("*_ ").startswith("LIVE") for point in precheck.acceptance_points(unticked)
    )


def reading_edge(number, lines, blocker):
    return blocker.get("reading_only") and not KEEP_BLOCKING.search(blocker.get("body") or "") and all(
        local_dependency(line) for line in lines if number in refs(line)
    )


def with_readings(cache):
    """Identify merged tasks explicitly awaiting a reading, including runner live-proof notes."""
    import trust
    import world_map as WM

    prs = WM.all_prs(cache)
    merged = {}
    open_pr = set()
    for _, pr in prs:
        n = WM._pr_issue(pr)
        if pr.get("state") == "OPEN":
            open_pr.add(n)
        elif pr.get("mergedAt"):
            merged[n] = max(merged.get(n, ""), pr["mergedAt"])
    out = []
    for i in cache.get("open", []):
        n = i["number"]
        body = i.get("body") or ""
        reading = bool(
            n in merged and n not in open_pr and "in-progress" not in names(i)
            and trust.ok(i) and not in_line(body)
            and (READING.search(body) or dated_live_point(body) or any(
                (c.get("createdAt") or "") >= merged[n]
                and "The issue stays open:" in (c.get("body") or "")
                and ("LIVE: <what was read" in c["body"] or "live check could not run" in c["body"])
                for c in trust.only(i.get("comments"))
            ))
        )
        out.append({**i, "reading_only": reading})
    return out, set(merged) | open_pr


def live_edges(by):
    """{n: [open blockers that really hold it, in line order]}: the ONE reading of 'Blocked by' for the picker's rule (never itself, never a rolling list or a `later` issue). Used by review(), the chain facts (stuck_ladder) and the tree check."""
    return {n: [b for b in dict.fromkeys(in_line(i.get("body"))) if b in by and b != n and not never_blocks(by[b])
                and not reading_edge(b, [line for line in (i.get("body") or "").splitlines() if LINE.match(line)], by[b])] for n, i in by.items()}
COMMENT_HOLD = re.compile(r"^[ \t>*-]*(?:Hold:|Parked\b|Waits for\b|OWNER-ACTION:)[ \t]*\S+", re.I | re.M)


BODY_HOLD = re.compile(r"^[ \t>*-]*Hold:[ \t*]*\S", re.I | re.M)
GUARD_REFUSAL = re.compile(
    r"\bguard(?:[ \t]+\((?:rule[ \t]+)?#\d+\))?\s+(?:(?:has|still)\s+)*(?:refuses?|refused|denies|denied|blocks?|blocked|rejects?|rejected|"
    r"would not allow)\b(?!\s+(?:nothing|no\b|zero\b))"
    r"|\b(?:refused|denied|blocked|rejected) by (?:the )?(?:command |start )?guard\b", re.I)
GUARD_PROGRESS = re.compile(r"^(?:Runner: started\b|RESULT: DONE\b)", re.I)
GUARD_END = re.compile(r"\buntil[ \t]+(?!then\b)(.+?)(?:[.!?](?=\s|$)|$)", re.I)      # "Until then ..." names no end
GUARD_WAIT = re.compile(r"\bwait(?:s|ing)? (?:for|on|until) (?:the )?(?:command )?guard(?:['’]s)? fix\b", re.I)
GUARD_BUG = re.compile(r"\bfalse stop\b|\bguard fix\b", re.I)
GUARD_FIXED = "the guard fix is live"
HOLD_TOPIC = r"permission|money|privacy|owner(?:['’]s)?(?: approval| decision| action)?"
ACTIVE_HOLD = re.compile(
    rf"\b(?P<topic>{HOLD_TOPIC}) hold\s+(?:is (?:still )?in force|remains|is (?:still )?active)\b"
    rf"|\b(?:blocked|held|on hold|(?<!\bno PR )waiting|waits) (?:on|for|because of|pending|until) (?:the )?(?P<waiting>{HOLD_TOPIC})\b"
    rf"|\b(?:hold|keep (?:it |this |the task )?(?:held|blocked)) (?:until|for|pending) (?:the )?(?P<pending>{HOLD_TOPIC})\b",
    re.I,
)
HOLD_END = {
    "permission": "the required permission is granted",
    "money": "the required spending approval is recorded",
    "privacy": "the privacy requirement is resolved",
    "owner": "the owner provides the required decision or action",
}


def comments_read(issue):
    """Distinguish a live empty list from a missing, partial or failed read."""
    comments = issue.get("comments")
    return (not issue.get("comments_cut") and not issue.get("comments_refused")
            and isinstance(comments, list)
            and all(isinstance(c, dict) and isinstance(c.get("body"), str) for c in comments))


def comment_hold(issue):
    """Return an end condition from the newest trusted evidence of an independent hold."""
    from trust import only

    comments = issue.get("comments")
    if not isinstance(comments, list):
        return ""
    progressed = False
    for comment in reversed(sorted(only(comments), key=lambda c: c.get("createdAt") or "")):
        for line in reversed((comment.get("body") or "").splitlines()):
            if re.match(r"^[ \t*-]*Hold (?:cleared|released):", line, re.I):
                return ""
            if mark := COMMENT_HOLD.match(line):
                return re.sub(r"^Hold:[ \t*]*", "", line[mark.start():].lstrip(" \t>*-"), flags=re.I)
            if GUARD_WAIT.search(line):
                return f"until {GUARD_FIXED}."
            if match := ACTIVE_HOLD.search(line):
                topic = next(value for value in match.groups() if value).lower().split()[0]
                end = HOLD_END["owner" if topic.startswith("owner") else topic]
            elif (not progressed and not re.search(r"\bbudget guard\b", line, re.I)
                  and GUARD_REFUSAL.search(line)):
                end = GUARD_FIXED if GUARD_BUG.search(line) else "the inbox verifies that the guard allows the refused step"
            else:
                progressed |= bool(GUARD_PROGRESS.match(line.strip()))
                continue
            explicit_end = GUARD_END.search(line)
            return f"until {explicit_end[1] if explicit_end else end}."

    return ""


def has_reason(i):
    return bool(REASON.search(i.get("body") or "") or any(
        COMMENT_HOLD.search((c or {}).get("body") or "") for c in i.get("comments") or []
    ))

def strip_closed(body, closed):
    """The body without the `closed` numbers in its 'Blocked by' lines (other lines are never touched). A line that names nothing else goes; text after the numbers stays, in front of it
    a note with the removed numbers written WITHOUT the hash, so the line no longer reads as a blocker line. A number not in `closed` is never removed. -> (new body, removed numbers)."""
    out, gone = [], []
    for ln in (body or "").split("\n"):
        cr = "\r" if ln.endswith("\r") else ""; ln = ln.rstrip("\r")
        nums = refs(ln) if LINE.match(ln) else []
        hit = [n for n in dict.fromkeys(nums) if n in closed]
        if not hit: out.append(ln + cr); continue
        gone += [n for n in hit if n not in gone]
        ln = REF.sub(lambda m: m.group(0) if m.group(1) or int(m.group(2)) not in hit else "", ln)
        if set(nums) <= set(hit) and not any(m.group(1) for m in REF.finditer(ln)):      # nothing open is left on the line (a reference to another repo stays a blocker line)
            rest = re.sub(r"(?i)^[ \t>*-]*blocked by\b", "", ln).strip(" \t,.;:*-")
            rest = re.sub(r"(?i)^and\b|\band$", "", rest).strip(" \t,.;:*-")
            if rest: out.append(f"(was blocked by {', '.join(map(str, hit))}, closed) {rest}" + cr)
            continue
        out.append(re.sub(r"(?i)(?:\s*,|\s+and)\s*$", "", re.sub(r"(?i)\s+and(?=\s+[(\[\u2014\u2013-])", "", re.sub(r"[ \t]{2,}", " ", ln)).rstrip()) + cr)
    return "\n".join(out), gone

def review(open_issues, held=None, closed=()):
    """The whole picture, pure. open_issues = the FULL open list; held = working.json's {kind: [numbers]} (what the picker holds and why); closed = numbers known closed.
    -> {stale: {n: [closed blockers]}, roots: [{n, blocks, why}], chains: [n], no_reason: [n], blocked: [n], free: n, ready: [n], total, share}."""
    by = {i["number"]: i for i in open_issues}; kind = {n: k for k, ns in (held or {}).items() for n in ns}
    live = live_edges(by)
    stale = {n: [b for b in dict.fromkeys(in_line(i.get("body"))) if b in set(closed) and b not in by] for n, i in by.items()}
    deps = {}
    for n, bs in live.items():
        for b in bs: deps.setdefault(b, []).append(n)
    roots = []
    for b, ns in deps.items():
        L = names(by[b])
        if live[b] or L & set(RUNS_NOW) or AUTO in L: continue      # #5830: an auto-wait mark is no hold of its own
        why = [x for x in HOLDS if x in L] + ([f"picker: {kind[b]}"] if b in kind else [])
        if why: roots.append({"n": b, "blocks": sorted(ns), "why": ", ".join(why)})
    blocked = sorted(n for n, i in by.items() if AUTO not in names(i) and (live[n] or "blocked" in names(i)))      # #5830: a file wait ends by itself: not in the share
    ready = sorted(n for n, i in by.items() if "ready-for-agent" in names(i) and not live[n] and not names(i) & ({"later", "blocked", "in-progress"} | NL.NO_LANE))
    return {"stale": {n: v for n, v in stale.items() if v}, "roots": sorted(roots, key=lambda r: (-len(r["blocks"]), r["n"])), "chains": sorted(b for b in deps if live[b]),
            "no_reason": sorted(n for n, i in by.items() if names(i) & ({"later", "blocked"} | NL.NO_LANE) and not names(i) & set(RUNS_NOW) and not has_reason(i)),
            "blocked": blocked, "free": len(by) - len(blocked), "ready": ready, "total": len(by), "share": round(100 * len(blocked) / len(by)) if by else 0}

def broken(open_issues, held=None, closed=()):
    """Every issue that breaks a rule, one line each (the test's and the CLI's list)."""
    r = review(open_issues, held, closed)
    return [f"#{n}: 'Blocked by' names closed {', '.join(f'#{b}' for b in bs)}" for n, bs in sorted(r["stale"].items())] + \
           [f"#{x['n']}: held ({x['why']}) and blocks {len(x['blocks'])}: {', '.join(f'#{n}' for n in x['blocks'][:6])}" for x in r["roots"]] + \
           [f"#{n}: a blocker that is itself blocked" for n in r["chains"]] + [f"#{n}: held with no written reason" for n in r["no_reason"]]

def _load(p):
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    d = d if isinstance(d, dict) else {}
    sk = d.get("skip") if isinstance(d.get("skip"), dict) else {}
    return {"last": d.get("last") or 0, "skip": {int(k): v for k, v in sk.items() if str(k).isdigit() and isinstance(v, (int, float))}}

def clean(stale, read_issue, write_body, note, log=lambda t: None, limit=EDITS_MAX, skip=None, now=0):
    """a. read_issue(n) -> {state, body, labels} read LIVE or None; write_body(n, text) -> True when written. An issue with the `blocked` label is left to ticket_groom (it needs the line to give ready-for-agent back).
    A number leaves only when its own live state is CLOSED. skip = {issue: time} (the caller's): an issue read and left alone (a merged PR or a missing number stands in its line, it is not OPEN, it is
    `blocked`) is not read again for SKIP_S, so the reads stay as few as the edits. -> the issues cleaned."""
    done, seen = [], {}; skip = {} if skip is None else skip
    for n, bs in sorted(stale.items()):
        if len(done) >= limit: break
        if now - skip.get(n, -SKIP_S) < SKIP_S: continue
        i = read_issue(n)
        if not i: continue
        if i.get("state") != "OPEN" or names(i) & ({"blocked", "needs-orchestrator"} | NL.NO_LANE): skip[n] = now; continue
        for b in bs:
            if b not in seen: seen[b] = (read_issue(b) or {}).get("state")
        body, gone = strip_closed(i.get("body"), {b for b in bs if seen[b] == "CLOSED"})
        if not gone or body == i.get("body"): skip[n] = now; continue
        if write_body(n, body): note(n, f"Runner: {', '.join(f'#{b}' for b in gone)} closed, so removed from the 'Blocked by' line (#5067)."); done.append(n); log(f"blockers: #{n} no longer names closed {', '.join(f'#{b}' for b in gone)}")
    return done

def tick(now, runs, open_issues, closed, working, read_issue, write_body, note, log=lambda t: None):
    """One pass. open_issues None = GitHub not read: nothing is judged. working = working.json (its `held` names the picker's holds in review; None or `unknown` = not known). -> the review, or None."""
    p = Path(runs) / STATE; st = _load(p)
    if open_issues is None or now - st["last"] < EVERY_S: return None
    st["last"] = now
    w = working if isinstance(working, dict) and not working.get("unknown") and now - (working.get("at") or 0) <= 300 else None
    r = review(open_issues, (w or {}).get("held"), closed)
    blk = {i["number"] for i in open_issues if "blocked" in names(i)}      # left to ticket_groom: not read at all
    st["skip"] = {n: t for n, t in st["skip"].items() if n in r["stale"] and now - t < SKIP_S}
    try: r["cleaned"] = clean({n: v for n, v in r["stale"].items() if n not in blk}, read_issue, write_body, note, log, skip=st["skip"], now=now)
    except Exception as e: r["cleaned"] = []; log(f"blockers: clean failed: {type(e).__name__}: {e}")
    try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return r

if __name__ == "__main__":
    import sys
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / ".runs"
    g = json.loads((d / "gh_cache.json").read_text(encoding="utf-8")); w = json.loads((d / "working.json").read_text(encoding="utf-8"))
    opn = {i["number"] for i in g["open"]}; named = {b for i in g["open"] for b in in_line(i.get("body"))}
    shut = named - opn if g.get("open_complete") else {i["number"] for i in g.get("closed") or []}
    r = review(g["open"], w.get("held"), shut)
    print("\n".join(broken(g["open"], w.get("held"), shut))); print(f"{r['free']} free, {len(r['blocked'])} blocked of {r['total']} ({r['share']}%); ready {r['ready']}")
