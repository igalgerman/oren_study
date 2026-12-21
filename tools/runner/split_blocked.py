"""#5068 (g) (owner idea, 21 Dec 2026, 18:20): the groomer splits blocked tasks. A task with an open `Blocked by` often has one part that really touches the blocker's files and
a bigger part that does not; the whole task then waits for nothing. Script only, zero tokens: it reads the files each side names (the reader of churn.py, the one that wrote the
block at intake), and PROPOSES in the groomer's schema (source script). Every proposal then takes the groomer's two keys (evidence check by script, the Opus reviewer who sees the
blocker's files), the caps, the backup log and the undo (groom.run / groom_apply). Nothing here writes to GitHub. Switch: flag `split-blocked` (off | on), lands OFF; the groomer's
own mode (`groom`: off | shadow | on) still decides shadow or apply, exactly as for board_rules.
Classes per open, not running task with an open `Blocked by` (unknown files on either side = leave):
  split  some files shared, some not -> SPLIT in two: the free part (the Acceptance lines that name only files the blocker does not name; parent's P level, labels, ready-for-agent)
         and the remainder (everything else; keeps the `Blocked by` line). A line that names no file stays in the remainder.
  leave  a blocker that shares no file with the task (intake blocks only on shared files, so somebody wrote that block on purpose), everything shared, a shared built output, the text names the blocker, others wait on the task, or the task is not ours to touch.
Never: owner, game, protected (money, privacy, secrets, kid safety), running, in-progress, no-automerge, owner-merge, owner-worker, owner-order, held or parked tasks, a task with an open PR,
a batch or polish list, a groomer hold. At most 2 splits a run. Test: test_5068_split_blocked.py."""
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_flags as HF

MAX_SPLITS = 2
BIG = {"effort:high", "effort:xhigh", "model:opus", "model:fable"}          # big work never joins a batch or another task (batch_plan.SKIP)
GROUPS = ("ordinary", "careful")          # the groomer's own groups; owner, game and protected tasks are never touched here
SKIP_LABELS = {"in-progress", "no-automerge", "owner-merge", "owner-worker", "owner-order", "owner-decision", "owner-reported", "owner-now", "keep-owner", "blocked", "held",
               "parked", "needs-orchestrator", "manual", "later", "someday", "ready-for-human", "epic"}
STAGES = ("nightly", "weekly")
FILES_LINE = re.compile(r"^\W*files?\s*:", re.I)
POINT = re.compile(r"\s*(?:-|\*|\d+[.)])\s+\S")

def mode(): return HF.state("split-blocked")
def on(): return mode() != "off"

def _churn():
    import churn; return churn
def all_files(text): return set(_churn().paths_in(text))
def files(text): return all_files(text) - set(_churn().BUILT)
def _is_block(line): return line.lstrip(" \t-*>").lower().startswith("blocked by")
def _text(i): return f"{i.get('title') or ''}\n{i.get('body') or ''}"

# ---------- the finder ----------
def ineligible(n, ctx):
    """-> why this task is not ours to touch, or ''."""
    i = ctx["issues"].get(n) or {}
    labs = set(i.get("labels") or []); body = str(i.get("body") or "")
    if i.get("state") != "OPEN": return "not open"
    if labs & SKIP_LABELS: return "label " + sorted(labs & SKIP_LABELS)[0]
    if n in ctx["running"]: return "running"
    if i.get("open_pr") or n in ctx["prs_open"]: return "an open PR"
    g = G.group_in(ctx, n)
    if g not in GROUPS: return f"group {g}"
    if str(i.get("title") or "").startswith(("Batch:", G.POLISH)): return "a batch or polish list"
    if "groomer hold" in body: return "a groomer hold"
    return ""

def says_needs(i, b):
    """The text (outside its Blocked-by lines) names the blocker: it may need it."""
    rest = "\n".join(l for l in str(i.get("body") or "").splitlines() if not _is_block(l)) + "\n" + str(i.get("title") or "")
    return re.search(rf"(?<![\w/])#{b}\b", rest) is not None

def classify(n, ctx):
    """-> {issue, kind: split | leave, why, blockers, shared, free, mine}. Pure."""
    out = {"issue": n, "kind": "leave", "why": "", "blockers": [], "shared": [], "free": [], "mine": []}
    def leave(why): out["why"] = why; return out
    why = ineligible(n, ctx)
    if why: return leave(why)
    iss = ctx["issues"][n]; bl = sorted(ctx["blockers"].get(n) or [])
    if not bl: return leave("no open blocker")
    mine = files(_text(iss)); built = all_files(_text(iss)) - mine
    if not mine: return leave("names no file")
    per = {}
    for b in bl:
        bi = ctx["issues"].get(b) or {}
        theirs = files(_text(bi))
        if not theirs: return leave(f"the blocker #{b} names no file")
        if built & (all_files(_text(bi)) - theirs): return leave(f"shares a built output with #{b}")
        if says_needs(iss, b): return leave(f"the text names #{b}")
        per[b] = theirs
    out["mine"] = sorted(mine)
    apart = [b for b in bl if not (mine & per[b])]
    if apart: return leave("no file in common with " + ", ".join(f"#{b}" for b in apart) + ": that block was written on purpose, not for a shared file")
    shared = set().union(*(mine & per[b] for b in bl)); free = mine - shared
    if not free: return leave("every file is shared")
    if G.helps(n, ctx["blockers"]): return leave("other tasks wait on it (a split would close the number they wait on)")
    out.update(kind="split", blockers=bl, shared=sorted(shared), free=sorted(free), why=f"{len(shared)} file(s) shared with " + ", ".join(f"#{b}" for b in bl) + f", {len(free)} not")
    return out

# ---------- the split ----------
def parse_body(body):
    """-> (segments, '') or (None, why). A segment is (kind, text), kind text | files | block | point. A point keeps its indented continuation lines."""
    segs, acc = [], False
    for l in str(body or "").splitlines():
        s = l.strip().lower()
        if acc and (l.startswith("#") or s.startswith(("out of scope", "moved from #"))): acc = False
        if s.startswith("## acceptance"): acc = True; segs.append(("text", l)); continue
        if acc:
            if POINT.match(l): segs.append(("point", l))
            elif not l.strip(): segs.append(("text", l))
            elif l[:1] in " \t" and segs and segs[-1][0] == "point": segs[-1] = ("point", segs[-1][1] + "\n" + l)
            else: return None, "the Acceptance list has a line that is not a point"
        elif FILES_LINE.match(l): segs.append(("files", l))
        elif _is_block(l): segs.append(("block", l))
        else: segs.append(("text", l))
    return segs, ""

def _render(segs, keep, fl, blockers):
    out = ["Blocked by: " + ", ".join(f"#{b}" for b in blockers), ""] if blockers else []
    head, wrote = len(out), False
    for k, (kind, l) in enumerate(segs):
        if kind == "block": continue
        if kind == "files":
            if not wrote: out.append("Files: " + ", ".join(sorted(fl))); wrote = True
            continue
        if kind == "point" and k not in keep: continue
        out.append(l)
    if not wrote: out[head:head] = ["Files: " + ", ".join(sorted(fl)), ""]
    return "\n".join(out).rstrip("\n") + "\n"

def pts_of(body): return [l for kind, l in (parse_body(body)[0] or []) if kind == "point"]

def fold_in(body, lines, n, fl):
    """The body with `lines` (Acceptance points) added after its last point, its Files line widened, a 'Moved from' line at the end; None when it has no clean Acceptance list."""
    segs, _ = parse_body(body); last = max((k for k, (kind, _) in enumerate(segs or []) if kind == "point"), default=None)
    if last is None: return None
    out = []
    for k, (kind, l) in enumerate(segs):
        out.append("Files: " + ", ".join(sorted(files(l) | set(fl))) if kind == "files" else l)
        if k == last: out += lines
    return "\n".join(out).rstrip("\n") + f"\n\nMoved from #{n}: its lines that touch the files of this task are in the list above (blocked-task split, #5068).\n"

def add_member(body, k, title):
    """A batch body with `- [ ] #k  title` after its last member line (the format of batch_plan); None when it has no member list."""
    ls = str(body or "").split("\n"); at = max((j for j, l in enumerate(ls) if re.match(r"\s*-\s*\[[ xX]\]\s*#\d+", l)), default=None)
    if at is None: return None
    return "\n".join(ls[:at + 1] + [f"- [ ] #{k}  {title}"] + ls[at + 1:])

def batch_ok(b, ctx, room=1):
    """An open batch that has not started, is ours and has room under the batch size limit (batch_plan.MAX_M)."""
    import batch_plan as BP, parked as PK
    i = ctx["issues"].get(b) or {}; L = set(i.get("labels") or [])
    return (i.get("state") == "OPEN" and PK.is_batch(i) and "ready-for-agent" in L and not L & (SKIP_LABELS | {"in-progress"}) and b not in ctx["running"] and not i.get("open_pr")
            and b not in ctx["prs_open"] and G.group_in(ctx, b) in GROUPS and "groomer hold" not in str(i.get("body")) and len(PK.members(i)) + room <= BP.MAX_M)

def route(c, ctx, iss, free):
    """-> {dest: [free, remainder], before, after, saved}. A split never adds a PR (owner, 21 Dec): each part goes where work exists, else it stands alone. Free part: an open batch of the
    same area + sub (not blocked) | a NEW batch (batch_plan.plan over the ready tasks + this part, when auto-batch is on) | alone. Remainder: the blocker's batch | the blocker itself
    (one blocker, not started) | an open batch blocked by the same blocker | alone."""
    import batch_plan as BP, parked as PK, hygiene_flags as HF
    labs = set(iss.get("labels") or []); tg = BP.tags(iss); bl = c["blockers"]; blk = lambda b: set(ctx["blockers"].get(b) or [])
    small = not labs & BIG and bool(labs & {"P1", "P2", "P3"})
    bts = [b for b in sorted(ctx["open"]) if PK.is_batch(ctx["issues"][b])]
    fd, rd = {"kind": "alone"}, {"kind": "alone"}
    if small and tg[0]:
        fd = next(({"kind": "batch", "n": b} for b in bts if BP.tags(ctx["issues"][b]) == tg and not blk(b) and batch_ok(b, ctx)), fd)
        if fd["kind"] == "alone" and HF.on("auto-batch"):
            v = {"number": 10 ** 9, "title": free.get("title"), "state": "OPEN", "labels": sorted(labs - {"blocked"} | {"ready-for-agent"}), "body": free.get("body")}
            pl = BP.plan([{**ctx["issues"][n], "number": n, "state": "OPEN"} for n in ctx["open"]] + [v], set(ctx["prs_open"]))
            nb = next((x["members"] for x in pl if v["number"] in x["members"]), None)
            if nb: fd = {"kind": "newbatch", "members": nb[:-1]}
    if small:
        fit = lambda b: batch_ok(b, ctx, 1 + (fd.get("n") == b))
        own = next(({"kind": "batch", "n": b} for b in bts if set(PK.members(ctx["issues"][b])) & set(bl) and fit(b)), None)
        blk1 = {"kind": "blocker", "n": bl[0]} if len(bl) == 1 and not ineligible(bl[0], ctx) and fold_in(ctx["issues"][bl[0]].get("body"), ["- x"], 0, []) is not None else None
        same = next(({"kind": "batch", "n": b} for b in bts if tg[0] and BP.tags(ctx["issues"][b]) == tg and blk(b) and blk(b) <= set(bl) and fit(b)), None)
        rd = own or blk1 or same or rd
    cost = lambda d: 1 - len(d["members"]) if d["kind"] == "newbatch" else int(d["kind"] == "alone")      # a new batch is 1 PR and takes over the PRs of its ready members
    after = cost(fd) + cost(rd)
    return {"dest": [fd, rd], "before": 1, "after": after, "saved": 1 - after}

def plan_split(iss, c, ctx):
    """-> (children, route, '') or (None, route|None, why). The partition is by the files each Acceptance line names: only files the blocker does not name = the free part; a line that names a shared
    file, or no file at all, stays. A file named on both sides moves its line back, until nothing is named on both sides. Then route() says where each part goes; a route that adds a PR is refused."""
    segs, why = parse_body(iss.get("body"))
    if segs is None: return None, None, why
    title = str(iss.get("title") or "")
    if files(title): return None, None, "the title names a file"
    if any(files(l) for kind, l in segs if kind == "text"): return None, None, "a file is named outside the Acceptance and Files lines"
    idx = [k for k, (kind, _) in enumerate(segs) if kind == "point"]
    if len(idx) < 2: return None, None, "fewer than 2 Acceptance points"
    shared = set(c["shared"]); fr = {k for k in idx if files(segs[k][1]) and not files(segs[k][1]) & shared}
    while True:
        stay_files = shared.union(*(files(segs[k][1]) for k in idx if k not in fr))
        back = {k for k in fr if files(segs[k][1]) & stay_files}
        if not back: break
        fr -= back
    if not fr: return None, None, "no Acceptance line names only files the blocker does not name"
    stay = set(idx) - fr
    if not stay: return None, None, "nothing stays with the blocker"
    ffiles = set().union(*(files(segs[k][1]) for k in fr)); rfiles = set(c["mine"]) - ffiles
    free = {"title": f"{title} (the part that does not touch the blocker)", "body": _render(segs, fr, ffiles, []), "ready": True}
    r = route(c, ctx, iss, free)
    if r["after"] > r["before"]: return None, r, f"would add a PR (before {r['before']}, after {r['after']})"
    rem = {"title": f"{title} (the part that waits for the blocker)", "body": _render(segs, stay, rfiles, c["blockers"] if r["dest"][1]["kind"] == "alone" else []),
           "ready": "ready-for-agent" in set(iss.get("labels") or []) and r["dest"][1]["kind"] == "alone"}
    free["ready"] = r["dest"][0]["kind"] in ("alone", "newbatch")
    return [free, rem], r, ""

def _where(d, ctx):
    if d["kind"] == "alone": return "stands alone as its own task (its own PR)"
    if d["kind"] == "newbatch": return f"a new batch with the ready tasks {', '.join('#%d' % m for m in d['members'])} (batch_plan)"
    t = ctx["issues"].get(d["n"]) or {}
    return ("joins the open batch" if d["kind"] == "batch" else "is added to the blocker") + f" #{d['n']} '{G._scrub(t.get('title'), 80)}', which says: {G._scrub(t.get('body'), 500)}"

def _facts(c, ctx, r):
    return (f"BLOCKER FILES (script): the task names {len(c['mine'])} file(s); shared with the blocker: {', '.join(c['shared']) or 'none'}; not shared (free): {', '.join(c['free']) or 'none'}. "
            + " ".join(f"Blocker #{b} ({G._scrub((ctx['issues'].get(b) or {}).get('title'), 100)}) names: {', '.join(sorted(files(_text(ctx['issues'].get(b) or {})))[:12])}." for b in c["blockers"])
            + f" WHERE THE PARTS GO: the free part {_where(r['dest'][0], ctx)}; the remainder {_where(r['dest'][1], ctx)}. PRs before the split: {r['before']}, after: {r['after']} (saved {r['saved']}).")

def proposals(ctx):
    """-> (proposals, {candidates, refused: [(issue, why)], costs: [{issue, before, after, saved}]}). At most MAX_SPLITS splits; the lowest numbers first."""
    props, cand, refused, costs = [], 0, [], []
    for n in sorted(ctx["open"]):
        c = classify(n, ctx)
        if c["kind"] == "leave": continue
        cand += 1; iss = ctx["issues"][n]
        if len(props) >= MAX_SPLITS: continue
        ch, r, why = plan_split(iss, c, ctx)
        if not ch:
            refused.append((n, why))
            if r: costs.append({"issue": n, "before": r["before"], "after": r["after"], "saved": r["saved"]})
            continue
        p = G.proposal(n, "SPLIT", None, [], c["why"], source="script", children=ch); p["kind"] = "blocked-split"
        p["blockers"] = list(c["blockers"]); p["dest"] = r["dest"]; p["count"] = {k: r[k] for k in ("before", "after", "saved")}; p["facts"] = _facts(c, ctx, r); props.append(p)
    return props, {"candidates": cand, "refused": refused, "costs": costs}

def _totals(recs):
    out, last = {"splits": 0, "prs_saved": 0, "prs_added": 0, "refused_cost": 0}, {}
    for r in recs:
        for e in (r.get("sb") or {}).get("log") or []:
            if e.get("state") == "applied":
                out["splits"] += 1; out["prs_saved"] += max(0, e["saved"]); out["prs_added"] += max(0, -e["saved"])
            elif e.get("state") == "refused": last[e["issue"]] = -e["saved"]
    out["refused_cost"] = sum(last.values()); return out

def totals(runs, now, days=7):
    """-> {splits, prs_saved, prs_added, refused_cost} over the groomer's run records of the last `days` (the tree check prints it). A refused task counts once (its latest refusal)."""
    return _totals(G._jsonl(Path(runs) / G.RUNLOG, now - days * 86400))

# ---------- the deterministic check (groom.verify): refuses unless every rule holds ----------
def _count(points):
    out = {}
    for p in points: k = G._pt_text(p); out[k] = out.get(k, 0) + 1
    return out

def target_live(t, tc, ctx, room=1):
    """The live re-read before the write (groom_apply): the target is still open, not started, ours, with its Blocked-by unchanged and room in a batch. -> why not, or ''."""
    import batch_plan as BP, parked as PK, world_map as WM
    L = set(tc.get("labels") or [])
    if tc.get("state") != "OPEN" or L & (SKIP_LABELS | {"in-progress"}) or t in ctx["running"]: return "it is closed, started or not ours"
    if G.group_of({**(ctx["issues"].get(t) or {}), **tc}, ctx["issues"], running=t in ctx["running"]) not in GROUPS: return "it is not ours to touch"
    if WM.blockers(tc.get("body")) != WM.blockers((ctx["issues"].get(t) or {}).get("body")): return "its Blocked-by changed"
    if PK.is_batch(tc) and ("ready-for-agent" not in L or len(PK.members(tc)) + room > BP.MAX_M): return "the batch started or is full"
    return ""

def verify(p, iss, ctx):
    """-> (ok, why). Recomputes the class from the live facts; the proposal must say exactly what the script would."""
    try:
        n = p["issue"]; c = classify(n, ctx)
        if c["kind"] != "split" or c["blockers"] != sorted(p.get("blockers") or []): return False, "the blocker facts changed or the class is not ours"
        ch = p.get("children") or []
        if len(ch) != 2: return False, "a blocked split has exactly 2 parts"
        free, rem = ch
        theirs = set().union(*(all_files(_text(ctx["issues"].get(b) or {})) for b in c["blockers"]))
        if all_files(f"{free.get('title')}\n{free.get('body')}") & theirs: return False, "the free part names a file of the blocker"
        mine_pts = G.points(iss.get("body")); fp, rp = G.points(free.get("body")), G.points(rem.get("body"))
        if _count(mine_pts) != _count(fp + rp): return False, "an Acceptance line of the original is not in exactly one part"
        if not fp or not rp: return False, "a part has no Acceptance line"
        for part in (free, rem):
            fl = [l for l in str(part.get("body") or "").splitlines() if FILES_LINE.match(l)]
            if not fl or not files("\n".join(fl)): return False, "a part has no Files line with a file"
        if any(_is_block(l) for l in str(free.get("body") or "").splitlines()): return False, "the free part still has a Blocked-by line"
        import world_map as WM
        r = route(c, ctx, iss, free)
        if p.get("dest") != r["dest"] or p.get("count") != {k: r[k] for k in ("before", "after", "saved")}: return False, "where the parts go, or the PR count, changed since the proposal"
        if r["after"] > r["before"]: return False, "would add a PR"
        if WM.blockers(rem.get("body")) != (c["blockers"] if r["dest"][1]["kind"] == "alone" else []): return False, "the remainder does not keep exactly the Blocked-by line"
        for part, d in zip(ch, r["dest"]):                          # every line of the target stays, every moved line is in it
            t = (ctx["issues"].get(d.get("n")) or {}).get("body")
            if d["kind"] == "blocker" and (fold_in(t, pts_of(part["body"]), n, []) is None or G.lost_points(G.points(t) + G.points(part["body"]), fold_in(t, pts_of(part["body"]), n, []))): return False, "a line would be lost in the blocker"
            if d["kind"] == "batch" and add_member(t, 0, "x") is None: return False, "the batch has no member list"
        if files(f"{free.get('title')}\n{free.get('body')}") & files(f"{rem.get('title')}\n{rem.get('body')}"): return False, "both parts name the same file"
        return True, ""
    except Exception as e: return False, f"check failed: {e!r}"[:120]
