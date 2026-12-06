#!/usr/bin/env python3
"""#2473: run a named skill against a small set of past cases, before and after a change, and print pass rate and tokens side by side.

Usage: python3 tools/skill_eval.py <skill> [--before FILE] [--after FILE] [--cases FILE] [--runner CMD] [--check]
  before = the skill as committed (git show HEAD:.claude/skills/<skill>/SKILL.md) unless --before; after = the working copy unless --after.
  The runner is a command (env SKILL_EVAL_RUNNER or --runner) run as: CMD <skill-file> <task-text>; it is the dedicated build session (#2456)
  and prints one JSON line {"outcome": "<text>", "tokens": N}. A case passes when its outcome contains the case's `expected` phrase.
Exit 0: both columns printed, no case differs. Exit 1: lists the cases whose result differs. Exit 2: bad usage (unknown flag, no runner).
--check: dry run, validates the case file and the skill paths, runs nothing.
Read-only: the skill files are only read (copied to a temp dir for the run); a live skill is never changed, a skill change still goes through the normal review."""
import argparse, json, os, shlex, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import utf8run

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).resolve().parent / "skill_eval" / "cases.json"


def load_cases(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    cs = d["cases"]
    for c in cs:
        for k in ("id", "issue", "task", "expected"):
            if not isinstance(c.get(k), str) or not c[k]: raise ValueError(f"case {c.get('id')}: missing {k}")
    if not 5 <= len(cs) <= 10: raise ValueError("the set has 5-10 cases")
    return cs


def run_case(runner, skill_file, case):
    p = utf8run.run(shlex.split(runner) + [str(skill_file), case["task"]], capture_output=True, stdin=subprocess.DEVNULL)
    try:
        d = json.loads(p.stdout.strip().splitlines()[-1])
        out, tok = str(d.get("outcome", "")), int(d.get("tokens", 0))
    except (ValueError, IndexError, TypeError):
        out, tok = "", 0
        print(f"runner gave no usable answer for {case['id']} (exit {p.returncode}): {(p.stderr or '').strip()[:200]}", file=sys.stderr)
    return {"pass": case["expected"].lower() in out.lower(), "tokens": tok, "error": not out}


def evaluate(runner, skill_file, cases):
    return {c["id"]: run_case(runner, skill_file, c) for c in cases}


def report(cases, before, after):
    """pure: (table text, ids whose result differs)."""
    rows = [f"{'case':<6}{'issue':<8}{'before':<8}{'after':<8}"]
    diff = []
    for c in cases:
        b, a = before[c["id"]], after[c["id"]]
        rows.append(f"{c['id']:<6}{c['issue']:<8}{'pass' if b['pass'] else 'FAIL':<8}{'pass' if a['pass'] else 'FAIL':<8}")
        if b["pass"] != a["pass"]: diff.append(c["id"])
    n = len(cases)
    def col(r): return sum(1 for x in r.values() if x["pass"]), sum(x["tokens"] for x in r.values())
    (bp, bt), (ap, at) = col(before), col(after)
    rows.append(f"pass rate  before {bp}/{n}   after {ap}/{n}")
    rows.append(f"tokens     before {bt}   after {at}")
    return "\n".join(rows), diff


def main(argv):
    ap = argparse.ArgumentParser(prog="skill_eval.py", description=__doc__.splitlines()[0])
    ap.add_argument("skill"); ap.add_argument("--before"); ap.add_argument("--after"); ap.add_argument("--cases", default=str(CASES))
    ap.add_argument("--runner"); ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)   # an unknown flag exits 2
    live = ROOT / ".claude" / "skills" / a.skill / "SKILL.md"
    after = Path(a.after) if a.after else live
    try:
        cases = load_cases(a.cases)
    except (OSError, ValueError, KeyError) as e:
        print(f"bad case file: {e}", file=sys.stderr); return 2
    if not after.is_file(): print(f"no skill file: {after}", file=sys.stderr); return 2
    with tempfile.TemporaryDirectory() as td:
        if a.before: before = Path(a.before)
        else:
            g = utf8run.run(["git", "-C", str(ROOT), "show", f"HEAD:.claude/skills/{a.skill}/SKILL.md"], capture_output=True)
            if g.returncode: print(f"skill {a.skill} not committed at HEAD", file=sys.stderr); return 2
            before = Path(td) / "before.md"; before.write_text(g.stdout, encoding="utf-8")
        if not before.is_file(): print(f"no skill file: {before}", file=sys.stderr); return 2
        if a.check:
            print(f"check ok: {len(cases)} cases, before={before.name}, after={after}; nothing run"); return 0
        runner = a.runner or os.environ.get("SKILL_EVAL_RUNNER")
        if not runner: print("no runner: set SKILL_EVAL_RUNNER or --runner (the build session, #2456)", file=sys.stderr); return 2
        # run on copies so the live skill is never touched
        ca = Path(td) / "after.md"; ca.write_text(after.read_text(encoding="utf-8"), encoding="utf-8")
        cb = Path(td) / "before_copy.md"; cb.write_text(before.read_text(encoding="utf-8"), encoding="utf-8")
        before_r, after_r = evaluate(runner, cb, cases), evaluate(runner, ca, cases)
        text, diff = report(cases, before_r, after_r)
    print(text)
    errs = [r for r in (before_r, after_r) for x in r.values() if x["error"]]
    if errs: print(f"RUNNER ERRORS: {len(errs)} case runs gave no answer"); return 1
    if diff: print("DIFFERS: " + ", ".join(diff)); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
