"""#2454: pre-push check of the conflict-resolve step. A merge of main into a lane branch must not lose parts of the game's tests/run.sh
(the FULL=1 playthrough line) or leave its tests/budget.txt naming a suite that run.sh does not have (budget.test.sh logic).
No game tree (the checkout has no run.sh or budget.txt): one note, exit 0.
Usage (repo root): python3 tools/runner/resolve_guard.py [--base origin/main] [--issue-file F] [--check]
Exit 1 and the missing names when the check fails; exit 0 otherwise. Changes nothing, never disables a test."""
import os, re, subprocess, sys

EXTRA = "oren2/tests/suites-extra.txt"   # game-tree-ok: optional file, read only when it exists
RUN_SH, BUDGET = "oren2/tests/run.sh", "oren2/tests/budget.txt"   # game-tree-ok: main() checks both files exist first (no game tree: note, exit 0)

def suite_names(run_sh, extra=""):
    """Suite names run.sh can run, as budget.txt writes them (spaces -> '-'): the SUITES=(...) list plus the FULL=1 additions."""
    names = []
    m = re.search(r"^SUITES=\((.*)\)\s*$", run_sh, re.M)
    if m: names += [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', m.group(1))]
    for m in re.finditer(r"^if \[ \"\$\{FULL:-\}\" = 1 \]; then SUITES\+=\((.*)\); fi", run_sh, re.M):
        names += [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', m.group(1))]
    names += [l.strip() for l in extra.splitlines() if l.strip() and not l.lstrip().startswith("#")]   # #2455
    return {n.replace(" ", "-") for n in names}

def budget_names(budget):
    out = []
    for line in budget.splitlines():
        w = line.split()
        if w and not w[0].startswith("#") and w[0] != "default": out.append(w[0])
    return out

def full_line(run_sh):
    m = re.search(r"^if \[ \"\$\{FULL:-\}\" = 1 \].*$", run_sh, re.M)
    return m.group(0) if m else None

def problems(run_sh, budget, main_run_sh=None, about_run_sh=False, extra=""):
    """-> list of one-line problems. about_run_sh: the issue is about run.sh, so its own change is kept (no main comparison)."""
    have = suite_names(run_sh, extra)
    out = [f"budget.txt names a suite run.sh does not have: {n}" for n in budget_names(budget) if n not in have]
    if main_run_sh is not None and not about_run_sh:
        fl = full_line(main_run_sh)
        if fl and fl not in run_sh: out.append(f"run.sh lost main's FULL=1 line: {fl}")
    return out

def about_run_sh(issue_text):
    return bool(re.search(r"run\.sh|budget\.txt", issue_text or ""))

def _git(*a):
    r = subprocess.run(["git", *a], capture_output=True, text=True, encoding="utf-8",
                       creationflags=0x08000000 if sys.platform == "win32" else 0)
    return r.stdout if r.returncode == 0 else None

def main(argv):
    base, issue, i = "origin/main", "", 0
    while i < len(argv):
        a = argv[i]
        if a == "--check": pass
        elif a in ("--base", "--issue-file") and i + 1 >= len(argv): print(f"{a} needs a value", file=sys.stderr); return 2
        elif a == "--base": base = argv[i + 1]; i += 1
        elif a == "--issue-file": issue = open(argv[i + 1], encoding="utf-8").read(); i += 1
        else: print(f"unknown flag {a}", file=sys.stderr); return 2
        i += 1
    if not (os.path.isfile(RUN_SH) and os.path.isfile(BUDGET)): print("resolve_guard: no game run.sh/budget.txt here, nothing to check"); return 0
    run_sh = open(RUN_SH, encoding="utf-8").read(); budget = open(BUDGET, encoding="utf-8").read()
    extra = open(EXTRA, encoding="utf-8").read() if os.path.isfile(EXTRA) else ""
    bad = problems(run_sh, budget, _git("show", f"{base}:{RUN_SH}"), about_run_sh(issue), extra)
    for p in bad: print("BLOCK:", p)
    return 1 if bad else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
