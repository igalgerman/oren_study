#!/usr/bin/env python3
"""#1824 push guard: a lane branch must never carry the kid's real name in a commit (added line or message), even one a later
commit removes (PR 1805 had it in commits 1-3 of a public branch). Names come from the KID_NAME secret (JSON, env) or the
private names file (tools/runner/scrub.py: ~/.oren/private_names.txt), never from the repo.
#3710: a SEPARATE list of private project names (`private_projects.txt` in the same folder, env PRIVATE_PROJECT_NAMES) is refused the same way (case-insensitive, any text; counts only, never the name). Counting is the CI name check's
(its count_forms in the game's ci folder: nikud-blind, ALLOW list; no game tree = it cannot count: warns, exit 0). It prints only commit short ids, paths and counts, never a form.
--strict (CI): a KID_NAME that is not JSON, no name, or no game tree FAIL (exit 1) instead of warning.
Usage: python3 tools/name_guard.py [--check] [--hook] [--strict] [--target=BRANCH] [RANGE]    RANGE default origin/main..HEAD
       as pre-push hook (.githooks/pre-push, git config core.hooksPath .githooks): runs with --hook: reads the pushed refs from stdin.
No names known (no secret, no file) = it cannot check: ONE warning line, exit 0 (the CI kidname workflow still blocks the merge).
#5254: a kid's-name finding in a commit that origin's push target holds now (asked live) is printed but does not block (same
range as the pre-push hook). For a plain check, --target=BRANCH names the destination on origin; otherwise use the configured push target;
--strict blocks on the whole range. This command blocks on private project names in the whole range; the pre-push hook reads only the
commits not yet on the remote branch.
Exit 0 clean, 1 name found, 2 unknown flag."""
import json, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
ZERO = "0" * 40
COUNTER = ROOT / "oren2" / "ci" / "kidname_check.py"   # game-tree-ok: guarded, counter_available() checks it is there

def counter_available():
    return COUNTER.is_file()

def _uniq(hes):
    """Hebrew forms differing only in nikud count once (the counter ignores nikud)."""
    seen, out = set(), []
    for h in hes:
        k = re.sub("[\u0591-\u05C7]", "", h)
        if k not in seen: seen.add(k); out.append(h)
    return out

def known_forms(env=None, names=None, strict=False):
    """-> ([hebrew forms], [latin forms]) or None when no name is configured."""
    env = os.environ if env is None else env
    raw = (env.get("KID_NAME") or "").strip()
    if raw:
        try:
            d = json.loads(raw)
            return _uniq([d[k] for k in ("he", "he_nikud") if d.get(k)]), [d["en"]] if d.get("en") else []
        except (ValueError, TypeError, KeyError, AttributeError):
            if strict: raise ValueError("KID_NAME is not the JSON secret")
    if names is None:
        import scrub; names = scrub.names()
    he = [n for n in names if re.search(r"[א-ת]", n)]
    en = [n for n in names if not re.search(r"[א-ת]", n)]
    he = _uniq(he)
    return (he, en) if he or en else None

def scan_log(log, hes, ens, count=None):
    """git_log() text -> [(commit, path, n)]; path '<message>' for the message. #5260: the header and the end of a message carry a NUL, which a message cannot hold, so no line of a message is read as a header."""
    if count is None:
        sys.path.insert(0, str(ROOT / "oren2" / "ci")); sys.path.insert(0, str(ROOT / "oren2"))   # game-tree-ok: only when counter_available() (main checks)
        from kidname_check import count_forms as count
    out, commit, path, shown, buf, body = [], "", "<message>", "<message>", [], False
    def flush():
        n = count("\n".join(buf), hes, ens) if buf else 0
        if n: out.append((commit, shown, n))
        buf.clear()
    msg = False
    # Git diff records end at LF. A CR inside a record belongs to its content.
    for line in log.split("\n"):
        if line.startswith("\0COMMIT "): flush(); commit, path, shown, body, msg = line[8:].strip(), "<message>", "<message>", False, True
        elif msg: buf.append(line.rstrip("\0")); msg = not line.endswith("\0")
        elif line.startswith("diff --git "):
            flush(); path, body = line.split(" b/", 1)[-1], False
            shown = "<file name>" if count(path, hes, ens) else path      # #5926: a path that holds a name is never printed
        elif line.startswith("@@"): body = True
        elif not body and path != "<message>":                             # #5926: header lines; a file that appears here is named here
            if line.startswith(("new file mode", "rename to ", "copy to ")):
                n = count(path, hes, ens)
                if n: out.append((commit, "<file name>", n))
        elif line.startswith("+"): buf.append(line[1:])                    # #5926: also a line that itself starts with "++"
    flush()
    return out

def git_log(rng, cwd=ROOT):
    # #5926: remerge = what a merge commit adds by itself (a plain log -p shows no diff for a merge); quotepath off = a Hebrew path stays readable
    creationflags = 0x08000000 if os.name == "nt" else 0
    r = subprocess.run(["git", "-c", "core.quotepath=false", "log", "-p", "-U0", "--no-color", "--diff-merges=remerge", "--format=%x00COMMIT %h%n%B%x00", rng], cwd=cwd,
                       capture_output=True, creationflags=creationflags)
    if r.returncode:
        version = subprocess.run(["git", "--version"], cwd=cwd, capture_output=True, creationflags=creationflags)
        match = re.match(rb"git version (\d+)\.(\d+)", version.stdout)
        if version.returncode == 0 and match and tuple(map(int, match.groups())) < (2, 36):
            raise RuntimeError("checking merge commits requires Git 2.36 or newer")
        raise RuntimeError("git log failed for " + rng)
    return r.stdout.decode("utf-8", errors="replace")

def pushed_commits(rng, cwd=ROOT, target=None):
    """#5254: short ids in `a..HEAD` that the destination branch on origin holds NOW. Origin is asked live (ls-remote): the local
    origin/<branch> can be stale after the branch was deleted or rewritten on GitHub to take the name off. Anything unsure
    (no branch there, no answer, a commit we do not have, another kind of range): none, so the finding blocks."""
    def git(*a):
        try:
            r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                               env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, creationflags=(0x08000000 if os.name == "nt" else 0))
        except subprocess.TimeoutExpired: return None
        return r.stdout.split() if r.returncode == 0 else None
    if not rng.endswith("..HEAD"): return set()
    if target is None:
        push_ref = git("rev-parse", "--symbolic-full-name", "@{push}")
        prefix = "refs/remotes/origin/"
        if not push_ref or len(push_ref) != 1 or not push_ref[0].startswith(prefix):
            return set()
        target = push_ref[0][len(prefix):]
    ref = "refs/heads/" + target
    out = git("ls-remote", "origin", ref) or []                  # [sha, ref, sha, ref, ...]
    live = next((sha for sha, name in zip(out[::2], out[1::2]) if name == ref), None)
    if not live: return set()
    held, new = git("log", "--format=%h", rng), git("log", "--format=%h", rng, "--not", live)
    return set() if held is None or new is None else set(held) - set(new)

def ranges_from_hook(stdin, base="origin/main"):
    out = []
    for ln in stdin.read().splitlines():
        p = ln.split()
        if len(p) < 4 or p[1] == ZERO: continue          # a delete pushes nothing
        out.append(f"{base}..{p[1]}" if p[3] == ZERO else f"{p[3]}..{p[1]}")
    return out

def count_projects(text, names, _unused=None):
    """#3710: occurrences of any private project name (case-insensitive, anywhere in the text)."""
    low = text.lower()
    return sum(low.count(n.lower()) for n in names)

def main(argv=None, stdin=None, env=None, names=None, cwd=ROOT, count=None, project_names=None):
    args = list(sys.argv[1:] if argv is None else argv)
    targets = [a.partition("=")[2] for a in args if a.startswith("--target=")]
    if len(targets) > 1 or targets == [""]:
        print("name_guard: specify one branch with --target=BRANCH")
        return 2
    target = targets[0] if targets else None
    flags = [a for a in args if a.startswith("-") and not a.startswith("--target=")
             and a not in ("--check", "--hook", "--strict")]
    if flags: print("name_guard: unknown flag " + flags[0]); return 2
    pos = [a for a in args if not a.startswith("-")]
    strict = "--strict" in args
    try: f = known_forms(env, names, strict)
    except ValueError as e: print("name_guard: " + str(e)); return 1
    if project_names is None:
        import scrub; project_names = scrub.project_names()         # #3710: the private project names, a separate list from the kid's
    if f is None and not project_names:
        if strict: print("name_guard: no name configured: cannot check (strict)"); return 1
        print("name_guard: WARNING no name configured (KID_NAME or the private names file): cannot check; the CI kidname workflow will"); return 0
    if f is not None and count is None and not counter_available():
        if strict: print("name_guard: no game tree here: cannot count names (strict)"); return 1
        print("name_guard: WARNING no game tree here: cannot count names; the CI kidname workflow will")
        f = None
        if not project_names: return 0
    rngs = pos or (ranges_from_hook(stdin) if stdin is not None else ["origin/main..HEAD"])
    bad, pbad, done = [], [], set()
    try:
        for r in rngs:
            log = git_log(r, cwd)
            if not strict and stdin is None: done |= pushed_commits(r, cwd, target)     # CI (--strict) checks the whole range
            if f is not None: bad += scan_log(log, *f, count=count)
            if project_names: pbad += scan_log(log, project_names, [], count=count_projects)
    except RuntimeError as e: print("name_guard: " + str(e)); return 1
    old = [x for x in bad if x[0] in done]                      # only the kid's name: CI rechecks it; project names keep blocking
    bad = [x for x in bad if x[0] not in done]
    for c, p, n in old: print(f"{c} {p}: {n}")
    if old: print(f"name_guard: {len(old)} place(s) above are in commits already on GitHub: they do not block this push (CI checks the whole branch)")
    for c, p, n in bad: print(f"{c} {p}: {n}")
    for c, p, n in pbad: print(f"{c} {p}: {n} (private project name)")
    if pbad: print(f"name_guard: a private project name is in {len(pbad)} place(s) of the pushed commits: fix with a rewritten local commit BEFORE pushing")
    print(f"name_guard: the real name is in {len(bad)} place(s) of the pushed commits: fix with a rewritten local commit BEFORE pushing" if bad
          else "name_guard: ok, the commits to push hold no real name" if not pbad else "name_guard: no real name, but see the private project names above")
    return 1 if bad or pbad else 0

if __name__ == "__main__":
    sys.exit(main(stdin=sys.stdin if "--hook" in sys.argv[1:] else None))
