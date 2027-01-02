"""#5067/#5068 area (f) (owner 21 Dec 2026, 18:20 and 18:25): any item stuck longer than X is UNBLOCKED BY ITSELF. One rule table (config.toml [stuck], minutes per rule, the owner
can change the numbers), ONE deterministic check per watchdog pass (no model call, no new GitHub read: the facts come from the shared gh cache and the state files), and for every
stuck item a LADDER: an automatic action first (at most `tries` = 2 per item, the second only after the rule's limit passed again, capped by `retry_min`), each logged in one line on the
item (what was done, the result); only when the actions did not help ONE alarm (STUCK-ITEM, to the inspector, who hands it to the orchestrator; the owner only through an existing owner card).
The alarm names the item, the reason, the time stuck and the next action; it clears itself when the item is resolved. (The older stuck.py is #280: issues with no live state.)
Rules (key -> limit key -> ladder: first rung, second rung):
  idle        10   worker tab idle with open items in its progress file      continue (the keep-going follow-up) -> restart (the tab, from its progress file)
  stalled     45   running, no commit / PR / progress-file change            status (ask for a status + progress update) -> restart (only when the tab is not busy)
  pr_green   120   PR green and reviewed, not merged                         merge_gate (settle the review log first, then card_now: the merge-OK card or the approver; a PR the approver approved: the existing merge function, its guard decides) -> again; its alarm names the gate
  pr_red      60   PR red, or its review start refused / failed, no fix run   fix_round (red_stale's resume; a refused review: clear its review-gap mark so the existing start runs again) -> again
  ready_free  15   lane allowed, ready and free issue, nothing started       pass (a runner pass; every gate stays) -> pass again; NO alarm of its own (idle_kind.check is the ONE idle alarm)
  held      1440   a held root blocker that holds others, no fix path        a line to the inbox (the inbox owns release, #6445)
  chain       60   a Blocked-by chain with no startable root                 line (it names the deepest root)
  card      1440   owner card unanswered                                     remind (the existing reminder path, only when none was sent); never an alarm, never a block
  (the groomer: groom_health.py re-runs it once and raises GROOM-FAILED; not this table)
  labels      60   `manual` with no owner card, `later` over 7 days (area c)  line (one line to the orchestrator) -> alarm
  tree        30   an issue left OUT of the task tree (tree_check.py): no state, closed or missing blocker, ready but unpickable, batch orphan or duplicate, Blocked-by cycle. ONE item per fault class (tree:<fault>), its issues listed:
                   tree_fix (closed / missing number off its line: blocker_hygiene.clean; a missing lane or model label: the filing rule's defaults; no state: needs-triage) -> ONE line to the orchestrator; a cycle and a batch fault
                   get only the line (which edge or member is wrong is a judgement). dead-root, manual-no-card and later-old are only COUNTED by the tree: `held`, `chain` and `labels` alarm them. Never an issue guarded here, running or an owner order.
  question    10   a control role tab idle with a question in its tab        reply (ONE msg.py message: 'decide by the written rules or ask the role that decides'; it NEVER approves an action) -> alarm
SAFETY (tests list every case): no action on an issue / PR labelled no-automerge, owner-merge, keep-owner, hold-owner-design, on future plans (797, 1035, 1332), on the cutover (796) or on work the
owner said 'not now' to: those get ONE line (never an action, never an alarm), except a PR held by his 'not now', which gets nothing (#3952); `waiting` (budget zero, week used up, token ceiling, governor 0 lanes) is not stuck; a source that could not be read
gives no claim and no action (and the item stays: it is not 'resolved' by a blind spot); frozen = nothing; `act = false` only records what it would do; at most `max_actions` actions per minute since the last pass (a slow PC runs a pass
every 10-15 min, not every minute: the cap grows with the gap, at most 15 minutes' worth, so the newest item is not starved behind older ones).
A real permission dialog of the harness is never answered: only reported, for a role tab and for a worker tab (stuck_wire.safe_tab reads the tab again before every send or restart). Pure: candidates(), findings(), ask_of(), tick() with every effect passed in.
State .runs/stuck_ladder.json {at, items: {key: {first, tries, last, alarmed, told, dry}}} (at = the last pass): a missing or bad file starts the clocks again."""
import json, re, time
from pathlib import Path
import tree_check as TC

STATE = "stuck_ladder.json"
REFUSED_KEEP_S = 21600      # a refused review start: the action clears the mark that shows it, so the item is gone until the next refusal; its tries are kept 6 h per PR head (two tries, then the ONE alarm)
IDLE_KEEP_S = 7200      # a worker that went on after an action and stops again within this time keeps its tries (no endless nudging: restart, then the ONE alarm)
DEFAULTS = {"idle_min": 10, "stalled_min": 45, "pr_green_min": 120, "pr_red_min": 60, "ready_free_min": 15, "held_min": 1440, "chain_min": 60, "card_min": 1440, "labels_min": 60,
            "tree_min": 30, "question_min": 10, "tries": 2, "retry_min": 60, "max_actions": 2, "act": True, "stops": True}      # stops: #6812, wait_labels.stop_pass
LIMIT = {"idle": "idle_min", "stalled": "stalled_min", "pr_green": "pr_green_min", "pr_red": "pr_red_min", "ready_free": "ready_free_min", "held": "held_min", "chain": "chain_min",
         "card": "card_min", "labels": "labels_min", "tree": "tree_min", "question": "question_min"}
SOURCES = {"idle": ("terms", "gh", "asked"), "stalled": ("terms", "gh", "asked"), "pr_green": ("gh",), "pr_red": ("gh",), "ready_free": ("gh", "working"), "held": ("gh", "working"), "chain": ("gh", "working"),
           "card": ("cards",), "labels": ("labels",), "tree": ("tree",), "question": ("roles",)}
LADDER = {"idle": ("continue", "restart"), "stalled": ("status", "restart"), "pr_green": ("merge_gate", "merge_gate"), "pr_red": ("fix_round", "fix_round"), "ready_free": ("pass", "pass"),
          "held": ("unpark", "line"), "chain": ("line",), "card": ("remind",), "labels": ("line",), "tree": ("tree_fix", "line"), "question": ("reply",)}      # tree: LADDER is the default; each fault names its own (tree_check.LADDER)
NEXT = {"idle": "restart the tab from its progress file, or read the tab (hc read) and say what blocks it", "stalled": "read the tab and its progress file; restart it from the file or replace the worker",
        "pr_green": "run python3 tools/runner/card_now.py <pr>, then see why the merge gate does not close it (card, approver, conflict, behind main)", "pr_red": "start the fix round for the red review, or review it on another provider",
        "ready_free": "read .runs/working.json (what the picker holds and why) and runner.log; start a pass by hand only if it is allowed", "held": "start it, unhold it, close it with evidence, or make ONE owner card",
        "chain": "start the deepest root of the chain or unhold it", "card": "reminder only: the owner answers when he can",
        "labels": "convert the issue to a regular task, or post its owner card", "tree": "see the fault's own next step", "question": "answer the role through msg.py by the written rules, or route it to the inspector"}
NO_ALARM = ("card", "ready_free")      # card: a reminder, never a block; ready_free: its alarm is the ONE idle alarm of idle_kind.check (STARVE / LANES IDLE, area e): no second alarm for one fault
NEVER_LABELS = {"no-automerge", "owner-merge", "keep-owner", "hold-owner-design"}      # an issue / PR with one of these only ever gets a line
NEVER_NUMBERS = {797, 1035, 1332, 796}                  # future plans (797 after cutover, 1035 JARVES move, 1332 epic) and the cutover itself
HARD_STOP = re.compile(r"(?i)\b(money|paid|payment|billing|credit|spend|secret|api[- ]?key|token|password|credential|login|settings?|permissions?|CLAUDE\.md|force[- ]?push|--force|rm\s+-|delete|drop|merge|dismiss|privacy|private|kid|child)")
DIALOG = re.compile(r"(?i)(do you want to (proceed|make this edit|create|run|allow)|esc to cancel|[❯>]?\s*1\.\s*yes\b.*\n?.*\b2\.\s*(yes|no)\b|allow this|permission to (run|use|edit))")
ASKING = re.compile(r"(?i)(\?\s*$|\(y/n\)|\[y/n\]|\bapprove\b|\bapproval\b|\bok to\b|\bokay to\b|\bshall i\b|\bmay i\b|\bwant me to\b|\bpermission\b)")
BOX = set("─╌│┌┐└┘├┤┬┴┼╭╮╰╯ ═║▌▐█")

def rules_of(cfg):
    """The rule table: config.toml [stuck] over DEFAULTS; a value of the wrong type keeps the default. -> dict."""
    c = cfg.get("stuck") if isinstance(cfg, dict) and isinstance(cfg.get("stuck"), dict) else (cfg if isinstance(cfg, dict) else {})
    out = dict(DEFAULTS)
    for k, v in c.items():
        if k not in DEFAULTS: continue
        d = DEFAULTS[k]
        if isinstance(d, bool): out[k] = v if isinstance(v, bool) else d
        elif isinstance(v, (int, float)) and not isinstance(v, bool): out[k] = v
    return out

def limit_s(rule, rules):
    m = rules.get(LIMIT[rule]); return None if m is None or m < 0 else float(m) * 60

def readable(facts):
    """The rules whose sources could all be read this pass (facts['ok'][source] true). An unreadable source gives no claim and no action."""
    ok, only = (facts or {}).get("ok") or {}, (facts or {}).get("only")      # only (#6061): the rules this machine looks after; the others are not read, so their items are never 'resolved' here
    return {r for r, srcs in SOURCES.items() if (only is None or r in only) and all(ok.get(s) is True for s in srcs)}

def guard_of(labels, n):
    """The SAFETY reason why an item may only get a line, else ''."""
    hit = sorted(set(labels or ()) & NEVER_LABELS)
    if hit: return "label " + ", ".join(hit)
    if n in NEVER_NUMBERS: return f"#{n} is a future plan or the cutover"
    return ""

def ask_of(tail):
    """What the last output of a role tab asks. -> ('dialog' | 'question' | '', the asking text). 'dialog' = a permission dialog of the harness (never answered, only reported)."""
    lines = [l.rstrip() for l in str(tail or "").splitlines() if l.strip() and not set(l.strip()) <= BOX]
    last = "\n".join(lines[-8:])
    if DIALOG.search(last): return "dialog", "\n".join(lines[-4:])
    body = [l for l in lines if not re.match(r"^\s*[❯>]\s*$", l) and "for shortcuts" not in l]
    for l in reversed(body[-3:]):
        if ASKING.search(l): return "question", "\n".join(body[-4:])
    return "", ""

TREE_SKIP = {"in-progress", "owner-worker", "owner-order", "owner-now"}
def tree_skip(e):
    """A tree entry the ladder never touches: a guarded issue (NEVER_LABELS, NEVER_NUMBERS), a running one or an owner order."""
    return bool(guard_of(e.get("labels"), e.get("n")) or TREE_SKIP & set(e.get("labels") or ()))

HOLD_LABELS = {"later", "parked-final", "ready-for-human", "needs-info"}      # #6546: put aside on purpose (needs-orchestrator is not: it waits for the orchestrator)
HOLD_LINE = re.compile(r"(?im)^[ \t>*-]*(?:Hold:|Parked\b|Waits for\b)[ \t*]*\S")

def on_purpose(issue, open_nums, now):
    """#6546: why the task is held on purpose ('' = it is not): a hold label, a Hold / Parked / Waits for line, a future Due, an open Blocked by, or `blocked` with a hold comment."""
    import blocker_hygiene as BH, label_rules
    labs, body = BH.names(issue), issue.get("body") or ""
    if labs & HOLD_LABELS: return "label " + ", ".join(sorted(labs & HOLD_LABELS))
    if HOLD_LINE.search(body): return "a hold line in the issue"
    if label_rules.held_on_purpose(body, open_nums, now): return "a future Due or an open blocker"
    if {"blocked", "stuck", "waiting-owner"} & set(labs) and any(BH.COMMENT_HOLD.search((c or {}).get("body") or "") for c in issue.get("comments") or []): return "a hold comment"
    return ""

def command_of(rule, item, kw):
    """#6546: the ONE command that a wake for this item names."""
    n = kw.get("issue") or next(iter(kw.get("issues") or ()), None)
    view = lambda x: f"python3 tools/runner/view.py issue {x}"
    if rule in ("idle", "stalled"): return f"hc read {kw.get('tab')}"
    if rule == "pr_green": return f"python3 tools/runner/card_now.py {kw.get('pr')}"
    if rule == "pr_red":
        if not n: return f"gh pr view {kw.get('pr')} --comments"
        return f"python3 tools/runner/runner.py {n} " + ("--cloud-review" if kw.get("prkind") == "refused" else "--cloud-fix=") + f" --pr={kw.get('pr')}"
    if rule == "ready_free": return "python3 tools/runner/runner.py"
    if rule == "question": return f"python3 tools/runner/msg.py send {item} ANSWER \"<decision>\""
    if n: return view(n)
    ref = re.fullmatch(r"#(\d+)", str(item))
    return view(ref[1]) if ref else f"hc read {item}"

def _item(rule, item, why, since, labels=(), n=None, **kw):
    return {"key": f"{rule}:{item}", "rule": rule, "item": item, "why": why, "since": since, "next": NEXT[rule], "guard": guard_of(labels, n), "cmd": command_of(rule, item, kw), **kw}

def _m(s): return f"{int(s // 60)} min" if s < 7200 else f"{int(s // 3600)} h"

def candidates(facts, rules, now):
    """Every item whose CONDITION holds (the clock not yet judged), only for the rules whose sources were read. since None = the caller's first-seen time. Pure."""
    f, ok, out = facts or {}, readable(facts), []
    if f.get("frozen"): return out
    held_on, queued, L = f.get("on_purpose") or {}, set(f.get("queued") or ()), f.get("lanes") or {}
    full = bool(L) and int(L.get("working") or 0) >= int(L.get("allowed") or 0)
    if "idle" in ok or "stalled" in ok:
        for w in f.get("workers") or []:
            if w.get("state", "running") != "running" or w.get("where", "local") != "local" or w.get("asked") or w.get("pr") or not w.get("tab"): continue
            lab, n, name = w.get("labels") or (), w.get("issue"), f"owner-task-{w.get('issue')}"
            if n in held_on and w.get("status") != "blocked": continue      # #6546: held on purpose: nothing to nudge (an open dialog is still reported)
            if w.get("status") == "blocked":      # a permission dialog of the harness is open: typing into the tab could answer it. Reported at once, never an action; its own key, so it clears when the dialog is gone
                if "stalled" in ok: out.append(_item("stalled", f"{name} dialog", "a permission dialog of the harness is open in the tab (only a person answers it)", None, lab, n, issue=n, tab=w["tab"], no_act=True, immediate=True, next="a person answers the dialog in the tab"))
            elif w.get("status") in ("idle", "done"):
                if "idle" in ok and w.get("open_items") and w.get("idle_s") is not None:
                    out.append(_item("idle", name, f"tab idle {_m(float(w['idle_s']))}, the progress file has open items, no PR", now - float(w["idle_s"]), lab, n, issue=n, tab=w["tab"], keep_s=IDLE_KEEP_S))
            elif "stalled" in ok and w.get("last_change"):
                out.append(_item("stalled", name, "running, no commit, PR or progress-file change", w["last_change"], lab, n, issue=n, tab=w["tab"]))
    for p in f.get("prs") or []:
        r = "pr_green" if p.get("kind") == "green" else "pr_red" if p.get("kind") in ("red", "refused") else ""
        card, own = p.get("card"), set(p.get("labels") or ()) & {"owner-merge", "no-automerge"}      # card: an owner card is open for exactly this head: True / False / None = not known
        if r not in ok or p.get("owner_no") or card is True or (p.get("reason") == "owner card" and card is not False) or (r == "pr_red" and p.get("fix_busy")): continue
        orphan = bool(r == "pr_green" and card is False and own and not p.get("approved"))      # only the owner may merge it and NOBODY asks him (or his yes was given and the merge refused): no action, but ONE alarm, never silence
        labs = set(p.get("labels") or ()) - (own if p.get("approved") or orphan else set())      # the merge approver approved exactly this head: the owner-merge guard no longer hides it (the merge guard still decides)
        guard = guard_of(labs, p.get("n"))
        why = (f"green and reviewed, not merged ({p.get('reason') or 'other'})" + ("; the merge approver approved this head" if p.get("approved") else "") + ("; only the owner may merge it, and no owner card is open for this head" if orphan else "") + (f"; gate: {p['gate']}" if p.get("gate") else "")
               if r == "pr_green" else "the review start was refused or failed: no logged verdict for this head, no review running" if p.get("kind") == "refused" else "red review and no fix run is going")
        refused = p.get("kind") == "refused"
        it = _item(r, f"PR {p['n']}" + (f" review of {str(p.get('head') or '')[:7]}" if refused else ""), why, p.get("since"), (), None, pr=p["n"], issue=p.get("issue"), head=p.get("head"), red=p.get("red"), prkind=p.get("kind"), approved=bool(p.get("approved")), no_act=orphan, keep_s=REFUSED_KEEP_S if refused else 0, **({"next": "make its owner card (python3 tools/runner/card_now.py <pr>), or see why the merge was refused after his yes"} if orphan else {})); it["guard"] = guard or it["guard"]
        it["quiet"] = held_on.get(p.get("issue")) or ("its fix round waits for a free lane" if r == "pr_red" and full and p.get("issue") in queued else "")      # #6546: no possible action: no wake
        if orphan: it["cmd"] = f"python3 tools/runner/card_now.py {p['n']}"
        out.append(it)
    L = f.get("lanes") or {}
    if "ready_free" in ok and not L.get("waiting") and int(L.get("allowed") or 0) > int(L.get("working") or 0) and int(L.get("ready") or 0) > 0:
        held = ", ".join(f"{len(v)} {k}" for k, v in (L.get("held") or {}).items() if v)
        out.append(_item("ready_free", "lanes", f"{L.get('allowed')} lane(s) allowed, {L.get('working') or 0} working, {L.get('ready')} ready and free issue(s) not started" + (f"; the picker holds {held}" if held else ""), None))
    for r in f.get("roots") or []:
        if "held" not in ok: break
        if "picker: owner" in str(r.get("why")): continue       # waits for the owner merge-OK, whose card exists: the owner's, not stuck
        it = _item("held", f"#{r['n']}", f"held ({r.get('why')}) and holds {len(r.get('blocks') or [])} issue(s): " + ", ".join(f"#{b}" for b in (r.get("blocks") or [])[:6]), None, r.get("labels") or (), r["n"], issue=r["n"], bare=bool(r.get("bare")), triage=bool(r.get("triage")), ladder=None if r.get("bare") else ("line",))      # only a bare label can be taken off; any other hold gets its ONE line, not two
        out.append(it)
    held_n = {r["n"] for r in f.get("roots") or []}
    for c in f.get("chains") or []:
        if "chain" not in ok: break
        if c.get("startable") or c["root"] in held_n: continue
        out.append(_item("chain", f"#{c['root']}", f"{len(c.get('members') or [])} issue(s) wait in a Blocked-by chain whose root #{c['root']} cannot start", None, c.get("labels") or (), c["root"], issue=c["root"]))
    for c in f.get("cards") or []:
        if "card" in ok and c.get("age_s") is not None: out.append(_item("card", c["ref"], "the owner card is unanswered", now - float(c["age_s"]), (), None, key_card=c.get("key"), reminded=bool(c.get("reminded"))))
    lab = f.get("labels") or {}
    if "labels" in ok:
        for why, k in (("`manual` with no open owner card", "manual_no_card"), ("`later` for over 7 days", "later_old")):
            xs = [(x.get("n"), x.get("since"), x.get("labels") or ()) if isinstance(x, dict) else (x, None, ()) for x in lab.get(k) or []]
            for n, since, labs in xs:      # a guarded issue keeps its own item (its ONE line, never an alarm)
                if guard_of(labs, n): out.append(_item("labels", f"#{n}", why, since, labs, n, issue=n))
            rest = [(n, since) for n, since, labs in xs if not guard_of(labs, n)]
            if rest:      # review of 5082: ONE item per kind that lists the issues, never one line and one alarm per issue
                known = [s for _, s in rest if s is not None]
                out.append(_item("labels", k, f"{len(rest)} issue(s) {why}: " + ", ".join(f"#{n}" for n, _ in rest[:12]) + (" ..." if len(rest) > 12 else ""), min(known) if len(known) == len(rest) else None, (), None, issues=[n for n, _ in rest]))
    if "tree" in ok:
        for fault, ents in ((f.get("tree") or {}).get("faults") or {}).items():
            if fault in TC.COUNT_ONLY or fault not in TC.LADDER: continue
            ents = [e for e in ents if not tree_skip(e)]      # guarded, running or owner-order issues are only counted by the tree: never an action, never in the alarm
            if not ents: continue
            nums = [e["n"] for e in ents]
            out.append(_item("tree", fault, f"{len(ents)} open issue(s) where the tree says: {TC.TEXT[fault]}: " + ", ".join(f"#{n}" for n in nums[:8]) + (f" (+{len(nums) - 8} more)" if len(nums) > 8 else ""), None, (), None,
                             fault=fault, issues=nums, fix=[e for e in ents if not HARD_STOP.search(str(e.get("title") or ""))], ladder=TC.LADDER[fault], next=TC.NEXT[fault]))      # one item per fault class (a stable key: ONE alarm); the repair keeps its tries per issue (stuck_wire.tree_fix)
    if "question" in ok:
        for r in f.get("roles") or []:
            kind, text = ask_of(r.get("tail"))
            if not kind or not r.get("name"): continue
            idle = float(r.get("idle_s") or 0)
            if kind == "question" and r.get("status") not in ("idle", "done"): continue
            hard = kind == "dialog" or bool(HARD_STOP.search(text))      # never answered by the watchdog: no action, straight to the alarm (a dialog at once)
            out.append(_item("question", r["name"], "a permission dialog of the harness is open (only a person answers it)" if kind == "dialog" else "idle, its last output asks a question" + (" that names a hard stop" if hard else ""),
                             now - idle, (), None, ask=kind, text=text, tab=r.get("addr") or r["name"], no_act=hard, immediate=kind == "dialog"))
    return out

def findings(facts, rules, now, first=None):
    """-> [{key, rule, item, why, since, next, guard, ...}] the candidates whose limit has passed (since = its own time, else `first[key]`). Sorted oldest first."""
    first, out = first or {}, []
    for c in candidates(facts, rules, now):
        lim = limit_s(c["rule"], rules); lim = 0.0 if lim is not None and c.get("immediate") else lim      # a rule that is off (a negative number) is off for a dialog too
        since = c["since"] if c["since"] is not None else first.get(c["key"])
        if lim is None or since is None or now - since < lim: continue
        out.append({**c, "since": since})
    return sorted(out, key=lambda c: (c["since"], c["key"]))

def _load(p):
    try: d = p if isinstance(p, dict) else json.loads(Path(p).read_text(encoding="utf-8"))      # a dict = the caller's own memory (tests)
    except (OSError, ValueError): d = {}
    it = d.get("items") if isinstance(d, dict) else None
    at = d.get("at") if isinstance(d, dict) else None
    return {"items": {k: v for k, v in (it or {}).items() if isinstance(v, dict)} if isinstance(it, dict) else {}, **({"at": float(at)} if isinstance(at, (int, float)) else {})}

def pass_cap(rules, now, last_at):
    """Actions this pass: max_actions for each whole minute since the last pass, at least 1 minute, at most 15 (first pass: one minute)."""
    mins = 1 if last_at is None else min(15, max(1, int((now - float(last_at)) // 60)))
    return int(rules.get("max_actions", DEFAULTS["max_actions"])) * mins

def _save(p, st):
    if isinstance(p, dict): p.clear(); p.update(st); return
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def alarm_text(f, now, e):
    return (f"STUCK {f['item']} ({f['rule']}): {f['why']}; stuck {_m(now - f['since'])}; {e.get('tries', 0)} automatic action(s) tried: " + " | ".join((e.get("log") or [])[-2:]) + f". Next: {f['next']}. Run: `{f['cmd']}`. Who acts: {'the inspector' if f['rule'] == 'question' else 'the orchestrator (the inspector hands it over)'}.")

def tick(now, runs, facts, rules, acts, alarm, resolve=lambda key: None, note=lambda f, line: None, tell=lambda f, text: None, log=lambda t: None, state_file=None, stop=lambda: False, budget_s=90):
    """One pass. acts = {rung name: fn(finding) -> (ok, one line)} (ok None = could not act safely, still a try); alarm(key, text); resolve(key) when an alarmed item is solved;
    note(finding, line) = the one line on the item; tell(finding, text) = the one line for a guarded item. -> {actions, alarms, resolved, planned, told}.
    Review of 5351: the pass ends early (the rest waits for the next pass, no try counted) once stop() is true (the watchdog abandoned the step) or budget_s have passed;
    the state is saved after every action, so a pass cut in the middle never repeats what it did."""
    p = state_file if isinstance(state_file, dict) else runs if isinstance(runs, dict) else Path(state_file or Path(runs) / STATE); st = _load(p); items = st["items"]; out = {"actions": [], "alarms": [], "resolved": [], "planned": [], "told": []}
    if not isinstance(facts, dict): return out
    if facts.get("frozen"):
        for e in items.values(): e["first"] = now                       # frozen: nothing is done, every clock starts again
        st["at"] = now                                                  # review of 5351: the first pass after a freeze gets no 15 minutes' worth at once
        _save(p, st); return out
    cap = pass_cap(rules, now, st.get("at")); st["at"] = now
    ok = readable(facts); cand = candidates(facts, rules, now); live = {c["key"] for c in cand}
    for c in cand: items.get(c["key"], {}).pop("gone", None); items.setdefault(c["key"], {"first": now, "tries": 0, "last": 0, "alarmed": False, "told": False, "log": []})
    for c in cand:      # review of 5093: a list item (labels) starts its tries again when an issue JOINS it, so a later issue still gets its line and, if nothing helps, the ONE alarm; one that leaves changes nothing
        if c["rule"] not in ("labels", "tree") or "issues" not in c: continue
        e, now_s = items[c["key"]], {n for n in c["issues"]}; was = e.get("issues")
        if c["rule"] == "tree":      # review of 5332: a tree class keeps its tries and its ONE alarm; an issue that joins after its repair was tried gets that repair (below), no second alarm
            if was is not None and now_s - set(was) and e["tries"]: e["rejoin"] = sorted(set(e.get("rejoin") or ()) | (now_s - set(was)))
            e["issues"] = sorted(now_s); continue
        if was is not None and now_s - set(was) and (e["tries"] or e["alarmed"]):
            if e["alarmed"]: resolve(c["key"]); out["resolved"].append(c["key"])
            e.update(tries=0, last=0, alarmed=False); e.pop("dry", None); log(f"stuck: {c['key']} has new issue(s) {sorted(now_s - set(was))}: its tries start again")
        e["issues"] = sorted(now_s)
    for k in [k for k in items if k not in live and k.split(":", 1)[0] in ok]:         # resolved (its source was read and the condition is gone): forget it, clear its alarm
        e = items[k]
        if e.get("tries") and not e.get("alarmed") and now - e["last"] < float(e.get("keep_s") or 0):
            if not e.get("gone"): e["gone"] = True; log(f"stuck: {k} is gone for now; its {e['tries']} try(s) are kept for {_m(e['keep_s'])}")
            continue
        if e.get("alarmed"): resolve(k); out["resolved"].append(k)
        items.pop(k)
        if not e.get("gone"): log(f"stuck: {k} resolved")
    todo, tries_max, spent = findings(facts, rules, now, {k: v["first"] for k, v in items.items()}), max(0, int(rules.get("tries", DEFAULTS["tries"]))), 0
    todo.sort(key=lambda f: bool(items[f["key"]].get("cut")))      # review of 5351 round 3: an item whose action was cut last pass goes after the others (stable: oldest first otherwise)
    t0 = time.monotonic()
    for f in todo:
        if stop() or time.monotonic() - t0 > budget_s: log("stuck: the pass ends early (step time limit); the rest waits for the next pass"); break      # review of 5351: never a try spent on a skipped command
        e = items[f["key"]]; rule = f["rule"]; lim = 0.0 if f.get("immediate") else limit_s(rule, rules)
        if f.get("quiet"):      # #6546: held on purpose / waiting for a lane: no action, no line, no alarm; its tries are kept
            if e.get("quiet") != f["quiet"]: e["quiet"] = f["quiet"]; log(f"stuck: {f['key']} stays quiet: {f['quiet']}")
            continue
        e.pop("quiet", None)
        lad, rj = f.get("ladder") or LADDER.get(rule, ()), e.pop("rejoin", None)
        if rj and not f["guard"] and "tree_fix" in lad and e["tries"] > list(lad).index("tree_fix") and rules.get("act", True) and acts.get("tree_fix"):      # review of 5332: the joined issues get the repair the class already had
            g = {**f, "fix": [x for x in f.get("fix") or [] if x.get("n") in set(rj)]}
            if g["fix"]:
                try: res = acts["tree_fix"](g)
                except Exception as ex: res = (False, f"{type(ex).__name__}: {str(ex)[:120]}")
                if not res[0] and stop():      # review of 5351 round 2/3: the first cut is no try; cut again in a row = the joined issues had their repair
                    if not e.get("cut"): e["rejoin"] = rj; e["cut"] = 1
                    else: e.pop("cut", None)
                    log(f"stuck: tree_fix for {f['key']} was cut with the step"); break
                e.pop("cut", None)
                if not (len(res) > 2 and res[2] == "wait"):
                    spent += 1; line = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} stuck ladder tree_fix {f['item']} (joined: {', '.join(f'#{n}' for n in rj)}): {str(res[1])[:200]} ({'done' if res[0] else 'failed' if res[0] is False else 'not safe / not available'})"
                    e.setdefault("log", []).append(line); e["log"] = e["log"][-4:]; out["actions"].append((f["key"], "tree_fix", line)); log(line)
                    try: note(f, line)
                    except Exception: pass
                    _save(p, st)
        if f["guard"]:                                                  # SAFETY: only ONE line, never an action, never an alarm
            if not e.get("told"): e["told"] = True; tell(f, f"{f['item']} ({rule}) stuck {_m(now - f['since'])}: {f['why']}. No automatic action ({f['guard']}). Next: {f['next']}"); out["told"].append(f["key"])
            continue
        ladder = () if f.get("no_act") else (f.get("ladder") or LADDER[rule])[:tries_max]
        if e["tries"] < len(ladder):
            gap = min(lim, float(rules.get("retry_min") or 60) * 60)
            if e["tries"] and now - e["last"] < gap: continue
            rung = ladder[e["tries"]]
            if not rules.get("act", True):
                if rung not in e.setdefault("dry", []): e["dry"].append(rung); out["planned"].append((f["key"], rung)); log(f"stuck: would do {rung} for {f['key']} (act = false)")
                continue
            if spent >= cap: continue         # at most max_actions per minute since the last pass; the rest next pass
            fn = acts.get(rung)
            try: res = fn(f) if fn else (None, f"no action '{rung}' is wired")
            except Exception as ex: res = (False, f"{type(ex).__name__}: {str(ex)[:120]}")
            cut = not res[0] and stop()      # review of 5351 round 2 (live 23 Dec 02:09, 02:20): the action's commands were skipped
            if cut and not e.get("cut"): e["cut"] = 1; log(f"stuck: {rung} for {f['key']} was cut with the step: no try, it runs again after the other items"); break
            e.pop("cut", None)      # review of 5351 round 3: cut twice in a row counts as a try, so an action that is always cut still ends in the ONE alarm
            if len(res) > 2 and res[2] == "wait":      # review of 5332
                e["last"] = now
                if cut: break
                continue      # review of 5332: nothing may be done yet (every issue waits for its next repair): no try, no line; asked again on a later pass
            __import__("hygiene_flags").acted("stuck.act")
            spent += 1; e["last"] = now; e["keep_s"] = f.get("keep_s") or 0
            if not (len(res) > 2 and res[2] == "progress"): e["tries"] += 1      # review of 5089: an action that repaired something (it keeps its own per-issue tries) is no try of the item
            line = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} stuck ladder {rung} {f['item']}: {str(res[1])[:200]} ({'done' if res[0] else 'failed' if res[0] is False else 'not safe / not available'})"
            e.setdefault("log", []).append(line); e["log"] = e["log"][-4:]; out["actions"].append((f["key"], rung, line)); log(line)
            try: note(f, line)
            except Exception: pass
            _save(p, st)      # review of 5351: a pass cut after this point does not repeat this action
            if cut: break
        elif rule not in NO_ALARM and not e["alarmed"] and now - e["last"] >= min(lim, float(rules.get("retry_min") or 60) * 60):
            e["alarmed"] = True; txt = alarm_text(f, now, e); alarm(f["key"], txt); out["alarms"].append((f["key"], txt))
    _save(p, st)
    return out

def reply_text(f):
    """The ONE message to a role that asked its question in its own tab. It approves nothing: every action the role asks for stays with the role or person that decides it."""
    return ("[watchdog] No one reads your tab: roles ask through msg.py (to the role that decides) or owner_q.py, never in their own tab. Nothing in your question was approved: "
            "decide by the written rules (CLAUDE.md, FLOW.md), or ask the role that decides. The watchdog never approves an action.")

# ---------- facts: raw sources -> the one facts dict (pure; a source that is None was not read) ----------
def _iso(s):
    import calendar
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def _chains(by, ready_nums):
    """Blocked-by chains from the open issues: [{root, members, startable, labels}] (the DEEPEST leaf of each chain: the one that frees the most steps; the lowest number when two are as deep). A chain = a blocker that is itself blocked."""
    import blocker_hygiene as BH
    live = BH.live_edges(by)
    def leaves(n, seen=()):      # {leaf: its depth below n}
        if n in seen: return {}
        bs, out = live.get(n) or [], {}
        if not bs: return {n: len(seen)}
        for b in bs:
            for leaf, d in leaves(b, seen + (n,)).items(): out[leaf] = max(d, out.get(leaf, 0))
        return out
    deps = {}
    for n, bs in live.items():
        for b in bs: deps.setdefault(b, []).append(n)
    groups = {}
    for c in sorted(b for b in deps if live[b]):
        for r in [x for x, _ in sorted(leaves(c).items(), key=lambda q: (-q[1], q[0]))[:1]]: groups.setdefault(r, set()).add(c)
    return [{"root": r, "members": sorted(m | {x for c in m for x in deps.get(c, [])}), "startable": r in ready_nums or bool(BH.names(by[r]) & {"in-progress", "owner-worker"}), "labels": sorted(BH.names(by[r]))} for r, m in sorted(groups.items())]

def build_facts(src, now):
    """src (None = that source could not be read): gh (the shared cache: open, prs, lanes), working (.runs/working.json), terms (hc ls terminals), workers (owner_task.workers_of), progress(issue) -> (text, mtime),
    asked (issues with an open owner question), allowed (governor lanes), waiting ('' or why starts are waiting: budget zero, week used up, ceiling), prs_green / prs_red (the PR rows the caller classified),
    cards (open owner cards [{ref, key, age_s, reminded}]), labels ({manual_no_card, later_old} or None), roles ([{name, status, idle_s, tail, addr}]), frozen. -> facts."""
    import blocker_hygiene as BH, no_lane as NL
    gh, w = src.get("gh"), src.get("working")
    w = w if isinstance(w, dict) and not w.get("unknown") and now - float(w.get("at") or 0) <= 300 else None
    terms = {t.get("name"): t for t in src["terms"] if t.get("state") == "live"} if src.get("terms") is not None else None
    ok = {"gh": gh is not None, "working": w is not None and gh is not None, "terms": terms is not None, "cards": src.get("cards") is not None, "roles": src.get("roles") is not None,
          "labels": src.get("labels") is not None, "tree": src.get("tree") is not None, "asked": src.get("asked") is not None}
    f = {"ok": ok, "only": src.get("only"), "frozen": bool(src.get("frozen")), "workers": [], "prs": list(src.get("prs_green") or []) + list(src.get("prs_red") or []), "lanes": {}, "roots": [], "chains": [],
         "cards": src.get("cards") or [], "labels": src.get("labels") or {}, "roles": src.get("roles") or [], "tree": src.get("tree") or {}}
    from owner_task import open_items
    own = {i["number"]: i for i in (gh or {}).get("open") or []}
    f["on_purpose"] = {n: why for n, i in own.items() if (why := on_purpose(i, set(own) - {n}, now))}      # #6546
    f["queued"] = [n for n, i in own.items() if "ready-for-agent" in BH.names(i)]
    for wk in (src.get("workers") or []) if terms is not None and gh is not None else []:
        t = terms.get(f"owner-task-{wk['issue']}")
        if not t or wk.get("state") != "running" or wk.get("where") != "local": continue
        n, text, mt = wk["issue"], *(src.get("progress") or (lambda i: (None, None)))(wk["issue"])
        mine = lambda branch: branch == f"lane/{n}" or str(branch or "").startswith(f"lane/{n}-")      # one job may work on several branches (lane/<n>-<part>)
        pr = [p for p in gh.get("prs") or [] if mine(p.get("headRefName"))]
        last = max([mt or 0] + [_iso(v) for b, v in (gh.get("lanes") or {}).items() if mine(b)] + [_iso(p.get("createdAt")) for p in pr] + [_iso(c.get("committedDate")) for p in pr for c in p.get("commits") or []])
        f["workers"].append({"issue": n, "tab": t.get("name"), "status": t.get("status"), "idle_s": t.get("idle_s"), "state": "running", "where": "local", "labels": sorted(BH.names(own[n])) if n in own else ["owner-worker"],      # the issue's real labels: keep-owner and the like guard a worker too
                             "pr": bool(wk.get("pr") or pr), "asked": n in (src.get("asked") or ()), "open_items": bool(open_items(text)) if text is not None else False, "last_change": last or None})
    if w is not None and gh is not None:
        by = {i["number"]: i for i in gh.get("open") or []}
        f["lanes"] = {"allowed": int(src.get("allowed") or 0), "working": int(w.get("n") or 0), "ready": int(w.get("ready") or 0), "held": w.get("held") or {}, "waiting": src.get("waiting") or ""}
        named = {b for i in by.values() for b in BH.in_line(i.get("body"))}
        r = BH.review(list(by.values()), w.get("held"), named - set(by) if gh.get("open_complete") else ())
        def root(x):
            L, i = BH.names(by[x["n"]]), by[x["n"]]
            return {**x, "labels": sorted(L), "bare": "blocked" in L and not BH.has_reason(i) and not i.get("comments_cut") and not L & ({"later", "ready-for-human", "needs-info", "needs-orchestrator"} | NL.NO_LANE), "triage": "needs-triage" in L}
        f["roots"] = [root(x) for x in r["roots"]]
        f["chains"] = _chains(by, set(w.get("ready_nums") or ()))
        f["stale"] = sum(len(v) for v in r["stale"].values())
    return f
