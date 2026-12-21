"""#5067 (owner, 21 Dec 2026: "it big bug.. need to fix so we wont have it anymore"): the backlog may never look full while nothing can start.
Every watchdog pass, from the shared gh cache (no model, no read of its own except for an edit):
  a. a closed issue leaves the 'Blocked by' line it stands in (the body is read live just before the edit, one short note, EDITS_MAX per pass);
  b. a ROOT blocker (it blocks others, nothing open blocks it) that is held raises one list to the orchestrator the moment it appears, and ONE alarm to the inspector when it is
     still held after ROOT_S: start it, unhold it, close it with evidence, or make ONE owner card. Never silent;
  c. a blocker that is itself blocked is listed (a chain);
  d. a hold (later / manual / blocked) with no written reason is listed with b. A bare `blocked` label holds nothing by the daily rule (ticket_groom removes it); a `later` or `manual`
     issue is never started because its reason is missing: that could run work somebody stopped on purpose;
  e. lanes allowed, nobody works, and issues are marked ready (startable, or ready but held) for ZERO_S: ONE alarm to the inspector;
  f. more than SHARE_PCT of the open issues blocked: ONE alarm per episode.
never_blocks() is the ONE rule for what can block at all: a rolling list never closes and a `later` issue is put aside, so neither may hold other work (runner.pending_nums, the board, the filing check).
Pure: review(), strip_closed(), tick() with every effect passed in. State .runs/blocker_hygiene.json {roots: {n: first seen}, told, zero, share, alarmed}: a missing or bad file starts the clocks again."""
import no_lane as NL
import json, re, time
from pathlib import Path

STATE = "blocker_hygiene.json"
EVERY_S, ROOT_S, ZERO_S, SHARE_PCT, EDITS_MAX = 60, 24 * 3600, 15 * 60, 30, 5
ROLLING = ("Polish backlog (", "Follow-up (")
HOLDS = ("later", *sorted(NL.NO_LANE), "blocked", "ready-for-human", "needs-info")
RUNS_NOW = ("in-progress", "owner-worker")      # work that goes on, or an owner task with its own checks (owner_task.py)
REASON = re.compile(r"^[\s>*-]*(?:Hold:|Parked\b|Blocked by\b|Due:|Waits for\b|OWNER-ACTION:)\s*\S*", re.I | re.M)
LINE = re.compile(r"^[ \t>*-]*blocked by\b", re.I)

def names(i): return {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}
def rolling(i): return "followup" in names(i) or NL.system_item(names(i)) or str(i.get("title") or "").startswith(ROLLING)   # #5068: the marker label counts as well as the title
def never_blocks(i): return "later" in names(i) or rolling(i)
def in_line(body): return [int(x) for ln in (body or "").splitlines() if LINE.match(ln) for x in re.findall(r"#(\d+)", ln)]      # = runner.blockers (a test keeps them equal)
def has_reason(i): return bool(REASON.search(str(i.get("body") or "")) or any(re.search(r"^\s*(?:Hold:|Parked\b)", str((c or {}).get("body") or ""), re.I | re.M) for c in i.get("comments") or []))

def strip_closed(body, closed):
    """The body without the `closed` numbers in its 'Blocked by' lines; a line that names nothing any more goes. Text after the numbers stays. -> (new body, removed numbers)."""
    out, gone = [], []
    for ln in (body or "").split("\n"):
        nums = [int(x) for x in re.findall(r"#(\d+)", ln)] if LINE.match(ln) else []
        hit = [n for n in nums if n in closed]
        if not hit: out.append(ln); continue
        gone += [n for n in hit if n not in gone]
        if set(nums) <= set(closed) and not re.sub(r"(?i)blocked by|#\d+|[\s,.:;*>-]|\band\b", "", ln): continue
        for n in hit: ln = re.sub(rf"#{n}\b(?:\s*,\s*|\s+and\s+)?", "", ln, count=1) if len(nums) > 1 else re.sub(rf"(?i)blocked by:?\s*#{n}\b", f"(was blocked by {n}, closed)", ln, count=1)
        out.append(re.sub(r",\s*$", "", ln.rstrip()))
    return "\n".join(out), gone

def review(open_issues, held=None, closed=()):
    """The whole picture, pure. open_issues = the FULL open list; held = working.json's {kind: [numbers]} (what the picker holds and why); closed = numbers known closed.
    -> {stale: {n: [closed blockers]}, roots: [{n, blocks, why}], chains: [n], no_reason: [n], blocked: [n], free: n, ready: [n], total, share}."""
    by = {i["number"]: i for i in open_issues}; kind = {n: k for k, ns in (held or {}).items() for n in ns}
    live = {n: [b for b in dict.fromkeys(in_line(i.get("body"))) if b in by and b != n and not never_blocks(by[b])] for n, i in by.items()}
    stale = {n: [b for b in dict.fromkeys(in_line(i.get("body"))) if b in set(closed) and b not in by] for n, i in by.items()}
    deps = {}
    for n, bs in live.items():
        for b in bs: deps.setdefault(b, []).append(n)
    roots = []
    for b, ns in deps.items():
        L = names(by[b])
        if live[b] or L & set(RUNS_NOW): continue
        why = [x for x in HOLDS if x in L] + ([f"picker: {kind[b]}"] if b in kind else [])
        if why: roots.append({"n": b, "blocks": sorted(ns), "why": ", ".join(why)})
    blocked = sorted(n for n, i in by.items() if live[n] or "blocked" in names(i))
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
    return {"last": d.get("last") or 0, "roots": d.get("roots") if isinstance(d.get("roots"), dict) else {}, "told": d.get("told") or [], "alarmed": d.get("alarmed") or [], "zero": d.get("zero"), "zero_told": bool(d.get("zero_told")), "share_told": bool(d.get("share_told"))}

def clean(stale, read_issue, write_body, note, log=lambda t: None, limit=EDITS_MAX):
    """a. read_issue(n) -> {state, body, labels} read LIVE or None; write_body(n, text) -> True when written. An issue with the `blocked` label is left to ticket_groom (it needs the line to give ready-for-agent back).
    A number leaves only when its own live state is CLOSED. -> the issues cleaned."""
    done, seen = [], {}
    for n, bs in sorted(stale.items()):
        if len(done) >= limit: break
        i = read_issue(n)
        if not i or i.get("state") != "OPEN" or "blocked" in names(i): continue
        for b in bs:
            if b not in seen: seen[b] = (read_issue(b) or {}).get("state")
        body, gone = strip_closed(i.get("body"), {b for b in bs if seen[b] == "CLOSED"})
        if not gone or body == i.get("body"): continue
        if write_body(n, body): note(n, f"Runner: {', '.join(f'#{b}' for b in gone)} closed, so removed from the 'Blocked by' line (#5067)."); done.append(n); log(f"blockers: #{n} no longer names closed {', '.join(f'#{b}' for b in gone)}")
    return done

def tick(now, runs, open_issues, closed, working, allowed, tell, alarm, read_issue, write_body, note, log=lambda t: None):
    """One pass. open_issues None = GitHub not read: nothing is judged. working = working.json (None or `unknown` = the count is not known: no idle claim). -> the review, or None."""
    p = Path(runs) / STATE; st = _load(p)
    if open_issues is None or now - st["last"] < EVERY_S: return None
    st["last"] = now
    w = working if isinstance(working, dict) and not working.get("unknown") and now - (working.get("at") or 0) <= 300 else None
    r = review(open_issues, (w or {}).get("held"), closed)
    try: r["cleaned"] = clean(r["stale"], read_issue, write_body, note, log)
    except Exception as e: r["cleaned"] = []; log(f"blockers: clean failed: {type(e).__name__}: {e}")
    if w is not None or not st["roots"]:      # the picker's holds are unknown: the known roots keep their clocks
        st["roots"] = {str(x["n"]): st["roots"].get(str(x["n"]), now) for x in r["roots"]}
        ROOT = lambda x: f"#{x['n']} ({x['why']}) blocks {len(x['blocks'])}"
        new = [x for x in r["roots"] if x["n"] not in st["told"]]
        if new and tell("BLOCKERS (#5067): held issues that hold other work: " + "; ".join(ROOT(x) for x in new[:10]) + ". For each, now: start it, unhold it, close it with evidence, or make ONE owner card with a recommendation, and write 'Hold: <reason>' in its body when it stays held."
                        + (f" Held with no written reason: {', '.join(f'#{n}' for n in r['no_reason'][:15])}." if r["no_reason"] else "")): st["told"] += [x["n"] for x in new]
        late = [x for x in r["roots"] if now - st["roots"][str(x["n"])] >= ROOT_S and x["n"] not in st["alarmed"]]
        if late: alarm("BLOCKER-HELD", "roots", "BLOCKERS (#5067): held for over 24 h while other work waits for them, no fix path: " + "; ".join(ROOT(x) for x in late[:10])); st["alarmed"] += [x["n"] for x in late]
        live = {x["n"] for x in r["roots"]}; st["told"] = [n for n in st["told"] if n in live]; st["alarmed"] = [n for n in st["alarmed"] if n in live]
    ready = max(len(r["ready"]), (w or {}).get("ready") or 0)
    if w is not None and allowed and not w.get("n") and ready:
        st["zero"] = st["zero"] or now
        if now - st["zero"] >= ZERO_S and not st["zero_told"]:
            held = ", ".join(f"{len(v)} {k}" for k, v in (w.get("held") or {}).items() if v)
            alarm("LANES-ZERO", "lanes", f"LANES ZERO (#5067): {allowed} allowed, 0 working for {int((now - st['zero']) // 60)} min, {w.get('ready') or 0} startable, {len(r['ready'])} marked ready with no open blocker" + (f"; the picker holds {held}" if held else "")); st["zero_told"] = True
    elif w is not None: st["zero"], st["zero_told"] = None, False
    if r["share"] > SHARE_PCT and not st["share_told"]: alarm("BLOCKED-SHARE", "backlog", f"BLOCKED SHARE (#5067): {len(r['blocked'])} of {r['total']} open issues are blocked ({r['share']}%, line {SHARE_PCT}%), {r['free']} are free"); st["share_told"] = True
    elif r["share"] <= SHARE_PCT: st["share_told"] = False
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
