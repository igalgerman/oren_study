"""#5067/#5068 area (h) (owner, 21 Dec 2026: "ONE deterministic tree-check script over ALL open issues, run by the watchdog every pass and by CI"): every open issue must stand in the TREE.
Pure classifier check(): every open issue gets exactly ONE state class (the counts add up to the open count), and the faults are the ways an issue is left OUT of the tree:
  no-state          no state label at all (ready / blocked / manual / later / hand / running / waiting for someone / a Blocked-by / a batch / an open PR / a system list)
  blocker-closed    'Blocked by' names an issue known closed            blocker-missing  names a number that is no open issue, no open PR and no closed issue AFTER a live read (an unconfirmed number is only listed)
  cycle             Blocked-by cycle (also an issue that blocks itself)
  dead-root         a blocker with nothing above it that nobody owns: no running/ready state, no owner card, no open PR, no written reason, no future date (COUNTED only: the 'held' / 'chain' rules of stuck_ladder alarm it)
  ready-unpickable  `ready-for-agent` together with blocked / later / manual / hand (no lane takes it) or a list mark (rolling-list; not-a-task on a list title), or with no lane label or no model label (the runner would start it as `core` on its default model: the labels
                    the filing rule would have given are missing). The acceptance gate, an untrusted author and the day cap are not looked at here (runner.gate / trust / run_cap alarm them)
  batch-orphan      a member whose batch is no longer open, or an open batch that lists a closed member     batch-duplicate  a member listed by two open batches
  manual-no-card, later-old   label_rules.findings (area c; COUNTED only: the 'labels' rule of stuck_ladder alarms them)
  no-files          a blocked task, or an open blocker, that names no file (g4): the groomer cannot tell whether it shares a part with its blocker, so it cannot split it. COUNTED only, no ladder item, no alarm, and it never
                    makes the issue "outside the tree" (a weakness, not a lost issue). The groomer's guessed Files line (guess_files.py) counts as naming files; the printed numbers say how many hold such a guess.
System items (rolling lists, pinned mailboxes, epics) are their own class and are never faulted for a missing lane label. Reused, not copied: blocker_hygiene (Blocked-by reading, live_edges, has_reason,
never_blocks), label_rules (open_cards, findings, future_plan), batch_lists (members, batch_map, named_batch), no_lane (the label names). The self-heal is stuck_ladder's rule `tree` (one ladder item per fault).
A list that is not complete, or a read that failed, gives {unknown: True}: never a clean tree and never a fault. The tree prints each issue once (first blocker = its parent, the other blockers refer to it).
State file .runs/tree_state.json (the board and board_check read the same numbers): {at, total, outside, counts, faults, unconfirmed, live} or {at, unknown, why}. A bad file starts again (one more live read).
By hand: python3 tools/runner/tree_check.py [--json] [--gh | --cache FILE] [--runs DIR]   exit 0 clean, 1 faults, 2 not readable or incomplete (unknown flag = 2). Test: test_tree_check.py"""
import json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blocker_hygiene as BH, label_rules as LR, batch_lists as BL, no_lane as NL, guess_files as GF

STATE = "tree_state.json"
CLASSES = ("system", "running", "hand", NL.OWNER_STEP, "later", "batch", "blocked", "ready", "waiting", "pr", "no-state")
FAULTS = ("no-state", "blocker-closed", "blocker-missing", "cycle", "dead-root", "ready-unpickable", "batch-orphan", "batch-duplicate", "manual-no-card", "later-old", "no-files", "blocked-bare")
COUNT_ONLY = ("dead-root", "manual-no-card", "later-old", "no-files")      # alarmed by stuck_ladder's `held` / `chain` / `labels`: the tree only counts them
TEXT = {"no-state": "has no state label", "blocker-closed": "names a closed blocker", "blocker-missing": "names a blocker that does not exist", "cycle": "is in a Blocked-by cycle",
        "dead-root": "is a root blocker nobody owns", "ready-unpickable": "is ready but no lane takes it", "batch-orphan": "is a batch orphan", "batch-duplicate": "is listed by two open batches",
        "manual-no-card": "is manual with no owner card", "later-old": "has been later for over 7 days", "no-files": "is a blocked task or a blocker that names no file",
        "blocked-bare": "is marked blocked with no live blocker, no written reason and nothing waiting on it"}
NOT_OUTSIDE = ("no-files",)      # a weakness of the text, not a lost issue: the board's "outside the tree" number stays as it was
LADDER = {"no-state": ("tree_fix", "line"), "blocker-closed": ("tree_fix", "line"), "blocker-missing": ("tree_fix", "line"), "ready-unpickable": ("tree_fix", "line"),
          "cycle": ("line",), "batch-orphan": ("line",), "batch-duplicate": ("line",), "blocked-bare": ("line",)}      # blocked-bare: the daily groomer owns the label (review of 5089)      # which edge or batch member is wrong is a judgement: ONE line to the orchestrator, never an automatic edit
NEXT = {"no-state": "give it a state label (the inbox triages `needs-triage`)", "blocker-closed": "remove the closed number from its 'Blocked by' line", "blocker-missing": "remove or correct the number in its 'Blocked by' line",
        "ready-unpickable": "give it a lane and a model label, or take off the label that holds it", "cycle": "decide which Blocked-by line is wrong and edit it by hand",
        "batch-orphan": "put the member back to ready-for-agent or into a live batch, or close the dead batch entry", "batch-duplicate": "keep the member in ONE batch",
        "blocked-bare": "write its reason (Hold: ...) or take the `blocked` label off"}
TRIAGE = "needs-triage"      # docs/agents/triage-labels.md: the inbox gives it a P-level, an Acceptance list and a lane, then swaps it for ready-for-agent
STATE_LABELS = frozenset(("ready-for-agent", "blocked", *NL.WAIT_STATES, BH.AUTO, "later", "in-progress", "owner-worker", NL.HAND, NL.OWNER_STEP))
WAIT_LABELS = ("needs-triage", "needs-info", "ready-for-human", "needs-orchestrator", "parked-final")
OWNER_TASK = re.compile(r"(?i)^Owner task:.*?\bissue #?(\d+)")      # 'Owner task: Do issue 5067 ...': a running owner worker holds issue 5067, which has no label of its own
FRESH_S, LIVE_S, READS_MAX = 600, 3600, 5
PRIO = re.compile(r"^P[0-3]$")

def _title(i): return str(i.get("title") or "")
def _prio(L): return next((p for p in sorted(L) if PRIO.match(p)), "P2")
def _fmt_p(v): v = str(v); return v if v.upper().startswith("P") else f"P{v}"

def issue_nums(p):
    """The issues an open PR belongs to: its lane/<n> branch, a Fixes/Closes #n in its body, the closing references (conflicts.issue_of's rule, without its imports)."""
    out = {int(m[1]) for m in [re.match(r"^lane/(\d+)(?:-\d+)?$", str(p.get("headRefName") or ""))] if m}
    out |= {int(x) for x in re.findall(r"(?i)\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+#(\d+)\b", str(p.get("body") or ""))}
    out |= {int(c["number"]) for c in p.get("closingIssuesReferences") or [] if isinstance(c, dict) and isinstance(c.get("number"), int)}
    return out

def _sccs(nodes, edges):
    """Strongly connected components of size > 1 (iterative Tarjan), plus every self-edge as its own one-member component. -> sorted list of sorted lists."""
    idx, low, on, st, out, c = {}, {}, set(), [], [], [0]
    for s in sorted(nodes):
        if s in idx: continue
        work = [(s, iter(edges.get(s, ())))]; idx[s] = low[s] = c[0]; c[0] += 1; st.append(s); on.add(s)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in idx: idx[w] = low[w] = c[0]; c[0] += 1; st.append(w); on.add(w); work.append((w, iter(edges.get(w, ())))); break
                if w in on: low[v] = min(low[v], idx[w])
            else:
                work.pop()
                if work: low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == idx[v]:
                    comp = []
                    while True:
                        w = st.pop(); on.discard(w); comp.append(w)
                        if w == v: break
                    if len(comp) > 1: out.append(sorted(comp))
    return sorted(out)

def _raises(issues, cards):
    """The owner's priority rule (unblock_priority.raises, built on its own branch): {number: {from, to, blocks, why}}. Not there yet, or failing = no raise is shown."""
    try:
        import unblock_priority as UP
        r = UP.raises(issues, cards if cards is not None else ()) if UP.on() else {}; return r if isinstance(r, dict) else {}
    except Exception: return {}

def check(open_issues, closed=(), cards=None, open_prs=(), now=None, complete=True, live=None, since=None, raises=None, claimed=()):
    """The whole tree, pure. open_issues = the FULL open list (complete=False: unknown); closed = numbers known closed; cards = the issue numbers with an open owner card or question (None = not known: no manual /
    dead-root claim about cards); open_prs = open PR dicts; live = {number: 'CLOSED' | 'OPEN' | 'MISSING'} the caller confirmed by a live read; since = label_rules' {(n, label): epoch}; raises = the priority rule's answer
    (None = ask unblock_priority); claimed = tasks Codex holds with a live claim (never ready-unpickable, #6798). ->{unknown, why, total, counts: {class: n}, class_of, faults: {fault: [{n, why, labels, title, ...}]}, outside, unconfirmed: {n: [blockers]}, tree: {roots, standalone}, prio}."""
    if not complete or not isinstance(open_issues, list): return {"unknown": True, "why": "the open list is not complete" if isinstance(open_issues, list) else "the open list could not be read"}
    now = time.time() if now is None else now
    by = {i["number"]: i for i in open_issues if isinstance(i, dict) and isinstance(i.get("number"), int) and str(i.get("state", "OPEN")).upper() == "OPEN"}
    closed, live, cards = set(closed or ()), live or {}, cards if cards is None else set(cards)
    prs = [p for p in open_prs or [] if isinstance(p, dict) and str(p.get("state", "OPEN")).upper() == "OPEN"]
    pr_nums, pr_of = {p["number"] for p in prs if isinstance(p.get("number"), int)}, set().union(*(issue_nums(p) for p in prs)) if prs else set()
    L = {n: BH.names(i) for n, i in by.items()}
    edges = BH.live_edges(by)
    bm = {n: b for n, b in BL.batch_map(list(by.values())).items() if b["number"] in by}      # member -> its OPEN batch
    batches = [i for i in by.values() if BL.is_batch(i)]
    faults, unconfirmed = {f: [] for f in FAULTS}, {}
    def add(f, n, why, **kw): faults[f].append({"n": n, "why": why, "labels": sorted(L[n]), "title": _title(by[n])[:90], **kw})
    # ---- the one class of each issue
    cls = {}
    held = {int(m[1]) for n, i in by.items() if L[n] & set(BH.RUNS_NOW) for m in [OWNER_TASK.match(_title(i))] if m}
    for n, i in by.items():
        l = L[n]
        if not NL.is_task(i): c = "system"
        elif l & set(BH.RUNS_NOW) or (n in held and not l & STATE_LABELS and not edges[n]): c = "running"
        elif NL.HAND in l: c = "hand"
        elif NL.OWNER_STEP in l: c = NL.OWNER_STEP
        elif "later" in l: c = "later"
        elif "ready-for-agent" not in l and (n in bm or BL.named_batch(i) in by): c = "batch"
        elif edges[n] or NL.held(l) or BH.AUTO in l: c = "blocked"      # #6594: this class = not startable
        elif "ready-for-agent" in l: c = "ready"
        elif l & set(WAIT_LABELS): c = "waiting"
        elif n in pr_of: c = "pr"
        else: c = "no-state"
        cls[n] = c
    counts = {c: sum(1 for v in cls.values() if v == c) for c in CLASSES}
    # ---- faults
    for n in sorted(by):
        if cls[n] == "no-state": add("no-state", n, "no state label, no Blocked-by, no batch, no open PR")
        if cls[n] == "blocked" and "blocked" in L[n] and "ready-for-agent" not in L[n] and not edges[n] and not BH.has_reason(by[n]) and not by[n].get("comments_cut") and not any(n in edges[m] for m in by):
            add("blocked-bare", n, "the `blocked` label alone: no live blocker, no written reason, nothing waits on it")      # review of 5089: the tree called it clean
        l, i = L[n], by[n]
        mark_on = sorted(l & {NL.LIST, NL.NOT_TASK} if NL.NOT_TASK_TITLE.match(_title(i)) else l & {NL.LIST})      # a promoted list that kept its mark
        if "ready-for-agent" in l and mark_on: add("ready-unpickable", n, f"ready-for-agent together with the list mark {', '.join(mark_on)}: it counts as no task")
        if "ready-for-agent" in l and cls[n] not in ("system", "running") and n not in claimed:
            hold = sorted(l & (NL.HELD | {"later", NL.OWNER_STEP, NL.HAND}))
            if hold: add("ready-unpickable", n, f"ready-for-agent together with {', '.join(hold)}: no lane starts it")
            elif cls[n] == "ready":
                need = [k for k, miss in (("lane", not l & {"core", "pack", "review"}), ("model", not any(x.startswith("model:") for x in l))) if miss]
                if need: add("ready-unpickable", n, f"ready-for-agent with no {' and no '.join(need)} label (the runner would start it as core on its default model)", need=need)
        named = [b for b in dict.fromkeys(BH.in_line(i.get("body"))) if b != n and b not in by and b not in pr_nums]
        for kind, test in (("blocker-closed", lambda b: b in closed or live.get(b) == "CLOSED"), ("blocker-missing", lambda b: live.get(b) == "MISSING")):
            bs = [b for b in named if test(b)]
            if bs: add(kind, n, f"'Blocked by' names {', '.join(f'#{b}' for b in bs)} ({'closed' if kind == 'blocker-closed' else 'no such issue'})", blockers=bs)
        rest = [b for b in named if b not in closed and b not in live]
        if rest: unconfirmed[n] = rest
    for n in sorted(by):      # blocking itself: in_line sees it, live_edges drops it
        if n in BH.in_line(by[n].get("body")): add("cycle", n, "'Blocked by' names itself", cycle=[n])
    comps = _sccs(set(by), edges)
    for comp in comps:
        for x in comp: add("cycle", x, "Blocked-by cycle: " + " -> ".join(f"#{y}" for y in comp + [comp[0]]), cycle=comp)
    dep = {}
    for n, bs in edges.items():
        for b in bs: dep.setdefault(b, []).append(n)
    for r in sorted(dep):
        if edges[r]: continue
        l, i = L[r], by[r]
        owned = cls[r] in ("running", "hand", "waiting", "pr", "batch") or (cls[r] == "ready" and not any(f["n"] == r for f in faults["ready-unpickable"])) or (cls[r] == NL.OWNER_STEP and (cards is None or r in cards)) \
            or (cards is not None and r in cards) or r in pr_of or BH.has_reason(i) or LR.future_plan(i, now)
        if not owned: add("dead-root", r, f"holds {len(dep[r])} issue(s): {', '.join(f'#{x}' for x in sorted(dep[r])[:6])}; no owner, PR, card, reason or date", blocks=sorted(dep[r]))
    for f in LR.findings(list(by.values()), cards, now, since or {}):
        add("manual-no-card" if f["rule"] == LR.RULE_MANUAL else "later-old", f["n"], f["reason"])
    members = {}
    for b in batches:
        for m in BL.members(b) - {b["number"]}: members.setdefault(m, []).append(b["number"])
    for m, bs in sorted(members.items()):
        if m in by and len(bs) > 1: add("batch-duplicate", m, f"listed by open batches {', '.join(f'#{x}' for x in sorted(bs))}", batches=sorted(bs))
        if m in closed: add("batch-orphan", min(bs), f"batch lists closed member #{m}", member=m)
    for n, i in sorted(by.items()):
        nb = BL.named_batch(i)
        if nb is None or nb in by or L[n] & {"ready-for-agent", "in-progress", NL.OWNER_STEP} or cls[n] in ("system", "running"):
            continue
        if cls[n] == "blocked" and (edges[n] or BH.has_reason(by[n])):
            continue
        add("batch-orphan", n, f"its comment says 'In batch #{nb}', but that batch is not open", batch=nb)
    lack = GF.lacking(lambda x: f"{_title(by[x])}\n{by[x].get('body') or ''}", {n: bs for n, bs in edges.items() if bs})
    for x, roles in sorted(lack.items()):
        add("no-files", x, ("blocked task" if "blocked task" in roles else "open blocker") + " names no file" + (f" (holds {', '.join(f'#{y}' for y in sorted(dep.get(x, ()))[:6])})" if x in dep else ""), roles=sorted(roles))
    holders = {x for n, bs in edges.items() if bs for x in (n, *bs)}
    files_info = {"blocked": sum(1 for r in lack.values() if "blocked task" in r), "blockers": sum(1 for r in lack.values() if "blocker" in r), "guessed": sum(1 for x in holders if GF.is_guessed(by[x].get("body")))}
    faults = {f: sorted(v, key=lambda e: (e["n"], e["why"])) for f, v in faults.items() if v}
    outside = sorted({e["n"] for f, v in faults.items() if f not in NOT_OUTSIDE for e in v})
    # ---- the tree: first live blocker = parent; a node with no parent is a root; what a cycle holds starts from its lowest member
    kids, also = {}, {}
    for n, bs in edges.items():
        if bs: kids.setdefault(bs[0], []).append(n)
        for b in bs[1:]: also.setdefault(b, []).append(n)
    seen = set()
    def node(n):
        seen.add(n)
        return {"n": n, "class": cls[n], "p": _prio(L[n]), "title": _title(by[n])[:80], "kids": [node(k) for k in sorted(kids.get(n, ())) if k not in seen], "also": sorted(also.get(n, ()))}
    tops = [n for n in sorted(by) if not edges[n]]
    roots = [node(n) for n in tops if kids.get(n) or also.get(n)]
    alone = [n for n in tops if n not in seen]
    ring = {x for comp in comps for x in comp}
    for n in sorted(by, key=lambda x: (x not in ring, x)):      # what a cycle holds starts from its lowest member; the rest of the leftovers hang below it
        if n not in seen and n not in alone: roots.append({**node(n), "cycle": n in ring})
    pr = raises if raises is not None else _raises(open_issues, cards)
    prio = {n: {"from": v.get("from"), "to": v.get("to"), "why": v.get("why")} for n, v in pr.items() if n in by and isinstance(v, dict)}
    return {"unknown": False, "total": len(by) - counts["system"], "open": len(by), "counts": counts, "class_of": cls, "faults": faults, "outside": outside, "unconfirmed": unconfirmed,
            "tree": {"roots": roots, "standalone": alone}, "prio": prio, "files": files_info, "carded": sorted(cards & set(by)) if cards else [], "own_p": {n: _prio(L[n]) for n in by}, "titles": {n: _title(by[n])[:80] for n in by}}

def _pline(r, n):
    own, p = r.get("own_p", {}).get(n, "P2"), (r.get("prio") or {}).get(n)
    if n in (r.get("carded") or ()): return f"{own} card"      # it waits on the owner: his card, not a raise
    return f"{own}->{_fmt_p(p.get('to'))} ({str(p.get('why') or '')[:60]})" if p else own

def split_line(runs, now):
    """One line about the groomer's splits of the last 7 days (split_blocked.totals, built on its own branch): '' while that module or function is not there or fails."""
    try:
        import split_blocked as SB
        t = SB.totals(runs, now, days=7)
        return f"Groomer splits, 7 days: {t.get('splits', 0)} split(s), {t.get('prs_saved', 0)} PR(s) saved, {t.get('prs_added', 0)} added, {t.get('refused_cost', 0)} refused for cost" if isinstance(t, dict) else ""
    except Exception: return ""

def render(r, extra=""):
    """The whole tree as text: the counts per class, the faults, then every issue once (root -> children, indented); an issue with several blockers is a child of the first and referenced under the others."""
    if r.get("unknown"): return f"Task tree: UNKNOWN ({r.get('why')}); nothing is claimed."
    out = [f"Task tree: {r['total']} open tasks, {len(r['outside'])} outside the tree", "Per class: " + ", ".join(f"{c} {r['counts'][c]}" for c in CLASSES if r["counts"].get(c))]
    out += [f"Fault {f} ({len(v)}{', counted only' if f in COUNT_ONLY else ''}): " + ", ".join(f"#{e['n']}" for e in v[:12]) + (f" +{len(v) - 12} more" if len(v) > 12 else "") for f, v in r["faults"].items()]
    fi = r.get("files")
    if fi: out.append(f"Names no file (counted only): {fi['blocked']} blocked task(s), {fi['blockers']} open blocker(s); {fi['guessed']} of the tasks in a block chain hold a groomer-guessed file list")
    if extra: out.append(extra)
    if r["unconfirmed"]: out.append("Unconfirmed blocker numbers (no live read yet): " + ", ".join(f"#{n}->" + "/".join(f"#{b}" for b in bs) for n, bs in sorted(r["unconfirmed"].items())[:10]))
    flag = {n: ",".join(f for f, v in r["faults"].items() for e in v if e["n"] == n) for n in r["outside"]}
    def line(n, d, extra=""): return f"{'  ' * d}#{n} [{r['class_of'][n]}] {_pline(r, n)} {r['titles'][n]}" + (f"  !! {flag[n]}" if n in flag else "") + extra
    def walk(x, d):
        out.append(line(x["n"], d, "  (cycle: starts here)" if x.get("cycle") else ""))
        out.extend(f"{'  ' * (d + 1)}-> #{k} also waits on #{x['n']} (shown under its first blocker)" for k in x["also"])
        for k in x["kids"]: walk(k, d + 1)
    out.append("Trees (a blocker, then what waits for it):")
    for x in r["tree"]["roots"]: walk(x, 1)
    out.append("Not blocked and blocking nothing:")
    out += [line(n, 1) for n in r["tree"]["standalone"]]
    return "\n".join(out)

def state_of(r, now, live=None):
    """What the state file holds (the board reads total and outside, the ladder the faults)."""
    if r.get("unknown"): return {"at": now, "unknown": True, "why": r.get("why")}
    return {"at": now, "total": r["total"], "outside": len(r["outside"]), "counts": r["counts"], "faults": r["faults"], "unconfirmed": {str(k): v for k, v in r["unconfirmed"].items()}, "live": live or {}, "files": r.get("files")}

def load_state(runs, now, max_age=FRESH_S):
    """The state file when it is fresh and says something (not unknown), else None. The ladder and the board both call this."""
    try: d = json.loads((Path(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    at = d.get("at") if isinstance(d, dict) else None
    if not isinstance(at, (int, float)) or now - at > max_age or d.get("unknown") or not isinstance(d.get("faults"), dict): return None
    return d

def _live_memo(runs, now):
    try: d = json.loads((Path(runs) / STATE).read_text(encoding="utf-8")).get("live") or {}
    except (OSError, ValueError, AttributeError): return {}
    return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 2 and v[0] in ("CLOSED", "OPEN", "MISSING") and isinstance(v[1], (int, float)) and now - v[1] < LIVE_S}

def tick(now, runs, gh, cards, read_state, since=None, open_prs=None, log=lambda t: None, raises=None, claimed=()):
    """One watchdog pass (called by blockers_tick, no step of its own). gh = the shared cache dict (None / not complete = unknown); read_state(n) -> 'CLOSED' | 'OPEN' | 'MISSING' | None (None = the read failed: nothing is concluded).
    A blocker number that is neither open nor known closed is read live (READS_MAX per pass, remembered for an hour) before it can be called closed or missing. Writes the state file. -> the check result."""
    gh = gh if isinstance(gh, dict) else {}
    full = bool(gh.get("open_complete")) and isinstance(gh.get("open"), list)
    shut = {i["number"] for i in gh.get("closed") or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    prs = open_prs if open_prs is not None else [p for p in gh.get("prs") or [] if isinstance(p, dict) and p.get("state") == "OPEN"]
    memo = _live_memo(runs, now)
    if raises is None and full: raises = _raises(gh["open"], cards)      # asked once, not once per check
    kw = dict(closed=shut, cards=cards, open_prs=prs, now=now, complete=full, since=since, raises=raises, claimed=claimed)
    r = check(gh.get("open"), live={int(k): v[0] for k, v in memo.items()}, **kw)
    if not r.get("unknown"):
        todo = sorted({b for bs in r["unconfirmed"].values() for b in bs} - {int(k) for k in memo})[:READS_MAX]
        for b in todo:
            try: s = read_state(b)
            except Exception as e: s = None; log(f"tree: live read of #{b} failed: {type(e).__name__}")
            if s in ("CLOSED", "OPEN", "MISSING"): memo[str(b)] = [s, now]
        if todo: r = check(gh.get("open"), live={int(k): v[0] for k, v in memo.items()}, **kw)
    try: p = Path(runs) / STATE; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(state_of(r, now, memo)), encoding="utf-8")
    except OSError: pass
    return r

# ---------- #5344: the one "not a task" mark ----------
MARKS_MAX = 10      # per pass

def unmarked(open_issues):
    """The open issues that are not a task and do not carry `not-a-task` yet."""
    return sorted(i["number"] for i in open_issues or [] if not NL.is_task(i) and NL.NOT_TASK not in BH.names(i))

def _still_no_task(n, gh, repo):
    """The issue read live: the cached list may be older than a promotion (ready-for-agent), and a mark would hide that task. An unreadable answer marks nothing."""
    rc, out = gh("api", f"repos/{repo}/issues/{n}")
    try: return rc == 0 and not NL.is_task(json.loads(out))
    except (ValueError, AttributeError): return False

def mark(open_issues, gh, repo, limit=MARKS_MAX, log=lambda t: None):
    """gh(*args) -> (rc, out). Adds the label by REST (GitHub creates a missing label). -> the numbers marked."""
    done = [n for n in unmarked(open_issues)[:limit] if _still_no_task(n, gh, repo) and gh("api", "-X", "POST", f"repos/{repo}/issues/{n}/labels", "-f", f"labels[]={NL.NOT_TASK}")[0] == 0]
    if done: log(f"tree: marked {NL.NOT_TASK}: " + ", ".join(f"#{n}" for n in done))
    return done

# ---------- by hand and CI: read only ----------
def _gh_json(args):
    import runner as R      # the one gh door (privacy scrub, hidden window); imported only here: the check itself stays pure
    rc, out = R.gh(*args)
    if rc: raise OSError((out or "gh failed").strip()[:200])
    return json.loads(out)

def _from_gh(limit=1000):
    """The open list, the last closed numbers and the open PRs from GitHub (read only). The list is complete only when it is shorter than the limit."""
    o = _gh_json(["issue", "list", "--state", "open", "--limit", str(limit), "--json", "number,title,body,labels,comments,state"])
    cl = _gh_json(["issue", "list", "--state", "closed", "--limit", "300", "--json", "number,title,state"])
    pr = _gh_json(["pr", "list", "--state", "open", "--limit", "200", "--json", "number,headRefName,body,state,closingIssuesReferences"])
    return {"open": o, "open_complete": len(o) < limit, "closed": cl, "prs": pr}

def _read_live(n):
    """'CLOSED' | 'OPEN' | 'MISSING' | None for one number, by the REST issues API (it answers for a PR number too)."""
    import runner as R
    return read_state(*R.gh("api", f"repos/{R.REPO}/issues/{n}", "--jq", ".state"))

def read_state(rc, out):
    """Pure: the answer of one REST state read. MISSING only when GitHub itself said HTTP 404 (not found) or HTTP 410 (deleted); any other failure says nothing
    (review of 5089: a bare "404" can be part of a URL or an issue number in a network error)."""
    s = (out or "").strip().upper()
    return s if rc == 0 and s in ("OPEN", "CLOSED") else "MISSING" if rc != 0 and re.search(r"\bHTTP 4(?:04|10)\b", s) else None

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="tree_check.py", add_help=True)
    ap.add_argument("--json", action="store_true"); ap.add_argument("--gh", action="store_true", help="read GitHub, not the cache"); ap.add_argument("--cache", help="a gh cache file (skips the freshness test)")
    ap.add_argument("--runs", help="the .runs folder (default RUNNER_RUNS or ./.runs next to this file)")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return 2 if e.code else 0
    now = time.time(); runs = Path(a.runs or os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
    try:
        if a.gh: g, src = _from_gh(), "GitHub"
        else:
            p = Path(a.cache) if a.cache else runs / "gh_cache.json"; g = json.loads(p.read_text(encoding="utf-8")); src = f"cache {p.name}"
            if not a.cache and now - float(g.get("ts") or 0) > 900: g, src = _from_gh(), "GitHub (the cache is older than 15 min)"
    except (OSError, ValueError, TypeError, KeyError) as e:
        print(f"Task tree: UNKNOWN (could not read the issues: {str(e)[:120]}); nothing is claimed."); return 2
    shut = {i["number"] for i in g.get("closed") or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    opn = [i for i in g.get("open") or [] if isinstance(i, dict)]
    prs = [p for p in g.get("prs") or [] if isinstance(p, dict) and p.get("state") == "OPEN"]
    kw = dict(closed=shut, cards=None, open_prs=prs, now=now, complete=bool(g.get("open_complete")))
    r = check(opn, **kw)
    if not r.get("unknown") and not (a.cache or src.startswith("cache")):
        live = {b: s for b in sorted({b for bs in r["unconfirmed"].values() for b in bs})[:30] if (s := _read_live(b))}
        if live: r = check(opn, live=live, **kw)
    print(json.dumps({k: v for k, v in r.items() if k not in ("tree", "titles", "own_p")}, ensure_ascii=False) if a.json else f"(source: {src}; owner cards unknown: manual and dead-root are not judged by cards)\n" + render(r, split_line(runs, now)))
    return 2 if r.get("unknown") else 1 if r["outside"] else 0

if __name__ == "__main__": sys.exit(main())
