"""#840: the mechanical main merge + rebuild (no model). Before a review and before a merge the runner brings the PR branch up to date:
merge origin/main in, rebuild the two built files, keep one budget line per suite, push. Only a conflict in some OTHER file goes to the resolver (#262).
  - a conflict only in oren2/index.html / oren2/cf/public/index.html is solved by rebuilding from the merged sources
  - a conflict in oren2/tests/budget.txt is solved by keeping every line once (the higher budget wins); .gitattributes has `merge=union` for it
  - a conflict in one of LIST_FILES where every hunk only ADDED lines keeps both sides (resolve_list, #5281); CI on the new head decides
  - behind main -> merge (the #991 rule: never merge on a CI run that did not see the current main)
sync() takes the git runner as an argument so tests can fake it: run(cmd, cwd=, log=) -> (rc, out)."""
import json, re, sys
from pathlib import Path

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")
BUDGET = "oren2/tests/budget.txt"
MARK = re.compile(r"^(<{7}|={7}|>{7})")
# #5281: THE short list of files that hold one entry per line in sorted order (test_list_files.py checks it). The owner script registry
# needs none: it is one file per script.
LIST_FILES = ("tools/runner/alarm_names.py", "tools/runner/hygiene_flags.py", "tools/runner/test_state_formats.py", "tools/runner/owner_todo_seed.json", "tools/move/test_switch.py")
ENTRY = re.compile(r'^(?:    "([^"]+)"\s*:|OTHER\["([^"]+)"\]\s*=)')

def entry_key(line):
    """The sort key of one entry line of a list file, None when the line is no entry (.json: its slug; python: the dict / OTHER key)."""
    if line.startswith("{"):
        try: return json.loads(line.rstrip().rstrip(",")).get("slug")
        except ValueError: return None
    m = ENTRY.match(line)
    return (m[1] or m[2]) if m else None

def _added(base, side, norm):
    """The lines `side` added to `base`, per gap (before base[0], ..., after the last one); None when a base line is gone or changed."""
    gaps, i = [[] for _ in range(len(base) + 1)], 0
    for line in side:
        if i < len(base) and norm(line) == norm(base[i]): i += 1
        else: gaps[i].append(line)
    return gaps if i == len(base) else None

def resolve_list(path, text):
    """Pure (#5281): `text` of a list file with diff3 conflict markers -> the file with BOTH sides' added lines (entry lines in sorted order),
    or None: a hunk that changed or removed a line, one key added twice with two values, or a result that does not parse."""
    is_json = path.endswith(".json")
    norm = (lambda l: l.rstrip().rstrip(",")) if is_json else (lambda l: l)      # .json: a new last entry puts a comma on the one before it
    out, part, hunk = [], None, None
    for line in text.split("\n"):
        if part is None and line.startswith("<<<<<<<"): part, hunk = 0, ([], [], [])      # ours, base, theirs
        elif part == 0 and line.startswith("|||||||"): part = 1
        elif part == 1 and line == "=======": part = 2
        elif part == 2 and line.startswith(">>>>>>>"):
            ours, base, theirs = hunk; a, b = _added(base, ours, norm), _added(base, theirs, norm)
            if a is None or b is None: return None
            for i, (x, y) in enumerate(zip(a, b)):
                gap = x + y
                if all(entry_key(l) is not None for l in gap):
                    gap = sorted({norm(l): l for l in gap}.values(), key=entry_key)
                    if len({entry_key(l) for l in gap}) != len(gap): return None
                out += gap + base[i:i + 1]
            part = None
        elif part is not None: hunk[part].append(line)
        else: out.append(line)
    if part is not None: return None
    if is_json:
        rows = [i for i, l in enumerate(out) if l.startswith("{")]
        for i in rows: out[i] = norm(out[i]) + ("" if i == rows[-1] else ",")
    res = "\n".join(out)
    try: json.loads(res) if is_json else compile(res, path, "exec")
    except (ValueError, SyntaxError): return None
    return res

def dedupe_budget(text):
    """Pure: one line per suite (the line with the higher number of seconds wins, at the first place); comments, blanks and conflict markers
    of a union merge stay or go (markers go). 'default' counts as a suite."""
    out, at, val = [], {}, {}
    for line in text.splitlines():
        if MARK.match(line): continue
        s = line.strip()
        if not s or s.startswith("#"): out.append(line); continue
        f = s.split()
        name, num = f[0], (int(f[1]) if len(f) > 1 and f[1].isdigit() else 0)
        if name in at:
            if num > val[name]: out[at[name]], val[name] = line, num
            continue
        at[name], val[name] = len(out), num
        out.append(line)
    return "\n".join(out) + "\n"

def duplicates(text):
    """Pure: suite names that budget.txt lists more than once."""
    seen, dup = set(), []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"): continue
        k = s.split()[0]
        if k in seen and k not in dup: dup.append(k)
        seen.add(k)
    return dup

def split_conflicts(files):
    """Pure: conflicted files -> (rebuildable: built files and budget.txt, other)."""
    mech = [f for f in files if f in BUILT or f == BUDGET]
    return mech, [f for f in files if f not in mech]

def pr_files_unchanged(git, old_head, new_head, main_ref):
    """Pure decision over git(args) -> (rc, stdout) (#1784): after main was merged forward (old_head -> new_head, new_head contains main_ref),
    did the merge change NONE of the files the PR changes? True = the PR's own diff is the same (same file set, same content of each file), so the
    old review verdict and the owner's merge-OK still describe it. Anything unreadable, a file main also changed, or a changed file set = False."""
    if old_head == new_head: return True
    rc, mb = git(["merge-base", old_head, main_ref])
    if rc or not mb.strip(): return False
    rc1, a = git(["diff", "--name-only", mb.strip(), old_head])
    rc2, b = git(["diff", "--name-only", main_ref, new_head])
    if rc1 or rc2: return False
    fa, fb = {x for x in a.split("\n") if x}, {x for x in b.split("\n") if x}
    if fa != fb or not fa: return False
    for f in fa:
        r1, x = git(["rev-parse", f"{old_head}:{f}"]); r2, y = git(["rev-parse", f"{new_head}:{f}"])
        if bool(r1) != bool(r2) or (not r1 and x.strip() != y.strip()): return False       # both present and equal, or both deleted
    return True

def _own_lines(diff):
    """Pure (#3596): the PR's own changed lines of a `git diff -U0` text: [(file, '+text' | '-text')], hunk headers, index lines and context dropped
    (a line number moves when main adds text above it; the PR's own added/removed lines do not)."""
    out, cur, hunk = [], "", False
    for ln in (diff or "").split("\n"):
        if ln.startswith("diff --git "): cur, hunk = ln, False
        elif ln.startswith("@@"): hunk = True
        elif hunk and ln[:1] in ("+", "-"): out.append((cur, ln))
        elif not hunk and ln.startswith(("new file", "deleted file", "rename ", "old mode", "new mode", "Binary files")): out.append((cur, ln))
    return out

def only_clean_merges(git, old_head, new_head, main_ref):
    """Pure decision over git(args) -> (rc, stdout) (#3596 review): every commit on the PR's own line (first parent) between old_head and new_head is what the mechanical main merge
    (sync) makes. A two-parent merge of main_ref (its second parent is already in main) whose tree is git's own merge of its two parents (`git merge-tree --write-tree`), or
    differs from it only in BUILT files and budget.txt, with conflicts only there (#5149): nothing else was typed into it by hand. Or a one-parent commit that changes only those
    files (#5149: 'Rebuild index.html after merging main'; CI is red when a built file differs from a fresh build). Any other plain commit can move or reorder a PR line without
    changing the set of +/- lines. Anything unreadable, an octopus merge, none = False."""
    rc, revs = git(["rev-list", "--first-parent", "--parents", f"{old_head}..{new_head}"])
    rows = [r.split() for r in revs.split("\n") if r.strip()]
    if rc or not rows: return False
    mech = {*BUILT, BUDGET}
    for r in rows:
        if len(r) == 2:
            rc1, files = git(["diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", r[0]])
            if rc1 or not files.strip() or not set(files.split("\n")) - {""} <= mech: return False
            continue
        if len(r) != 3: return False
        rc1, mt = git(["merge-tree", "--write-tree", "--name-only", "--no-messages", r[1], r[2]])
        lines = [x for x in mt.split("\n") if x.strip()]                            # the tree, then the conflicted files
        lists = set(lines[1:]) & set(LIST_FILES)
        if rc1 not in (0, 1) or not lines or not set(lines[1:]) - lists <= mech: return False
        if lists and not _lists_as_scripted(git, r, lists): return False
        rc2, changed = git(["diff", "--name-only", "--no-renames", lines[0].strip(), r[0]])
        if rc2 or not {x for x in changed.split("\n") if x} <= mech | lists: return False
        if git(["merge-base", "--is-ancestor", r[2], main_ref])[0]: return False       # the merged-in side is not main
    return True

def _lists_as_scripted(git, row, lists):
    """(#5281) True when every conflicted list file of the merge commit row = [commit, parent, main] holds exactly what resolve_list makes."""
    rc, mt = git(["-c", "merge.conflictStyle=diff3", "merge-tree", "--write-tree", "--name-only", "--no-messages", row[1], row[2]])
    if rc not in (0, 1) or not mt.strip(): return False
    for f in lists:
        r1, marked = git(["show", f"{mt.split()[0]}:{f}"]); r2, got = git(["show", f"{row[0]}:{f}"])
        want = None if r1 or r2 else resolve_list(f, marked)
        if want is None or want.rstrip("\n") != got.rstrip("\n"): return False
    return True

def _own_diffs(git, old_head, new_head, main_ref):
    """(#3596, #4719) The PR's own diff of each head against its merge-base with main_ref: (old_diff, new_diff), None when anything is unreadable."""
    rc, mb_old = git(["merge-base", old_head, main_ref]); rc2, mb_new = git(["merge-base", new_head, main_ref])
    if rc or rc2 or not mb_old.strip() or not mb_new.strip(): return None
    rc1, a = git(["diff", "-U0", "--no-color", "--no-renames", mb_old.strip(), old_head]); rc2, b = git(["diff", "-U0", "--no-color", "--no-renames", mb_new.strip(), new_head])
    return None if rc1 or rc2 else (a, b)

def pr_diff_unchanged(git, old_head, new_head, main_ref):
    """Pure decision over git(args) -> (rc, stdout) (#3596, the real PR 3558 case): main was merged into the PR branch (old_head -> new_head) and the merge also
    changed a PR file (in another region, git merged it cleanly, so pr_files_unchanged says no). True = the PR's OWN diff against its main base is the same
    before and after (same files, same added/removed lines, same order) and the way from old_head to new_head is clean merges of main only (only_clean_merges), so the review and the owner's merge-OK still describe the PR. A new_head that does not
    contain old_head, any extra PR line, a new/removed file or anything unreadable = False. Needs old_head to be an ancestor of new_head (main merged into it)."""
    if old_head == new_head: return True
    if git(["merge-base", "--is-ancestor", old_head, new_head])[0]: return False
    if not only_clean_merges(git, old_head, new_head, main_ref): return False
    ab = _own_diffs(git, old_head, new_head, main_ref)
    if ab is None: return False
    a, b = ab
    la, lb = _own_lines(a), _own_lines(b)
    return bool(la) and la == lb

def _own_by_file(diff):
    """Pure (#4719): `_own_lines` grouped by file path: {path: [line, ...]}."""
    out = {}
    for hdr, ln in _own_lines(diff):
        m = re.match(r"diff --git a/(.*) b/(.*)$", hdr); out.setdefault(m[2] if m else hdr, []).append(ln)
    return out

def harmless_delta(git, old_head, new_head, main_ref, harmless):
    """Decision over git(args) -> (rc, stdout) (#4719): new_head contains old_head and the PR's OWN diff differs between the two heads ONLY in files for which
    `harmless(path)` is True (tests, docs; the caller's rule also refuses permission, settings and secret paths). Main merged in between is not a difference
    (the own diff is measured against each head's merge-base with main_ref). Same diff (nothing differs), a non-ancestor, any other file or anything unreadable = False."""
    if old_head == new_head or git(["merge-base", "--is-ancestor", old_head, new_head])[0]: return False
    ab = _own_diffs(git, old_head, new_head, main_ref)
    if ab is None: return False
    a, b = ab
    fa, fb = _own_by_file(a), _own_by_file(b)
    changed = [f for f in set(fa) | set(fb) if fa.get(f) != fb.get(f)]
    return bool(changed) and all(harmless(f) for f in changed)

def _rev(run, wt, ref): return run(["git", "rev-parse", ref], cwd=wt)[1].strip()

def sync(run, wt, remote, main, br, python=sys.executable, log=None):
    """Merge remote/main into the branch checked out in wt, rebuild, dedupe budget.txt, commit what changed, push to br.
    -> (rc, text, new_sha): 0 ok (new_sha '' = nothing pushed), 2 conflict in a non-mechanical file (files in text), 5 push failed (git's output in text),
    7 build/commit failed."""
    wt = str(wt)
    ident = [] if run(["git", "config", "user.email"], cwd=wt)[1].strip() else ["-c", "user.name=runner", "-c", "user.email=runner@localhost"]   # no git identity (CI, fresh box): a merge commit would fail as "identity unknown", looking like a conflict
    run(["git", "fetch", "-q", remote], cwd=wt, log=log)
    rc, out = run(["git", *ident, "merge", "--no-edit", "-X", "renormalize", f"{remote}/{main}"], cwd=wt, log=log)
    if rc:
        files = run(["git", "diff", "--name-only", "--diff-filter=U"], cwd=wt, log=log)[1].split()
        mech, other = split_conflicts(files)
        lists = {}                                           # #5281: list files where both sides only added lines
        for f in [f for f in other if f in LIST_FILES]:
            if run(["git", "checkout", "--conflict=diff3", "--", f], cwd=wt, log=log)[0]: continue
            text = resolve_list(f, (Path(wt) / f).read_text(encoding="utf-8"))
            if text is not None: lists[f] = text
        other = [f for f in other if f not in lists]
        if other or not files:
            run(["git", "merge", "--abort"], cwd=wt, log=log)
            return 2, "CONFLICTS (fix by hand, or send back to the lane):\n" + "\n".join(other or files), ""
        for f in mech:                                       # the merged text is rebuilt / deduped below; this only clears the conflict state
            if f == BUDGET:
                p = Path(wt) / f
                p.write_text(dedupe_budget(p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
            else:
                run(["git", "checkout", "--ours", "--", f], cwd=wt, log=log)
            run(["git", "add", "--", f], cwd=wt, log=log)
        for f, text in lists.items():
            (Path(wt) / f).write_text(text, encoding="utf-8", newline="\n")
            run(["git", "add", "--", f], cwd=wt, log=log)
        if run(["git", *ident, "commit", "-q", "--no-edit"], cwd=wt, log=log)[0]:
            run(["git", "merge", "--abort"], cwd=wt, log=log)
            return 7, "could not commit the merge of main", ""
    b = Path(wt) / BUDGET
    if b.exists():
        old = b.read_text(encoding="utf-8")
        if duplicates(old): b.write_text(dedupe_budget(old), encoding="utf-8", newline="\n")
    if (Path(wt) / "oren2" / "build_talents.py").exists():   # #594: a merge of main leaves index.html stale -> CI red (#503)
        rc, out = run([python, "build_talents.py"], cwd=str(Path(wt) / "oren2"), log=log)   # game-tree-ok (#1378): inside the exists() check above
        if rc: return 7, "build_talents.py failed after merging main: " + out[-300:], ""
        run(["git", "add", "--", *BUILT], cwd=wt, log=log)
    if b.exists(): run(["git", "add", "--", BUDGET], cwd=wt, log=log)
    if run(["git", "diff", "--cached", "--quiet"], cwd=wt)[0]:
        if run(["git", *ident, "commit", "-q", "-m", "Rebuild index.html after merging main (#594, #840)"], cwd=wt, log=log)[0]:
            return 7, "could not commit the rebuilt index.html after merging main", ""
    if _rev(run, wt, "HEAD") == _rev(run, wt, f"{remote}/{br}"): return 0, "", ""
    rc, pout = run(["git", "push", "-q", remote, f"HEAD:{br}"], cwd=wt, log=log)
    if rc: return 5, pout, ""
    return 0, "", _rev(run, wt, "HEAD")

def _main_touches_pr(run, root, remote, main, br, log):
    """#5547: False only when git says for sure that main changed no file of the PR since they split, and the PR has no game file (its build can be stale)."""
    if run(["git", "fetch", "-q", remote, main, br], cwd=root, log=log)[0]: return True
    rc, base = run(["git", "merge-base", f"{remote}/{br}", f"{remote}/{main}"], cwd=root)
    if rc or not base.strip(): return True
    sides = []
    for ref in (br, main):
        rc, out = run(["git", "diff", "--name-only", "--no-renames", base.strip(), f"{remote}/{ref}"], cwd=root)
        if rc: return True
        sides.append({l.strip() for l in out.splitlines() if l.strip()})
    pr_files, main_files = sides
    game = BUILT[0].split("/")[0] + "/"
    return not pr_files or any(f.startswith(game) for f in pr_files) or bool(pr_files & main_files)

def early_update(R, pr, br, log=None, **kw):
    """#5547: the sync BEFORE the review and before the merge card (R = the runner module): every push is a whole CI run and cancels the running one, so it is
    skipped when main changed no file of the PR. The sync right before the merge (R.mech_update) always runs, so CI sees the current main before anything lands.
    -> like mech_update; (0, "", "") = nothing pushed."""
    root, _err = R.mech_root()
    if root and not _main_touches_pr(R.run, root, R.REMOTE, R.BRANCH, br, log):
        R.log_to(log, f"[runner] #5547 #{pr}: main changed no file of the PR: no early sync (it is synced before the merge)")
        return 0, "", ""
    return R.mech_update(pr, br, log, **kw)      # #6427: kw = urgent_kw(task)

def only_main_moved(git, old_head, new_head, main_ref):
    """#4324: THE "only main moved" test: the PR's files are untouched since `old_head` (pr_files_unchanged) or its own diff against its main base is the same
    (pr_diff_unchanged). review_cut and loop_gate call this one, never a copy."""
    return bool(pr_files_unchanged(git, old_head, new_head, main_ref) or pr_diff_unchanged(git, old_head, new_head, main_ref))
