"""#5068 (g) (owner idea, 21 Dec 2026, 18:20): the groomer splits blocked tasks. A task with an open `Blocked by` often has one part that really touches the blocker's files and
a bigger part that does not; the whole task then waits for nothing. Script only, zero tokens: it reads the files each side names (the reader of churn.py, the one that wrote the
block at intake), and PROPOSES in the groomer's schema (source script). Every proposal then takes the groomer's two keys (evidence check by script, the Opus reviewer who sees the
blocker's files), the caps, the backup log and the undo (groom.run / groom_apply). Nothing here writes to GitHub. Switch: flag `split-blocked` (off | on), lands OFF; the groomer's
own mode (`groom`: off | shadow | on) still decides shadow or apply, exactly as for board_rules.
Classes per open, not running task with an open `Blocked by` (unknown files on either side = leave):
  drop   a blocker shares no file with the task and the text never names it elsewhere: the block itself is wrong -> REWRITE without that number.
  split  some files shared, some not -> SPLIT in two: the free part (the Acceptance lines that name only files the blocker does not name; parent's P level, labels, ready-for-agent)
         and the remainder (everything else; keeps the `Blocked by` line). A line that names no file stays in the remainder.
  leave  everything shared, a shared built output, the text names the blocker, others wait on the task, or the task is not ours to touch.
Never: owner, game, protected (money, privacy, secrets, kid safety), running, in-progress, no-automerge, owner-merge, owner-worker, owner-order, held or parked tasks, a task with an open PR,
a batch or polish list, a groomer hold. At most 2 splits and 5 drops a run. Test: test_5068_split_blocked.py."""
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_flags as HF

MAX_SPLITS, MAX_DROPS = 2, 5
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
    """-> {issue, kind: drop | split | leave, why, blockers, shared, free, mine}. Pure."""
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
    drop = [b for b in bl if not (mine & per[b])]
    out["mine"] = sorted(mine)
    if drop:
        out.update(kind="drop", blockers=drop, why="no file in common with " + ", ".join(f"#{b}" for b in drop) + " and the text does not name it")
        return out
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
        if acc and (l.startswith("#") or s.startswith("out of scope")): acc = False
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

def plan_split(iss, c):
    """-> (children, '') or (None, why). The partition is by the files each Acceptance line names: only files the blocker does not name = the free part; a line that names a shared
    file, or no file at all, stays. A file named on both sides moves its line back, until nothing is named on both sides."""
    segs, why = parse_body(iss.get("body"))
    if segs is None: return None, why
    title = str(iss.get("title") or "")
    if files(title): return None, "the title names a file"
    if any(files(l) for kind, l in segs if kind == "text"): return None, "a file is named outside the Acceptance and Files lines"
    idx = [k for k, (kind, _) in enumerate(segs) if kind == "point"]
    if len(idx) < 2: return None, "fewer than 2 Acceptance points"
    shared = set(c["shared"]); fr = {k for k in idx if files(segs[k][1]) and not files(segs[k][1]) & shared}
    while True:
        stay_files = shared.union(*(files(segs[k][1]) for k in idx if k not in fr))
        back = {k for k in fr if files(segs[k][1]) & stay_files}
        if not back: break
        fr -= back
    if not fr: return None, "no Acceptance line names only files the blocker does not name"
    stay = set(idx) - fr
    if not stay: return None, "nothing stays with the blocker"
    ffiles = set().union(*(files(segs[k][1]) for k in fr)); rfiles = set(c["mine"]) - ffiles
    labs = set(iss.get("labels") or [])
    return [{"title": f"{title} (the part that does not touch the blocker)", "body": _render(segs, fr, ffiles, []), "ready": True},
            {"title": f"{title} (the part that waits for the blocker)", "body": _render(segs, stay, rfiles, c["blockers"]), "ready": "ready-for-agent" in labs}], ""

def _facts(c, ctx):
    return (f"BLOCKER FILES (script): the task names {len(c['mine'])} file(s); shared with the blocker: {', '.join(c['shared']) or 'none'}; not shared: {', '.join(c['free']) or 'none'}. "
            + " ".join(f"Blocker #{b} ({G._scrub((ctx['issues'].get(b) or {}).get('title'), 100)}) names: {', '.join(sorted(files(_text(ctx['issues'].get(b) or {})))[:12])}." for b in c["blockers"]))

def proposals(ctx):
    """-> (proposals, {candidates, refused: [(issue, why)]}). At most MAX_SPLITS splits and MAX_DROPS drops; the lowest numbers first."""
    props, cand, refused, n_split, n_drop = [], 0, [], 0, 0
    for n in sorted(ctx["open"]):
        c = classify(n, ctx)
        if c["kind"] == "leave": continue
        cand += 1; iss = ctx["issues"][n]
        if c["kind"] == "drop":
            if n_drop >= MAX_DROPS: continue
            import groom_apply as GA
            nt = iss.get("body") or ""
            for b in c["blockers"]: nt = GA.release_text(nt, b)
            p = G.proposal(n, "REWRITE", None, [], c["why"], source="script", new_text=nt); p["kind"] = "blocked-drop"; n_drop += 1
        else:
            if n_split >= MAX_SPLITS: continue
            ch, why = plan_split(iss, c)
            if not ch: refused.append((n, why)); continue
            p = G.proposal(n, "SPLIT", None, [], c["why"], source="script", children=ch); p["kind"] = "blocked-split"; n_split += 1
        p["blockers"] = list(c["blockers"]); p["facts"] = _facts(c, ctx); props.append(p)
    return props, {"candidates": cand, "refused": refused}

# ---------- the deterministic check (groom.verify): refuses unless every rule holds ----------
def _count(points):
    out = {}
    for p in points: k = G._pt_text(p); out[k] = out.get(k, 0) + 1
    return out

def verify(p, iss, ctx):
    """-> (ok, why). Recomputes the class from the live facts; the proposal must say exactly what the script would."""
    try:
        n = p["issue"]; c = classify(n, ctx)
        if c["kind"] != ("drop" if p["kind"] == "blocked-drop" else "split") or c["blockers"] != sorted(p.get("blockers") or []): return False, "the blocker facts changed or the class is not ours"
        if p["kind"] == "blocked-drop":
            import groom_apply as GA
            nt = iss.get("body") or ""
            for b in c["blockers"]: nt = GA.release_text(nt, b)
            return (True, "") if p.get("new_text") == nt else (False, "the new text is more than the dropped Blocked-by number")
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
        if WM.blockers(rem.get("body")) != c["blockers"]: return False, "the remainder does not keep exactly the Blocked-by line"
        if files(f"{free.get('title')}\n{free.get('body')}") & files(f"{rem.get('title')}\n{rem.get('body')}"): return False, "both parts name the same file"
        return True, ""
    except Exception as e: return False, f"check failed: {e!r}"[:120]
