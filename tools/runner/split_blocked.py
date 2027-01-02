"""#5068 (g) (owner idea, 21 Dec 2026, 18:20): the groomer splits blocked tasks. A task with an open `Blocked by` often has one part that really touches the blocker's files and
a bigger part that does not; the whole task then waits for nothing. Script only, zero tokens: it reads the files each side names (the reader of churn.py, the one that wrote the
block at intake), and PROPOSES in the groomer's schema (source script). Every proposal then takes the groomer's two keys (evidence check by script, the Opus reviewer who sees the
blocker's files), the caps, the backup log and the undo (groom.run / groom_apply). Nothing here writes to GitHub. Switch: flag `split-blocked` (off | on), lands OFF; the groomer's
own mode (`groom`: off | shadow | on) still decides shadow or apply, exactly as for board_rules.
Classes per open, not running task with an open `Blocked by` (unknown files on either side = leave):
  split  some files shared, some not -> SPLIT in two: the free part (the Acceptance lines that name only files the blocker does not name; parent's P level, labels, ready-for-agent)
         and the remainder (everything else; keeps the `Blocked by` line). A line that names no file stays in the remainder.
  leave  a blocker that shares no file with the task (intake blocks only on shared files, so somebody wrote that block on purpose), a shared built output, the text names the blocker, others wait on the task, or the task is not ours to touch.
Never: owner, game, protected (money, privacy, secrets, kid safety), running, in-progress, no-automerge, owner-merge, owner-worker, owner-order, held or parked tasks, a task with an open PR,
a batch or polish list, a groomer hold. At most 2 splits or moves a run, one action per task. Smart (owner, 21 Dec): a split never adds a PR (route()); the reverse move and the new first task are plan_reverse() and plan_first(). Test: test_5068_split_blocked.py."""
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_flags as HF, no_lane as NL

MAX_SPLITS = 2
BIG = {"effort:high", "effort:xhigh", "model:opus", "model:fable"}          # big work never joins a batch or another task (batch_plan.SKIP)
GROUPS = ("ordinary", "careful")          # the groomer's own groups; owner, game and protected tasks are never touched here
SKIP_LABELS = {"in-progress", "no-automerge", "owner-merge", "owner-worker", "owner-order", "owner-decision", "owner-reported", "owner-now", "keep-owner", "blocked", "verifying", "stuck", "waiting-owner", "held",
               "parked", "needs-orchestrator", *NL.NO_LANE, "later", "someday", "ready-for-human", "epic"}
STAGES = ("nightly", "weekly")
import churn as _CH
FILES_LINE = _CH.FILES_ANY      # review of 5093: the ONE Files pattern (a person's line, or the groomer's guessed one)
BOX = re.compile(r"\s*(?:-|\*|\d+[.)])\s+\[[ xX]\]")      # a checkbox point: an Acceptance point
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
def ineligible(n, ctx, pr_ok=False):
    """-> why this task is not ours to touch, or ''. pr_ok (the file guess, #5068 g4): an open PR does not stop a line being added to a text."""
    i = ctx["issues"].get(n) or {}
    labs = set(i.get("labels") or []); body = str(i.get("body") or "")
    if i.get("state") != "OPEN": return "not open"
    if labs & SKIP_LABELS: return "label " + sorted(labs & SKIP_LABELS)[0]
    if n in ctx["running"]: return "running"
    if not pr_ok and (i.get("open_pr") or n in ctx["prs_open"]): return "an open PR"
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
    if G.helps(n, ctx["blockers"]): return leave("other tasks wait on it (a split would close the number they wait on)")
    out.update(kind="split", blockers=bl, shared=sorted(shared), free=sorted(free), why=f"{len(shared)} file(s) shared with " + ", ".join(f"#{b}" for b in bl) + f", {len(free)} not")
    return out

# ---------- the split ----------
def parse_body(body):
    """-> (segments, '') or (None, why). A segment is (kind, text), kind text | files | block | point. A point keeps its indented continuation lines."""
    segs, acc, ended = [], False, False
    for l in str(body or "").splitlines():
        s = l.strip().lower()
        if l.startswith("#"): ended = False
        if acc and (l.startswith("#") or s.startswith(("out of scope", "moved from #"))): acc = False
        if acc and s and not POINT.match(l) and l[:1] not in " \t" and segs[-1] == ("text", "") and any(k == "point" for k, _ in segs): acc = False; ended = True      # the list ends at the first plain line after a blank one (`If never done:`, `Files:` of every filed task)
        if s.startswith("## acceptance"): acc = True; segs.append(("text", l)); continue
        if acc:
            if POINT.match(l): segs.append(("point", l))
            elif not l.strip(): segs.append(("text", l))
            elif l[:1] in " \t" and segs and segs[-1][0] == "point": segs[-1] = ("point", segs[-1][1] + "\n" + l)
            else: return None, "the Acceptance list has a line that is not a point"
        elif ended and BOX.match(l): return None, "an Acceptance point follows a plain line after the list: it is not clear which points belong to the list"      # review of 5093: never copy such points into every part
        elif FILES_LINE.match(l): segs.append(("files", l))
        elif _is_block(l): segs.append(("block", l))
        else: segs.append(("text", l))
    return segs, ""

def _fl(l, fl):
    """A Files line with the files `fl`; a guessed line (guess_files.py) stays marked as guessed."""
    return ("Files (groomer-guessed): " if _churn().GUESS.match(l) else "Files: ") + ", ".join(sorted(fl))

def _render(segs, keep, fl, blockers):
    out = ["Blocked by: " + ", ".join(f"#{b}" for b in blockers), ""] if blockers else []
    head, wrote = len(out), False
    for k, (kind, l) in enumerate(segs):
        if kind == "block": continue
        if kind == "files":
            if not wrote: out.append(_fl(l, fl)); wrote = True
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
        out.append(_fl(l, files(l) | set(fl)) if kind == "files" else l)
        if k == last: out += lines
    return "\n".join(out).rstrip("\n") + f"\n\nMoved from #{n}: its lines that touch the files of this task are in the list above (blocked-task split, #5068).\n"

def add_member(body, k, title, size=None):
    """A batch body with `- [ ] #k  title` after its last member line (the format of batch_plan); None when it has no member list."""
    ls = str(body or "").split("\n"); at = max((j for j, l in enumerate(ls) if re.match(r"\s*-\s*\[[ xX]\]\s*#\d+", l)), default=None)
    if at is None: return None
    import batch_plan as BP
    return BP.grown("\n".join(ls[:at + 1] + [f"- [ ] #{k}  {title}"] + ls[at + 1:]), BP.SIZE_GUESS if size is None else size)

def batch_ok(b, ctx, sizes=None):
    """An open batch that has not started, is ours and has room under the batch limits (batch_plan.has_room: members and lines, #6814)."""
    import batch_plan as BP, parked as PK
    i = ctx["issues"].get(b) or {}; L = set(i.get("labels") or [])
    return (i.get("state") == "OPEN" and PK.is_batch(i) and "ready-for-agent" in L and not L & (SKIP_LABELS | {"in-progress"}) and b not in ctx["running"] and not i.get("open_pr")
            and b not in ctx["prs_open"] and G.group_in(ctx, b) in GROUPS and "groomer hold" not in str(i.get("body")) and BP.has_room(i.get("body"), len(PK.members(i)), sizes or (BP.SIZE_GUESS,)))

def route(c, ctx, iss, free, rfiles=()):
    """-> {dest: [free, remainder], before, after, saved}. A split never adds a PR (owner, 21 Dec): each part goes where work exists, else it stands alone. Free part: an open batch of the
    same area + sub (not blocked) | a NEW batch (batch_plan.plan over the ready tasks + this part, when auto-batch is on) | alone. Remainder: the blocker's batch | the blocker itself
    (one blocker, not started) | an open batch blocked by the same blocker | alone."""
    import batch_plan as BP, parked as PK, hygiene_flags as HF
    labs = set(iss.get("labels") or []); tg = BP.tags(iss); bl = c["blockers"]; blk = lambda b: set(ctx["blockers"].get(b) or [])
    small = not labs & BIG and bool(labs & {"P1", "P2", "P3"})
    bts = [b for b in sorted(ctx["open"]) if PK.is_batch(ctx["issues"][b])]
    fd, rd = {"kind": "alone"}, {"kind": "alone"}
    if small and tg[0]:
        fd = next(({"kind": "batch", "n": b} for b in bts if BP.tags(ctx["issues"][b]) == tg and not blk(b) and batch_ok(b, ctx, [BP.size_of(free)])), fd)
        if fd["kind"] == "alone" and HF.on("auto-batch"):
            v = {"number": 10 ** 9, "title": free.get("title"), "state": "OPEN", "labels": sorted(labs - {"blocked"} | {"ready-for-agent"}), "body": free.get("body")}
            pl = BP.plan([{**ctx["issues"][n], "number": n, "state": "OPEN"} for n in ctx["open"]] + [v], set(ctx["prs_open"]))
            nb = next((x["members"] for x in pl if v["number"] in x["members"]), None)
            if nb: fd = {"kind": "newbatch", "members": nb[:-1]}
    if small:
        fit = lambda b: batch_ok(b, ctx, [BP.size_of(iss)] + [BP.size_of(free)] * (fd.get("n") == b))       # the remainder is at most the whole task
        own = next(({"kind": "batch", "n": b} for b in bts if set(PK.members(ctx["issues"][b])) & set(bl) and fit(b)), None)
        blk1 = {"kind": "blocker", "n": bl[0]} if len(bl) == 1 and not ineligible(bl[0], ctx) and fold_in(ctx["issues"][bl[0]].get("body"), ["- x"], 0, []) is not None else None
        free_b = next(({"kind": "issue", "n": x} for x in sorted(ctx["open"]) if x != iss.get("number") and x not in bl and rfiles and not ineligible(x, ctx) and "ready-for-agent" in ctx["issues"][x]["labels"] and not blk(x)
                        and not set(ctx["issues"][x]["labels"]) & BIG and files(_text(ctx["issues"][x])) == set(rfiles) and fold_in(ctx["issues"][x].get("body"), ["- x"], 0, []) is not None), None)
        same = next(({"kind": "batch", "n": b} for b in bts if tg[0] and BP.tags(ctx["issues"][b]) == tg and blk(b) and blk(b) <= set(bl) and fit(b)), None)
        rd = own or blk1 or free_b or same or rd
        if rd["kind"] != "alone" and fd["kind"] == "alone": fd = {"kind": "here"}          # the free part stays in the task itself (a move, not a new task)
    cost = lambda d: 1 - len(d["members"]) if d["kind"] == "newbatch" else int(d["kind"] in ("alone", "here"))      # a new batch is 1 PR and takes over the PRs of its ready members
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
    r = route(c, ctx, iss, free, rfiles)
    if r["after"] > r["before"]: return None, r, f"would add a PR (before {r['before']}, after {r['after']})" + "".join(f"; #{b} is not touched ({ineligible(b, ctx)}), it waits" for b in c["blockers"] if ineligible(b, ctx))
    rem = {"title": f"{title} (the part that waits for the blocker)", "body": _render(segs, stay, rfiles, c["blockers"] if r["dest"][1]["kind"] == "alone" else []),
           "ready": "ready-for-agent" in set(iss.get("labels") or []) and r["dest"][1]["kind"] == "alone"}
    free["ready"] = r["dest"][0]["kind"] in ("alone", "newbatch", "here")
    return [free, rem], r, ""

def _where(d, ctx):
    if d["kind"] == "alone": return "stands alone as its own task (its own PR)"
    if d["kind"] == "here": return "stays in this task itself (its Blocked-by line goes; the other part moved away: a move, no new task)"
    if d["kind"] == "newbatch": return f"a new batch with the ready tasks {', '.join('#%d' % m for m in d['members'])} (batch_plan)"
    t = ctx["issues"].get(d["n"]) or {}
    return ("joins the open batch" if d["kind"] == "batch" else "is added to the " + ("blocker" if d["kind"] == "blocker" else "free ready task naming exactly these files")) + f" #{d['n']} '{G._scrub(t.get('title'), 80)}', which says: {G._scrub(t.get('body'), 500)}"

def _guess_note(ctx, ids):
    """The reviewer must know when a file list is a guess (guess_files.py): the shared and free files are then a guess too."""
    g = [x for x in ids if _churn().GUESS.search(str((ctx["issues"].get(x) or {}).get("body") or ""))]
    return (f" GUESSED FILE LISTS: the Files line of {', '.join('#%d' % x for x in g)} was NOT written by a person, the groomer guessed it (groomer-guessed) from the text, the code or a PR; so the files named above are a guess: reject if the cut looks wrong." if g else "")

def _facts(c, ctx, r):
    return (f"BLOCKER FILES (script): the task names {len(c['mine'])} file(s); shared with the blocker: {', '.join(c['shared']) or 'none'}; not shared (free): {', '.join(c['free']) or 'none'}. "
            + " ".join(f"Blocker #{b} ({G._scrub((ctx['issues'].get(b) or {}).get('title'), 100)}) names: {', '.join(sorted(files(_text(ctx['issues'].get(b) or {})))[:12])}." for b in c["blockers"])
            + (f" WHERE THE PARTS GO: the free part {_where(r['dest'][0], ctx)}; the remainder {_where(r['dest'][1], ctx)}. PRs before the split: {r['before']}, after: {r['after']} (saved {r['saved']})." if r else "")
            + _guess_note(ctx, [c["issue"], *c["blockers"]]))

def _cut(bbody, shared):
    """The blocker's text cut by the files: its Acceptance lines that name a file of `shared` (moved) and the rest (stay). -> (segs, moved idx, stay idx, moved files, stay files, '') or (None,)*5 + (why,)."""
    sb, why = parse_body(bbody)
    if sb is None: return (None,) * 5 + (why or "an irregular Acceptance list",)
    if any(files(l) for kind, l in sb if kind == "text"): return (None,) * 5 + ("a file is named outside the blocker's Acceptance and Files lines",)
    idx = [k for k, (kind, _) in enumerate(sb) if kind == "point"]; mv = [k for k in idx if files(sb[k][1]) & shared]; st = [k for k in idx if k not in mv]
    if not mv or not st: return (None,) * 5 + ("no line to move, or nothing would stay in the blocker",)
    return sb, mv, st, set().union(*(files(sb[k][1]) for k in mv)), set().union(*(files(sb[k][1]) for k in st)), ""

def _stay(sb, st, sfiles, bbody, to):
    import world_map as WM
    return _render(sb, set(st), sfiles, WM.blockers(bbody)).rstrip("\n") + f"\n\nMoved to {to}: its lines that touch the files of that task are there (blocked-task move, #5068).\n"

def reverse_bodies(abody, bbody, n, b):
    """The reverse move: the blocker's Acceptance lines that name a file the task names move INTO the task, which drops its Blocked-by line; the blocker keeps the rest and neither names
    a file of the other afterwards. -> (new task text, new blocker text, '') or (None, None, why). Pure; the groomer runs it again on the live texts before it writes."""
    import groom_apply as GA
    sa, _ = parse_body(abody); fa = files(abody)
    sb, mv, st, mfiles, sfiles, why = _cut(bbody, fa & files(bbody))
    if sa is None or sb is None: return None, None, why or "the task has an irregular Acceptance list"
    if sfiles & (fa | mfiles): return None, None, "the blocker would still share a file with the task"
    na = fold_in(GA.release_text(abody, b), [sb[k][1] for k in mv], b, mfiles)
    return (na, _stay(sb, st, sfiles, bbody, f"#{n}"), "") if na else (None, None, "the task has no clean Acceptance list")

def first_bodies(bbody, shared, k):
    """-> (the new first task's text, the blocker's new text with 'Moved to #k') or (None, None)."""
    sb, mv, st, mfiles, sfiles, why = _cut(bbody, shared)
    return (None, None) if sb is None else (_render(sb, set(mv), mfiles, []), _stay(sb, st, sfiles, bbody, f"#{k}" if k else "the new first task"))

def swap_blocker(body, b, k): return "\n".join(re.sub(rf"#{b}\b", f"#{k}", l) if _is_block(l) else l for l in str(body or "").split("\n"))

def plan_reverse(iss, c, ctx):
    """-> ({new_text, b_text, pull}, '') or (None, why). One blocker, not started and ours, not big work; the task then shares no file with it and is free: PRs 2 -> 2."""
    if len(c["blockers"]) != 1: return None, "more than one blocker"
    b = c["blockers"][0]; bi = ctx["issues"].get(b) or {}
    if ineligible(b, ctx) or set(bi.get("labels") or []) & BIG: return None, f"the blocker #{b} is not touched ({ineligible(b, ctx) or 'big work'}), the move waits"
    na, nb, why = reverse_bodies(str(iss.get("body") or ""), str(bi.get("body") or ""), iss["number"], b)
    return ({"new_text": na, "b_text": nb, "pull": b}, "") if na else (None, why)

def plan_first(b, ctx):
    """The exception to 'never add a PR' (owner, 21 Dec): the blocker's piece that the waiting tasks need becomes a NEW small first task (1 PR more) only when it frees 3 or more open tasks or
    a P1, and nothing else can take it: no waiting task (reverse move), no free open batch of the blocker's area + sub, no other eligible open task naming those files. The waiting tasks swap
    the blocker's number for the new one. -> ({first, swap, shared, new_text}, '') or (None, why)."""
    import batch_plan as BP, parked as PK
    bi = ctx["issues"].get(b) or {}; bt = str(bi.get("body") or ""); labs = set(bi.get("labels") or [])
    if ineligible(b, ctx) or labs & BIG: return None, "the blocker is not touched"
    ws = [x for x in ctx["open"] if ctx["blockers"].get(x) == [b] and not ineligible(x, ctx) and files(_text(ctx["issues"][x])) & files(bt)]
    shared = set().union(*(files(_text(ctx["issues"][x])) & files(bt) for x in ws))
    nt, nb = first_bodies(bt, shared, 0)
    if nt is None or not ws: return None, "nothing to cut"
    sb, mv, st, mfiles, sfiles, _ = _cut(bt, shared)
    fr = [x for x in ws if not files(_text(ctx["issues"][x])) & sfiles]; ps = [G._prio_of(ctx["issues"][x]) for x in fr]
    if not (len(fr) >= 3 or {"P0", "P1"} & set(ps)): return None, f"it would free {len(fr)} task(s) and no P1: a new task is not worth a PR"
    if any(plan_reverse(ctx["issues"][x], {"blockers": [b]}, ctx)[0] for x in fr) or any(batch_ok(x, ctx) and BP.tags(ctx["issues"][x]) == BP.tags(bi) and not ctx["blockers"].get(x) for x in ctx["open"] if PK.is_batch(ctx["issues"][x])) \
            or any(t not in ws and t != b and not ineligible(t, ctx) and files(_text(ctx["issues"][t])) & mfiles for t in ctx["open"]): return None, "a task or batch can take that piece"
    pr = min(ps, key=G._prio_rank); pr = "P1" if pr == "P0" else pr
    lab = [l for l in sorted(labs) if l.startswith(("area:", "sub:", "model:", "effort:")) or l in ("pack", "core", "review")] + [pr, "ready-for-agent"]
    return {"first": {"title": f"{bi.get('title')} (first part: frees {', '.join('#%d' % x for x in fr)})"[:240], "body": nt, "labels": lab}, "swap": fr, "shared": sorted(shared), "new_text": nb}, ""

def _first_prop(b, ctx, f):
    p = G.proposal(b, "REWRITE", None, [], f"its first part frees {len(f['swap'])} task(s) and nothing can take it", source="script", new_text=f["new_text"]); p["kind"] = "blocked-move"
    p.update(first=f["first"], swap=f["swap"], shared=f["shared"], count={"before": 1, "after": 2, "saved": -1}, freed=len(f["swap"]), moved=1, blockers=[])
    p["facts"] = (f"THIS ONE ADDS A PR (before 1, after 2): the blocker's lines that name {', '.join(f['shared'])} become a NEW first task '{f['first']['title']}' ({G._scrub(f['first']['body'], 600)}), "
                  f"which frees {', '.join('#%d' % x for x in f['swap'])} ({', '.join(G._prio_of(ctx['issues'][x]) for x in f['swap'])}); they swap this blocker's number for the new task's. No waiting task, free batch or open task can take that piece." + _guess_note(ctx, [b, *f["swap"]]))
    return p, {b, *f["swap"]}

def _split_prop(n, c, ctx, ch, r):
    p = G.proposal(n, "SPLIT", None, [], c["why"], source="script", children=ch); p["kind"] = "blocked-split"
    p["dest"] = r["dest"]; p["count"] = {k: r[k] for k in ("before", "after", "saved")}; p["freed"] = int(r["dest"][0]["kind"] == "here"); p["moved"] = p["freed"]; p["facts"] = _facts(c, ctx, r)
    return p, {n} | {d["n"] for d in r["dest"] if d.get("n")}

def _move_prop(n, c, ctx, rv):
    p = G.proposal(n, "REWRITE", None, [], c["why"], source="script", new_text=rv["new_text"]); p["kind"] = "blocked-move"; p["pull"] = rv["pull"]; p["b_text"] = rv["b_text"]
    p["count"] = {"before": 2, "after": 2, "saved": 0}; p["freed"] = p["moved"] = 1
    p["facts"] = _facts(c, ctx, None) + f" THE REVERSE MOVE: the blocker #{rv['pull']} gives its lines that name the shared files to this task (NEW TEXT above), so this task has no blocker and is free; the blocker becomes: {G._scrub(rv['b_text'], 900)} PRs before: 2, after: 2."
    return p, {n, rv["pull"]}

def proposals(ctx, cap=None):
    """-> (proposals, {candidates, refused: [(issue, why)], costs: [{issue, before, after, saved}]}). Per task the best of the split and the reverse move: most PRs saved, then most tasks freed, then
    the fewest issues touched. One action per task per run, at most `cap` (MAX_SPLITS) in all; the lowest numbers first."""
    cap = MAX_SPLITS if cap is None else cap
    props, cand, refused, costs, used = [], 0, [], [], set()
    for n in sorted(ctx["open"]):
        c = classify(n, ctx)
        if c["kind"] == "leave": continue
        cand += 1; iss = ctx["issues"][n]
        if len(props) >= cap: continue
        ch, r, why = plan_split(iss, c, ctx); rv, why2 = plan_reverse(iss, c, ctx)
        opts = ([_split_prop(n, c, ctx, ch, r)] if ch else []) + ([_move_prop(n, c, ctx, rv)] if rv else [])
        if not opts:
            refused.append((n, why if not why2 else f"{why}; reverse move: {why2}"))
            if r: costs.append({"issue": n, "before": r["before"], "after": r["after"], "saved": r["saved"]})
            continue
        p, ts = min(opts, key=lambda o: (-o[0]["count"]["saved"], -o[0]["freed"], len(o[1])))
        if ts & used: refused.append((n, f"another change in this run touches #{sorted(ts & used)[0]}")); continue
        used |= ts; p["blockers"] = list(c["blockers"]); props.append(p)
    for b in sorted({b for x in ctx["open"] for b in ctx["blockers"].get(x) or []}):
        f, _ = plan_first(b, ctx) if len(props) < cap else (None, "")
        if f:
            p, ts = _first_prop(b, ctx, f)
            if not ts & used: used |= ts; props.append(p)
    return props, {"candidates": cand, "refused": refused, "costs": costs}

def verify_move(p, iss, ctx):
    """The deterministic check of a reverse move: the script finds the same move on the live facts, and every line of both issues is in exactly one of them afterwards."""
    try:
        n = p["issue"]
        if p.get("first"):
            f, why = plan_first(n, ctx)
            return (True, "") if f and all(f[k] == p.get(k) for k in ("first", "swap", "shared", "new_text")) else (False, why or "the first task is not what the script finds now")
        c = classify(n, ctx); rv, why = plan_reverse(iss, c, ctx) if c["kind"] == "split" else (None, "the class is not ours")
        if not rv: return False, why
        if (rv["new_text"], rv["b_text"], rv["pull"]) != (p.get("new_text"), p.get("b_text"), p.get("pull")): return False, "the move is not what the script finds now"
        old = G.points(iss.get("body")) + G.points(ctx["issues"][rv["pull"]].get("body"))
        if _count(old) != _count(G.points(rv["new_text"]) + G.points(rv["b_text"])): return False, "a line of the two issues is not in exactly one of them"
        return True, ""
    except Exception as e: return False, f"check failed: {e!r}"[:120]

def _totals(recs):
    out, last = {"splits": 0, "prs_saved": 0, "prs_added": 0, "refused_cost": 0, "moves": 0, "freed": 0}, {}
    for r in recs:
        for e in (r.get("sb") or {}).get("log") or []:
            if e.get("state") == "applied":
                out["splits"] += e.get("split", 1); out["prs_saved"] += max(0, e["saved"]); out["prs_added"] += max(0, -e["saved"]); out["moves"] += e.get("moves", 0); out["freed"] += e.get("freed", 0)
            elif e.get("state") == "refused": last[e["issue"]] = -e["saved"]
    out["refused_cost"] = sum(last.values()); return out

def totals(runs, now, days=7):
    """-> {splits, prs_saved, prs_added, refused_cost, moves, freed} over the groomer's run records of the last `days` (the tree check prints it). A refused task counts once (its latest refusal)."""
    return _totals(G._jsonl(Path(runs) / G.RUNLOG, now - days * 86400))

# ---------- the deterministic check (groom.verify): refuses unless every rule holds ----------
def _count(points):
    out = {}
    for p in points: k = G._pt_text(p); out[k] = out.get(k, 0) + 1
    return out

def target_live(t, tc, ctx, sizes=None):
    """The live re-read before the write (groom_apply): the target is still open, not started, ours, with its Blocked-by unchanged and room in a batch. -> why not, or ''."""
    import batch_plan as BP, parked as PK, world_map as WM
    L = set(tc.get("labels") or [])
    if tc.get("state") != "OPEN" or L & (SKIP_LABELS | {"in-progress"}) or t in ctx["running"]: return "it is closed, started or not ours"
    if G.group_of({**(ctx["issues"].get(t) or {}), **tc}, ctx["issues"], running=t in ctx["running"]) not in GROUPS: return "it is not ours to touch"
    if WM.blockers(tc.get("body")) != WM.blockers((ctx["issues"].get(t) or {}).get("body")): return "its Blocked-by changed"
    if PK.is_batch(tc) and ("ready-for-agent" not in L or not BP.has_room(tc.get("body"), len(PK.members(tc)), sizes or (BP.SIZE_GUESS,))): return "the batch started or is full"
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
            if d["kind"] in ("blocker", "issue") and (fold_in(t, pts_of(part["body"]), n, []) is None or G.lost_points(G.points(t) + G.points(part["body"]), fold_in(t, pts_of(part["body"]), n, []))): return False, "a line would be lost in the target"
            if d["kind"] == "batch" and add_member(t, 0, "x") is None: return False, "the batch has no member list"
        if files(f"{free.get('title')}\n{free.get('body')}") & files(f"{rem.get('title')}\n{rem.get('body')}"): return False, "both parts name the same file"
        return True, ""
    except Exception as e: return False, f"check failed: {e!r}"[:120]

# ---------- by hand, read only: what it would do now (the owner sees this before the switch goes on) ----------
def would(ctx):
    """-> {splits, moves, firsts, prs_saved, prs_added, freed, candidates, stopped: [(issue, why)], left: {why: n}}: the proposals of the finder now, with NO per-run cap (a real run makes {MAX_SPLITS} at most). Pure."""
    props, info = proposals(ctx, cap=10 ** 6)      # review of 5093: the cap is a parameter, no global is changed
    left = {}
    for n in ctx["open"]:
        c = classify(n, ctx)
        if c["kind"] == "leave" and c["why"] != "no open blocker": k = re.sub(r"#\d+", "#n", c["why"]).strip(); left[k] = left.get(k, 0) + 1
    first = [p for p in props if p.get("first")]
    return {"splits": sum(1 for p in props if p.get("kind") == "blocked-split" and not p["moved"]), "moves": sum(1 for p in props if p["moved"] and not p.get("first")), "firsts": len(first),
            "prs_saved": sum(max(0, p["count"]["saved"]) for p in props), "prs_added": sum(max(0, -p["count"]["saved"]) for p in props), "freed": sum(p["freed"] for p in props),
            "candidates": info["candidates"], "stopped": sorted(info["refused"]), "left": left}

def _lines(w, title):
    out = [title, f"  would make now: {w['splits']} split(s), {w['moves']} move(s), {w['firsts']} new first task(s); PRs saved {w['prs_saved']}, PRs added {w['prs_added']}; tasks freed {w['freed']}   (a run makes {MAX_SPLITS} at most)",
           f"  blocked tasks that share a part of their files with a blocker: {w['candidates']}; stopped: {len(w['stopped'])}"]
    out += [f"    #{n}: {why}" for n, why in w["stopped"]]
    out.append("  left alone by class: " + ("; ".join(f"{v} x {k}" for k, v in sorted(w["left"].items(), key=lambda x: (-x[1], x[0]))) or "none"))
    return out

def main(argv=None):
    """python3 tools/runner/split_blocked.py --would [--with-guesses] [--cache FILE] [--runs DIR]   read only; exit 0, 2 = not readable or an unknown flag."""
    import argparse, os, time
    ap = argparse.ArgumentParser(prog="split_blocked.py", add_help=True)
    ap.add_argument("--would", action="store_true", help="print what the split would do now (read only)"); ap.add_argument("--with-guesses", action="store_true", help="also count with the script's file guesses added in memory")
    ap.add_argument("--cache", help="a gh cache file (default: gh_cache.json in --runs)"); ap.add_argument("--runs", help="the .runs folder (default RUNNER_RUNS or ./.runs next to this file)")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return 2 if e.code else 0
    if not a.would: print("usage: split_blocked.py --would [--with-guesses] [--cache FILE] [--runs DIR]", file=sys.stderr); return 2
    runs = Path(a.runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs"); src = Path(a.cache) if a.cache else runs / "gh_cache.json"
    try:
        g = json.loads(src.read_text(encoding="utf-8"))
        for name in HF.FLAGS: os.environ.setdefault("HYGIENE_" + name.upper().replace("-", "_"), HF.state(name, runs / "hygiene_flags.json"))      # the flags as the runs folder says; read only, no runner
        G.IO["world"] = lambda: G._read(runs / "world_map.json", {}); G.IO["events"] = lambda: []
        if not g.get("open_complete"): print(f"Split dry count: the open list in {src.name} is not complete; nothing is claimed."); return 2
        ctx = G.world(time.time(), g)
    except (OSError, ValueError, TypeError, KeyError) as e:
        print(f"Split dry count: UNKNOWN (could not read {src}: {str(e)[:120]}); nothing is claimed."); return 2
    n_bl = sum(1 for n in ctx["open"] if ctx["blockers"].get(n))
    print(f"Split dry count (read only; {src.name}; {len(ctx['open'])} open tasks, {n_bl} with an open blocker; the split switch is {HF.state('split-blocked')}, nothing is written):")
    print("\n".join(_lines(would(ctx), "Now:")))
    if a.with_guesses:
        import guess_files as GF
        found, unfound, lack = GF.script_guesses(ctx)
        issues = dict(ctx["issues"])
        for n, hits, _ in found: issues[n] = {**issues[n], "body": GF.add_line(issues[n].get("body"), [h["file"] for h in hits])}
        print(f"Names no file: {len(lack)} task(s) (blocked tasks and blockers); eligible {len(found) + len(unfound)}; the script alone fills {len(found)} (in memory only), {len(unfound)} would go to the groomer's proposer (not counted here).")
        print("\n".join(_lines(would(dict(ctx, issues=issues)), "With the script's guesses:")))
    return 0

if __name__ == "__main__": sys.exit(main())
