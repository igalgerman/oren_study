"""#4345 apply and undo of the groomer's confirmed actions (design 4.7, rules 15 and 23). Script only, no model.
apply(p, ctx, run, now, runs): reads the issue LIVE first and skips it when it is closed, running (D6, `in-progress`), has an open PR it did not have (or the open PRs cannot
be read), was touched by a role session in the last 2 hours (a comment without the `(groomer)` marker), or its fingerprint changed. The target of a merge, fold or move is
checked for a new open PR too, and a text that replaces the target's is skipped ("target changed") when the live text is not the one that was judged (#5704). Then ONE comment per changed issue (marker, the evidence, how to
undo) and ONE line in the action log (`.runs/groom_log.jsonl`, hygiene_log) with a snapshot of every issue it touches (state, body, labels) and the parts it filed, so the
next daily summary lists it with its undo. Closing a task releases the tasks that waited on it (rule 23: its number leaves their Blocked-by lines; the line goes when empty).
Undo (rule 15): `groom_apply.py undo <issue> | --run <id> | --day <YYYY-MM-DD> [--check]` restores state, body, labels, hold lines and closes the parts exactly, and makes
the issue immune. It refuses, naming them, when a later action that is not undone touched an issue it would restore (#5704: undo that one first); each run also leaves a ready restore script `.runs/groom_restore/<run>.sh`. The owner's "undo <number>" reply reaches undo_entry() (owner_classes.reply).
gh(argv, input=None) -> (rc, out) is injected in tests; the real one goes through runner.run (the name scrub)."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_log as HL

TOUCH_S = 2 * 3600
RELEASE_SKIP = ("protected", "running", "shelf", "alone", "owner", "owner-game")      # rule 23 never edits these
OWNER_WORDS = "## Owner's words"
SOURCES = ("groomer", "upkeep")      # whose log lines carry a snapshot this file can undo (#5704: the daily backlog upkeep too)

def _gh():
    if "gh" in G.IO: return G.IO["gh"]
    import runner as R
    return lambda argv, input=None: R.run(["gh", *argv, *([] if "--repo" in argv else ["--repo", R.REPO])], input=input, timeout=60)

def live(n, gh=None):
    """-> the live issue {state, labels [names], body, comments [{body, createdAt, author}], title} or None."""
    rc, out = (gh or _gh())(["issue", "view", str(n), "--json", "number,state,labels,body,comments,title,createdAt"])
    if rc: return None
    try:
        d = json.loads(out); d["labels"] = G.names(d.get("labels")); return d
    except (ValueError, TypeError): return None

def new_pr(n, ctx, gh):
    """#5704: '' or why not: issue n has an open PR (backlog or game repo) it did not have when the proposal was made. Unreadable = not touched."""
    import repos
    had = (ctx.get("prs_named") or {}).get(n) or set()
    for kind, repo in zip(("infra", "game"), repos.both(repos.INFRA, repos.GAME)):
        rc, out = gh(["pr", "list", "--repo", repo, "--state", "open", "--limit", "200", "--json", "number,title,body,headRefName,closingIssuesReferences"])
        try: prs = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): prs = None
        if not isinstance(prs, list): return "cannot read the open PRs live"
        for p in prs:
            if n in G.pr_names(p) and (kind, p.get("number")) not in had: return f"PR #{p.get('number')} was opened for #{n} since the proposal"
    return ""

def skip_reason(p, cur, ctx, now, gh):
    if not cur: return "cannot read it live"
    if cur.get("state") != "OPEN": return "no longer open"
    if "in-progress" in cur.get("labels", []) or p["issue"] in ctx.get("running", set()): return "running (D6)"
    for c in cur.get("comments") or []:
        if now - G._ep(c.get("createdAt")) < TOUCH_S and G.MARK not in str(c.get("body") or ""): return "a role session touched it in the last 2 hours"
    old = ctx["issues"].get(p["issue"]) or {}
    if p.get("fp") and ctx["fp"]({**old, "body": cur.get("body"), "labels": cur.get("labels")}) != p["fp"]: return "its facts changed since the proposal"
    return new_pr(p["issue"], ctx, gh)

def _snap(cur): return {"state": cur.get("state"), "body": cur.get("body") or "", "labels": list(cur.get("labels") or [])}

def _edit_body(gh, n, body): return gh(["issue", "edit", str(n), "--body-file", "-"], input=body)[0] == 0
def _labels(gh, n, add=(), rem=()):
    for flag, ls in (("--add-label", add), ("--remove-label", rem)):
        if ls and gh(["issue", "edit", str(n), flag, ",".join(ls)])[0] != 0: return False
    return True
def _comment(gh, n, text): return gh(["issue", "comment", str(n), "--body", text])[0] == 0
def _close(gh, n, text, reason="not planned"): return gh(["issue", "close", str(n), "--reason", reason, "--comment", text])[0] == 0

def _ev(p): return "; ".join(f"{e['type']} {e.get('text') or e['ref']}"[:120] for e in p.get("evidence") or []) or "the reviewer confirmed"

def release_text(body, n):
    """Rule 23: drop #n from the Blocked-by lines; a line with no number left goes. -> the new body (unchanged when n is not named)."""
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" \t-*>").lower().startswith("blocked by") and re.search(rf"#{n}\b", line):
            line = re.sub(rf"\s*,?\s*#{n}\b(?:\s*\([^)]*\))?", "", line)
            if not re.search(r"#\d+", line): continue
        out.append(line)
    return "\n".join(out) + ("\n" if (body or "").endswith("\n") else "")

def owner_words(old_body, new_text):
    """Class (b): his original text stays in full under the heading."""
    if OWNER_WORDS in (new_text or "") and (old_body or "").strip() in new_text: return new_text
    return (new_text or "").rstrip() + f"\n\n{OWNER_WORDS}\n\n" + (old_body or "")

def _his(p): return p.get("group") == "owner" or bool(p.get("self_decided"))      # listed apart in the summary; an undo of it counts for the two-undos rule

def apply(p, ctx, run, now, runs, gh=None):
    """-> {"ok": bool, "why": str}. Never raises."""
    gh = gh or _gh(); n, a = p["issue"], p["action"]
    try:
        if a == "TELL": return _tell(p, now, runs)
        if a == "ROOTCAUSE": return _rootcause(p, run, now, runs)
        cur = live(n, gh); why = skip_reason(p, cur, ctx, now, gh)
        if why: return {"ok": False, "why": why}
        snap, children, why_line = {n: _snap(cur)}, [], f"{G.RULES.get(p.get('rule'), a.lower())}" + (f": {p['reason']}" if p.get("reason") else "")
        undo_hint = f"Undo: reopen it, or `python3 tools/runner/groom_apply.py undo {n}`; the issue is then never acted on again without new evidence."
        head = f"{G.MARK} {a}"
        if a == "CLOSE":
            if not _close(gh, n, f"{head} (rule {p.get('rule')}): {why_line}. Evidence: {_ev(p)}. {undo_hint}", "completed" if p.get("rule") == 1 else "not planned"): return {"ok": False, "why": "close failed"}
            snap.update(_release(gh, n, ctx))
        elif a in ("MERGE-INTO", "FOLD-LEFTOVER"):
            t = G._int(p["target"]); tc = live(t, gh)
            if not tc or tc.get("state") != "OPEN": return {"ok": False, "why": "the target is not open"}
            tg = G.group_of({**(ctx["issues"].get(t) or {}), **tc}, ctx["issues"], running=t in ctx.get("running", set()))
            if tg not in ("ordinary", "careful"): return {"ok": False, "why": f"the target #{t} is {tg} live: its text is never rewritten by itself (D4-D6, rule 18)"}
            why = new_pr(t, ctx, gh)
            if why: return {"ok": False, "why": why}
            if not p.get("append") and (tc.get("body") or "") != ((ctx["issues"].get(t) or {}).get("body") or ""):      # #5704: new_text was built from the judged text: an edit made since would be lost
                return {"ok": False, "why": f"target changed: the text of #{t} is not the one that was judged"}
            snap[t] = _snap(tc)
            new_body = p["new_text"]
            if p.get("append"):                                            # #4486 rules 28, 9, 20: several members into one survivor: each adds its own section to the LIVE body
                new_body = (tc.get("body") or "") if p["append"] in (tc.get("body") or "") else (tc.get("body") or "").rstrip("\n") + "\n\n" + p["append"]
            if not _edit_body(gh, t, new_body): return {"ok": False, "why": "editing the target failed"}
            if a == "FOLD-LEFTOVER" and p.get("priority") in G.PRIOS and G._prio_rank(p["priority"]) < G._prio_rank(G._prio_of(tc)):
                _labels(gh, t, [p["priority"]], [l for l in tc["labels"] if l in G.PRIOS])
            _comment(gh, t, f"{head}: #{n} was folded into this task; its points are in the list above. Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
            if not _close(gh, n, f"{head}: folded into #{t} (every point kept there). {undo_hint}"): return {"ok": False, "why": "close failed"}
            snap.update(_release(gh, n, ctx))
        elif a == "REWRITE" and p.get("first"): return _apply_first(p, cur, ctx, run, now, runs, gh, snap, head)
        elif a == "REWRITE" and p.get("kind") == "guess-files": return _apply_guess(p, cur, ctx, run, now, runs, gh, snap, head)      # #5068 (g4): one guessed Files line
        elif a == "REWRITE" and p.get("kind") == "blocked-move": return _apply_move(p, cur, ctx, run, now, runs, gh, snap, head)      # #5068 (g): the reverse move
        elif a == "REWRITE":
            body = owner_words(cur.get("body"), p["new_text"]) if p.get("group") == "owner" else p["new_text"]
            if not _edit_body(gh, n, body): return {"ok": False, "why": "edit failed"}
            _comment(gh, n, f"{head}: the text was rewritten so each point can be checked; no point was dropped. The old text is saved. {undo_hint}")
        elif a == "NOTE":                                      # #4486 rule 34: the state note on top; no comment (a comment would count as a new comment and trigger the next update)
            if not _edit_body(gh, n, p["new_text"]): return {"ok": False, "why": "edit failed"}
        elif a == "REPAIR":                                    # #4347 4A: the text is made checkable (two keys already agreed); the owner's words stay in full
            body = owner_words(cur.get("body"), p["new_text"]) if p.get("group") == "owner" else p["new_text"]
            if not _edit_body(gh, n, body): return {"ok": False, "why": "edit failed"}
            back = [l for l in ("blocked", "needs-orchestrator") if l in cur["labels"]]
            if back: _labels(gh, n, ["ready-for-agent"], back)      # it goes on ONCE on the rewritten text, on the same PR
            _comment(gh, n, f"{head}: the text was repaired so the reviewer's missed point can be checked: {p.get('place')}. No point was dropped; the old text is saved. The task goes on once on this text. {undo_hint}")
            __import__("loops").mark_repaired(n, runs, now)
        elif a == "SPLIT":
            keep = [l for l in cur["labels"] if l in G.PRIOS or l in G.TC.OWNER_LABELS or l.startswith(("area:", "sub:", "creator:"))] if p.get("group") == "owner" else \
                   [l for l in cur["labels"] if l in G.PRIOS or l.startswith(("area:", "sub:")) or l in ("pack", "core", "review")]
            if p.get("kind") == "blocked-split": return _apply_blocked(p, cur, ctx, run, now, runs, gh, snap, head, undo_hint)      # #5068 (g): its own function: parts, targets, rollback
            asks = p.get("group") in ("owner", "owner-game", "game") and not p.get("self_decided")      # D4, switch off: closing his (or a game) task is his decision: the parts are filed, the parent stays open and he is asked
            def failed(why):                                                # #4520: the parts already filed are logged, so an undo closes them
                if children: _log(why)
                return {"ok": False, "why": why, "children": children}
            def _log(why): HL.log_action(G.LOG_KIND[a], n, "groomer", f"{a.lower()}: {why}"[:300], undo={"run": run, "action": a, "group": p.get("group"), "rule": p.get("rule"), "snap": {str(k): v for k, v in snap.items()}, "children": children, "target": p.get("target")},
                                         now=now, path=Path(runs) / HL.NAME, owner_task=_his(p), title=cur.get("title") or "")
            for c in (p.get("children") or [])[:G.CAPS["children"]]:
                cb = f"Split from #{n}\n\n" + str(c.get("body") or "")
                if p.get("group") == "owner": cb = owner_words(cur.get("body"), cb)          # class (b): his words stay in full in every part
                k = _file(c["title"], cb, keep + (["ready-for-agent"] if c.get("ready") else []), p.get("group") == "owner")
                if not k: return failed("filing a part failed")
                children.append(k)
            if asks:
                import owner_classes as OC
                parts = ", ".join(f"#{k}" for k in children)
                OC.queue_questions([{"issue": n, "action": "CLOSE", "group": p.get("group"), "rule": p.get("rule"), "fp": p.get("fp", ""), "title": cur.get("title") or "", "evidence": [],
                                     "reason": f"it was split into {parts}; every point is there"}], now, runs)
                _comment(gh, n, f"{head}: split into {parts}; every point is in one of them. This task is NOT closed: closing it is the owner's decision (asked in the daily summary; no answer = it stays open). {undo_hint}")
            elif not _close(gh, n, f"{head}: split into " + ", ".join(f"#{k}" for k in children) + f"; every point is in one of them. {undo_hint}"): return failed("close failed")
        elif a == "PRIORITY":
            if not _labels(gh, n, [p["priority"]], [l for l in cur["labels"] if l in G.PRIOS and l != p["priority"]]): return {"ok": False, "why": "label failed"}
        elif a == "IMPORTANCE":
            if not _labels(gh, n, [G.IMP + p["importance"]], [l for l in cur["labels"] if l.startswith(G.IMP) and l != G.IMP + p["importance"]]): return {"ok": False, "why": "label failed"}
        elif a == "SHELF":
            if not _labels(gh, n, [G.SHELF], [l for l in cur["labels"] if l == "ready-for-agent"]): return {"ok": False, "why": "label failed"}
            _comment(gh, n, f"{head}: set aside on the someday shelf (not closed): {why_line}. Agents do not go over it; remove the `{G.SHELF}` label to bring it back.")
        elif a == "HOLD":
            until = now + G.HOLD_MAX_S
            line = f"Blocked by: #{G._int(p['target'])} (groomer hold until {G.il(until).strftime('%Y-%m-%d %H:%M')})"
            if not _edit_body(gh, n, line + "\n\n" + (cur.get("body") or "")): return {"ok": False, "why": "edit failed"}
            st = G._read(Path(runs) / G.STATE, {}); st.setdefault("holds", {})[str(n)] = {"until": until, "line": line}; G._write(Path(runs) / G.STATE, st)
        elif a == "RELEASE-SLOT":
            if not _labels(gh, n, ["blocked"], ["ready-for-agent"]): return {"ok": False, "why": "label failed"}
            _comment(gh, n, f"{head}: {why_line}. The lane's next due list is released now; this one gets ready-for-agent back when its blockers close (#1708). {undo_hint}")
        else: return {"ok": False, "why": f"{a}: nothing to apply"}
        if a in ("PRIORITY", "IMPORTANCE"): _comment(gh, n, f"{head}: {why_line}. {undo_hint}")
        HL.log_action(G.LOG_KIND[a], n, "groomer", f"{a.lower()}: {why_line}"[:300], undo={"run": run, "action": a, "group": p.get("group"), "rule": p.get("rule"), "snap": {str(k): v for k, v in snap.items()},
                      "children": children, "target": p.get("target")}, now=now, path=Path(runs) / HL.NAME, owner_task=_his(p), title=cur.get("title") or "")
        if a in ("REWRITE", "REPAIR", "SPLIT"): __import__("loops").mark_decided(n, runs, now)      # rule 11/31: the failed-attempt count starts again on the new text
        return {"ok": True, "why": ""}
    except Exception as e: return {"ok": False, "why": f"apply failed: {e!r}"[:200]}

def _restore(gh, snap, children, n):
    """Close the parts and put every snapshotted issue back exactly (state, body, labels). -> (ok, why)."""
    for k in children:
        if gh(["issue", "close", str(k), "--reason", "not planned", "--comment", f"{G.MARK} undo: the split of #{n} was undone."])[0] != 0: return False, f"closing the part #{k} failed"
    for k, s in (snap or {}).items():
        cur = live(int(k), gh)
        if cur is None: return False, f"cannot read #{k}"
        if s.get("state") == "OPEN" and cur.get("state") != "OPEN" and gh(["issue", "reopen", str(k)])[0] != 0: return False, f"reopen #{k} failed"
        if (cur.get("body") or "") != s.get("body", "") and not _edit_body(gh, int(k), s.get("body", "")): return False, f"restoring the body of #{k} failed"
        old, now_l = set(s.get("labels") or []), set(cur.get("labels") or [])
        if not _labels(gh, int(k), sorted(old - now_l), sorted(now_l - old)): return False, f"restoring the labels of #{k} failed"
    return True, ""

def _log_blocked(p, n, cur, snap, children, run, now, runs, why):
    HL.log_action("split" if p["action"] == "SPLIT" else "rewrite", n, "groomer", f"{p['action'].lower()}: {why}"[:300], undo={"run": run, "action": p["action"], "group": p.get("group"), "rule": p.get("rule"), "snap": {str(k): v for k, v in snap.items()},
                  "children": children, "target": None}, now=now, path=Path(runs) / HL.NAME, owner_task=False, title=cur.get("title") or "")

def _apply_guess(p, cur, ctx, run, now, runs, gh, snap, head):
    """#5068 (g4): the guessed Files line goes into the LIVE body as the only change (the live text is read first: a Files line that appeared meanwhile, or any other change, stops it). Undo = the snapshot."""
    import guess_files as GF
    n = p["issue"]; why = GF.verify_live(p, cur, ctx)
    if why: return {"ok": False, "why": why}
    if not _edit_body(gh, n, p["new_text"]): return {"ok": False, "why": "edit failed"}
    _comment(gh, n, f"{head}: one line was added: `{GF.line_of(p['files'])}`. It is a guess (made from {'the text and the code' if p.get('source') == 'script' else 'the proposer'}, checked by the reviewer), so the split can read the task's files; no other word changed and no Blocked-by line was touched. "
                    f"Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
    HL.log_action("rewrite", n, "groomer", f"rewrite: guessed files {', '.join(p['files'])}"[:300], undo={"run": run, "action": "REWRITE", "group": p.get("group"), "rule": None, "snap": {str(k): v for k, v in snap.items()}, "children": [], "target": None},
                  now=now, path=Path(runs) / HL.NAME, owner_task=False, title=cur.get("title") or "")
    return {"ok": True, "why": ""}

def _apply_move(p, cur, ctx, run, now, runs, gh, snap, head):
    """#5068 (g) the reverse move: the blocker's lines that name the shared files go into the task, which loses its Blocked-by line. Both issues are read live, the move is computed again on the
    live texts, every line must be in exactly one of the two afterwards; a failed second edit puts the first back."""
    import split_blocked as SB
    n, b = p["issue"], p["pull"]; tc = live(b, gh)
    why = (skip_reason({"issue": b}, tc, ctx, now, gh) if tc else "cannot read it live") or SB.target_live(b, tc, ctx)
    if why: return {"ok": False, "why": f"the blocker #{b}: {why}"}
    na, nb, why = SB.reverse_bodies(cur.get("body") or "", tc.get("body") or "", n, b)
    if na is None or SB._count(G.points(cur.get("body")) + G.points(tc.get("body"))) != SB._count(G.points(na) + G.points(nb)): return {"ok": False, "why": why or "a line would be lost"}
    snap[b] = _snap(tc)
    if not (_edit_body(gh, n, na) and _edit_body(gh, b, nb)):
        if not _restore(gh, snap, [], n)[0]: _log_blocked(p, n, cur, snap, [], run, now, runs, "only partly rolled back")
        return {"ok": False, "why": "editing failed"}
    _comment(gh, b, f"{head}: lines of this task that touch the files of #{n} moved to #{n} (blocked-task move). Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
    _comment(gh, n, f"{head}: the lines of #{b} that touch our files moved here, so this task is no longer blocked by #{b}. Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
    _log_blocked(p, n, cur, snap, [], run, now, runs, f"{p.get('reason')}; PRs before 2, after 2, task freed")
    __import__("loops").mark_decided(n, runs, now)
    return {"ok": True, "why": ""}

def _apply_first(p, cur, ctx, run, now, runs, gh, snap, head):
    """#5068 (g) the one split that ADDS a PR: a new first task from the blocker's piece; the waiting tasks swap the blocker's number for it (all read live first; a failure rolls back)."""
    import split_blocked as SB, world_map as WM
    n, f, xs, k = p["issue"], p["first"], {}, None
    for x in p["swap"]:
        xc = live(x, gh); why = (skip_reason({"issue": x}, xc, ctx, now, gh) if xc else "cannot read it live") or SB.target_live(x, xc, ctx) or ("" if WM.blockers(xc.get("body")) == [n] else "its Blocked-by changed")
        if why: return {"ok": False, "why": f"the waiting task #{x}: {why}"}
        xs[x] = xc; snap[x] = _snap(xc)
    nt, nb = SB.first_bodies(cur.get("body") or "", set(p["shared"]), 0)
    if nt is None or SB._count(G.points(cur.get("body"))) != SB._count(G.points(nt) + G.points(nb)): return {"ok": False, "why": "the blocker's text changed: a line would be lost"}
    k = _file(f["title"], f"Split from #{n}\n\n" + nt, f["labels"], False)
    if not k: return {"ok": False, "why": "filing the first task failed"}
    nt, nb = SB.first_bodies(cur.get("body") or "", set(p["shared"]), k)
    if not (_edit_body(gh, n, nb) and all(_edit_body(gh, x, SB.swap_blocker(xc.get("body"), n, k)) for x, xc in xs.items())):
        if not _restore(gh, snap, [k], n)[0]: _log_blocked(p, n, cur, snap, [k], run, now, runs, "only partly rolled back")
        return {"ok": False, "why": "editing failed", "children": [k]}
    for x in xs: _comment(gh, x, f"{head}: it now waits for the new first task #{k} (the piece of #{n} it needs) instead of #{n}. Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
    _log_blocked(p, n, cur, snap, [k], run, now, runs, f"{p.get('reason')}; PRs before 1, after 2")
    __import__("loops").mark_decided(n, runs, now)
    return {"ok": True, "why": ""}

def _apply_blocked(p, cur, ctx, run, now, runs, gh, snap, head, undo_hint):
    """#5068 (g) a blocked task split: the targets are read LIVE first (open, not started, ours, room), then the parts are filed, the targets edited, the parent closed. Every step is in the
    snapshot; a failure rolls back (parts closed, targets restored) and the log keeps what could not be rolled back for `undo`."""
    import split_blocked as SB, batch_plan as BP
    n, children, ch, dest, live_t, num, edits = p["issue"], [], p["children"], p["dest"], {}, {}, {}
    keep = [l for l in cur["labels"] if l in G.PRIOS or l.startswith(("area:", "sub:", "model:", "effort:")) or l in ("pack", "core", "review")]
    log = lambda why: _log_blocked(p, n, cur, snap, children, run, now, runs, why)
    def fail(why):
        if not _restore(gh, snap, children, n)[0]: log("only partly rolled back: " + why)
        return {"ok": False, "why": why, "children": children}
    for t in sorted({d["n"] for d in dest if d.get("n")}):
        tc = live(t, gh); why = (skip_reason({"issue": t}, tc, ctx, now, gh) if tc else "cannot read it live") or SB.target_live(t, tc, ctx, [BP.size_of(c) for c, d in zip(ch, dest) if d.get("n") == t])
        if why: return {"ok": False, "why": f"the target #{t}: {why}"}
        live_t[t] = tc; snap[t] = _snap(tc)
    for i, (c, d) in enumerate(zip(ch, dest)):
        if d["kind"] in ("blocker", "issue"): continue
        if d["kind"] == "here": num[i] = n; continue
        k = _file(c["title"], f"Split from #{n}\n\n" + str(c.get("body") or ""), keep + (["ready-for-agent"] if c.get("ready") else []), False)
        if not k: return fail("filing a part failed")
        children.append(k); num[i] = k
    for i, (c, d) in enumerate(zip(ch, dest)):
        if d["kind"] not in ("batch", "blocker", "issue"): continue
        t = d["n"]; old = edits.get(t, live_t[t].get("body") or ""); fold = d["kind"] != "batch"
        new = SB.fold_in(old, SB.pts_of(c["body"]), n, SB.files(c["body"])) if fold else SB.add_member(old, num[i], c["title"], BP.size_of(c))
        if new is None or G.lost_points(G.points(old) + (G.points(c["body"]) if fold else []), new): return fail(f"a line would be lost in #{t}")
        edits[t] = new
    for t, new in edits.items():
        if not _edit_body(gh, t, new): return fail(f"editing #{t} failed")
        if G._prio_rank(G._prio_of(cur)) < G._prio_rank(G._prio_of(live_t[t])) and G._prio_of(cur) != "P0" and not _labels(gh, t, [G._prio_of(cur)], [l for l in live_t[t]["labels"] if l in G.PRIOS]): return fail(f"the priority of #{t} could not be raised")      # the most urgent wins
        _comment(gh, t, f"{head}: a part of #{n} was moved here (blocked-task split). Undo: `python3 tools/runner/groom_apply.py undo {n}`.")
    for i, d in enumerate(dest):
        if d["kind"] == "batch": _comment(gh, num[i], f"In batch #{d['n']} (split of #{n}, #5068): the batch worker does this one; ready-for-agent is off so it is not started alone.")
    where = ", ".join(f"#{num[i]}" if i in num else f"added to #{d['n']}" for i, d in enumerate(dest))
    if dest[0]["kind"] == "here":                                   # the move: the task itself is the free part, the rest went away
        to = f"#{num[1]}" if 1 in num else f"#{dest[1]['n']}"
        if not _edit_body(gh, n, ch[0]["body"].rstrip("\n") + f"\n\nMoved to {to}: the lines that touch the files of #{', #'.join(map(str, p['blockers']))} (blocked-task move, #5068).\n"): return fail("editing the task failed")
        _comment(gh, n, f"{head}: moved; the lines that touch the blocker's files are in {to}, so this task is free. {undo_hint}")
    elif not _close(gh, n, f"{head}: split; the parts are: {where}; every point is in one of them. {undo_hint}"): return fail("close failed")
    for k in children:                                              # intake may have blocked a part on the parent (it named the same files): the parent is closed now, so its number goes
        ck = live(k, gh)
        if ck and release_text(ck.get("body"), n) != (ck.get("body") or ""): _edit_body(gh, k, release_text(ck.get("body"), n))
    log(f"{p.get('reason')}; PRs before {p['count']['before']}, after {p['count']['after']}")
    __import__("loops").mark_decided(n, runs, now)
    return {"ok": True, "why": ""}

def _release(gh, n, ctx):
    """Rule 23: every open issue that waited on #n is released, except the ones the groomer only looks at (#4520: protected, running, shelf, left alone, owner, owner-game:
    their text is never edited by it). -> {issue: snapshot before} of the issues it edited."""
    out = {}
    for k in ctx["open"]:
        if n in ctx["blockers"].get(k, []):
            cur = live(k, gh)
            if not cur or cur.get("state") != "OPEN": continue
            if G.group_of({**(ctx["issues"].get(k) or {}), **cur}, ctx["issues"], running=k in ctx.get("running", set())) in RELEASE_SKIP: continue
            nb = release_text(cur.get("body"), n)
            if nb != (cur.get("body") or "") and _edit_body(gh, k, nb): out[k] = _snap(cur)
    return out

def file_args(title, body, labels, owner):
    """The one filing path (tools/file.py) with the creator tag: `groomer` for its own parts and root causes, `owner` for a part of his task (it keeps his label)."""
    args = [sys.executable, str(HERE.parent / "file.py"), "issue", "--title", title, "--body", body, "--creator", "owner" if owner else "groomer", "--wait"]
    for l in labels:
        if not l.startswith("creator:"): args += ["--label", l]
    return args

def _file(title, body, labels, owner):
    """A part or a root-cause issue, filed through the one filing path with the creator tag `groomer` (scored like any creator)."""
    if "file_issue" in G.IO: return G.IO["file_issue"](title, body, labels)
    import runner as R
    rc, out = R.run(file_args(title, body, labels, owner), timeout=120)
    m = re.search(r"/issues/(\d+)", out or "")
    return int(m.group(1)) if rc == 0 and m else None

def _tell(p, now, runs):
    """TELL: at most 5 lines a day to the orchestrator, sent as ONE message per run."""
    st = G._read(Path(runs) / G.STATE, {}); d = G.day(now); n = (st.get("told") or {}).get(d, 0)
    if n >= G.CAPS["TELL"]: return {"ok": False, "why": "5 lines a day"}
    st["told"] = {d: n + 1}; G._write(Path(runs) / G.STATE, st)
    G._tell(f"Groomer: #{p['issue']}: {p.get('text') or p.get('reason')}")
    return {"ok": True, "why": ""}

def _rootcause(p, run, now, runs):
    st = G._read(Path(runs) / G.STATE, {}); d = G.day(now); n = (st.get("rootcause") or {}).get(d, 0)
    if n >= G.CAPS["ROOTCAUSE"]: return {"ok": False, "why": "2 root-cause issues a day"}
    k = _file(f"Root cause: {G._one(p.get('text') or p.get('reason'), 90)}", f"{G.MARK} root cause found from #{p['issue']}.\n\n{p.get('text') or p.get('reason')}\n\nEvidence: {_ev(p)}", ["P2"], False)
    if not k: return {"ok": False, "why": "filing failed"}
    st["rootcause"] = {d: n + 1}; G._write(Path(runs) / G.STATE, st)
    return {"ok": True, "why": ""}

def end_hold(n, h, runs, gh=None):
    """The clock ended a groomer hold: its line leaves the body."""
    gh = gh or _gh(); cur = live(n, gh)
    if cur and h.get("line") and h["line"] in (cur.get("body") or ""):
        _edit_body(gh, n, (cur.get("body") or "").replace(h["line"] + "\n\n", "").replace(h["line"], ""))

# ---------- undo (rule 15) ----------
def blocked_by(entry, entries, undone=()):
    """#5704, pure: the later log entries, not undone, that touched an issue this entry's snapshot would put back (a restore of the whole old body would wipe them)."""
    undone = {d.get("undone") for d in entries if d.get("undone")} | set(undone)
    at = max((k for k, e in enumerate(entries) if e.get("kind") and e.get("id") == entry.get("id")), default=len(entries))
    mine = {str(k) for k in (entry.get("undo") or {}).get("snap") or {}}
    touched = lambda e: {str(e.get("issue"))} | {str(k) for k in (e["undo"].get("snap") if isinstance(e.get("undo"), dict) else None) or {}}
    return [e for e in entries[at + 1:] if e.get("kind") and e.get("id") not in undone and touched(e) & mine]

def _refusal(entry, later):
    return f"undo of {entry.get('kind')} #{entry.get('issue')} refused: a later action touched the same task: " + ", ".join(f"{e['kind']} of #{e['issue']} ({e['id']})" for e in later) + "; undo that first"

def undo_entry(entry, gh=None, runs=None, now=None):
    """Restore every issue in the snapshot exactly (state, body, labels) and close the parts it filed. -> (ok, plain text). The issue becomes immune."""
    gh = gh or _gh(); runs = Path(runs) if runs else G._runs()
    u = entry.get("undo") or {}; n = int(entry["issue"])
    try:
        later = blocked_by(entry, HL.read(0, runs / HL.NAME))
        if later: return False, _refusal(entry, later)
        ok, why = _restore(gh, u.get("snap"), u.get("children") or [], n)
        if not ok: return False, why
        _comment(gh, n, f"{G.MARK} undo: the {u.get('action', entry.get('kind'))} of this task was undone; it is not acted on again without new evidence.")
        HL.mark({"undone": entry.get("id"), "issue": n}, now, runs / HL.NAME); HL.mark({"immune": n}, now, runs / HL.NAME)
        return True, f"undone {u.get('action', entry.get('kind'))} of #{n}; immune"
    except Exception as e: return False, f"undo failed: {e!r}"

def select(entries, issue=None, run=None, day=None):
    undone = {d.get("undone") for d in entries if d.get("undone")}
    out = [e for e in entries if e.get("source") in SOURCES and e.get("kind") and e.get("id") not in undone
           and (issue is None or e.get("issue") == issue) and (run is None or (e.get("undo") or {}).get("run") == run) and (day is None or G.day(e.get("ts", 0)) == day)]
    return [e for _, e in sorted(enumerate(out), key=lambda ie: (-ie[1].get("ts", 0), -ie[0]))]      # newest first: a later action is undone before an earlier one (same second: the later line of the log first, #4486: several members into one survivor)

def undo(issue=None, run=None, day=None, check=False, gh=None, runs=None):
    """-> list of (entry id, ok, text)."""
    runs = Path(runs) if runs else G._runs()
    out, entries, would = [], HL.read(0, runs / HL.NAME), set()
    for e in select(entries, issue, run, day):
        if check:
            later = blocked_by(e, entries, would)
            if not later: would.add(e["id"])
            out.append((e["id"], not later, _refusal(e, later) if later else f"would undo {e['kind']} of #{e['issue']}")); continue
        ok, t = undo_entry(e, gh, runs); out.append((e["id"], ok, t))
    return out

def main(argv):
    a = [x for x in argv if x != "undo"]; check = "--check" in a; a = [x for x in a if x != "--check"]
    kw = {}
    if len(a) == 1 and a[0].lstrip("#").isdigit(): kw["issue"] = int(a[0].lstrip("#"))
    elif len(a) == 2 and a[0] == "--run": kw["run"] = a[1]
    elif len(a) == 2 and a[0] == "--day" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", a[1]): kw["day"] = a[1]
    else: print("usage: groom_apply.py undo <issue> | --run <id> | --day <YYYY-MM-DD> [--check]"); return 2
    res = undo(check=check, **kw)
    for rid, ok, t in res: print(("ok " if ok else "FAILED ") + t)
    if not res: print("nothing to undo")
    return 0 if all(ok for _, ok, _ in res) else 1

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
