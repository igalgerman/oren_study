"""#4834 (part of #4788, inbox cut): the mechanical part of triage, by code. The inbox only decides the judgment cases.
decide(paths, labels) picks model:/effort: for the rows of docs/agents/models.md that the named files decide:
  - a lock, merge, governor or lane file (merge*.py, governor.py, ...) -> opus medium
  - docs / tests only, or small tooling (<= 3 files, not the game) -> sonnet medium
  - game files, runner/watchdog/recover/handoff.py, root rule files, no files, 4+ files -> left to the inbox (the safety-net default stays)
A model:/effort: the filer gave is kept; model:fable is never set (owner only).
tools/file.py issue calls labels_for() before filing (one log line each, .runs/triage_auto.log).
Usage: python tools/runner/triage_auto.py <n>... [--dry-run]       (duplicate check, area/sub tag, model/effort on existing issues)
       python tools/runner/triage_auto.py --last 50 --dry-run      (compare with the labels the issues carry now; changes nothing)"""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs") / "triage_auto.log"
def _game_paths():
    """The game tree prefixes from projects.toml (the registry names them, not this file)."""
    try:
        sys.path.insert(0, str(HERE.parent)); import projects as P
        return tuple(p for n, x in P.load().get("project", {}).items() if x.get("kind") == "game" for p in x.get("paths", []))
    except Exception: return ()
GAME = _game_paths()
TOOLING = ("tools/", "docs/", ".github/", ".claude/")
LOCKS = re.compile(r"^(governor|core_limit|fixlock|lanes|auto_lanes|merge\w*|automerge\w*|mergegap)\.py$")   # the file IS the lock/merge/governor logic
BIG = {"runner.py", "watchdog.py", "recover.py", "handoff.py"}   # many kinds of change live here: lock logic or not is a judgment
RULES = {"FLOW.md", "ORCHESTRATOR.md", "CLAUDE.md", "MANAGER.md"}              # a rule change, not a plain doc
PATH_RE = re.compile(r"(?<![\w/.-])((?:oren2?|tools|docs|\.github|\.claude)/[\w./-]*\w\.\w+|(?:ORCHESTRATOR|MANAGER|FLOW|HOWTO|GLOSSARY)\.md)")

SAFETY = ["effort:medium", "model:sonnet"]   # what file.py adds when nobody picked (sorted)

def _norm(p):
    p = str(p).strip().replace("\\", "/")
    return p[2:] if p.startswith("./") else p

def doc_or_test(p):
    n = Path(p).name
    return p.endswith(".md") or n.startswith("test_") or "/tests/" in p

def decide(paths, labels=()):
    """Pure -> {"model", "effort", "why"}; model None = left to the inbox (nothing changes)."""
    labels = list(labels)
    if any(l.startswith(("model:", "effort:")) for l in labels): return {"model": None, "effort": None, "why": "filer gave model/effort"}
    ps = list(dict.fromkeys(_norm(p) for p in paths if str(p).strip()))
    if not ps: return {"model": None, "effort": None, "why": "no files named"}
    if any(p.startswith(GAME) or not (p.startswith(TOOLING) or "/" not in p) for p in ps): return {"model": None, "effort": None, "why": "game files (or outside the tooling tree): a judgment row"}
    code = [p for p in ps if not doc_or_test(p)]
    if {Path(p).name for p in code} & BIG: return {"model": None, "effort": None, "why": "runner/watchdog: lock logic or not is a judgment row"}
    if set(ps) & RULES: return {"model": None, "effort": None, "why": "a rule file: a rule change is a judgment row"}
    if any(LOCKS.match(Path(p).name) for p in code): return {"model": "opus", "effort": "medium", "why": "lock, merge, lane or governor file"}
    if not code: return {"model": "sonnet", "effort": "medium", "why": "docs/tests only"}
    if len(ps) <= 3: return {"model": "sonnet", "effort": "medium", "why": f"small tooling ({len(ps)} files)"}
    return {"model": None, "effort": None, "why": f"{len(ps)} files: size or spread is a judgment row"}

def apply(labels, d):
    """Pure: labels with the decision in (any other model:/effort: swapped out). No decision = unchanged."""
    if not d["model"]: return list(labels)
    keep = [l for l in labels if not l.startswith(("model:", "effort:"))]
    return [*keep, "model:" + d["model"], "effort:" + d["effort"]]

def log(line):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError: pass

def labels_for(paths, labels, title="", write=True):
    """file.py's hook: labels with the mechanical model/effort; logs one line. Never raises (any failure = labels unchanged)."""
    try:
        d = decide(paths, labels)
        if write: log(f"new issue '{str(title)[:60]}': " + (f"model:{d['model']} effort:{d['effort']}" if d["model"] else "left for the inbox") + f" ({d['why']})")
        return apply(labels, d)
    except Exception: return list(labels)

def paths_in(body):
    """Pure: the repo paths an issue body names (the issue form of file.py --path)."""
    return list(dict.fromkeys(m.group(1).rstrip(".") for m in PATH_RE.finditer(body or "")))

def compare(issue):
    """Pure: one issue dict (number, title, body, labels as names) -> (same, line). Only issues the code decides are compared."""
    have = [l for l in issue["labels"] if l.startswith(("model:", "effort:"))]
    d = decide(paths_in(issue.get("body")), [])
    if not d["model"]: return None, f"#{issue['number']}: left for the inbox ({d['why']}); now {' '.join(sorted(have)) or 'none'}"
    want = sorted(["model:" + d["model"], "effort:" + d["effort"]])
    same = sorted(have) == want
    return same, f"#{issue['number']}: {'same' if same else 'DIFFERENT'}: code {' '.join(want)} vs now {' '.join(sorted(have)) or 'none'} ({d['why']})"

def _gh(args):
    sys.path.insert(0, str(HERE.parent))
    import file as F
    r = F.gh(args, capture_output=True, text=True)
    return json.loads(r.stdout) if not r.returncode and r.stdout else None

def _issue(repo, n):
    i = _gh(["api", f"repos/{repo}/issues/{n}"])
    return {"number": i["number"], "title": i["title"], "body": i.get("body") or "", "labels": [l["name"] for l in i.get("labels", [])]} if i else None

def run_one(repo, i, dry):
    """Duplicate check, area/sub tag and model/effort for one existing issue. -> the line it decided."""
    sys.path.insert(0, str(HERE.parent))
    import file as F, mission
    try: dups = [d["number"] for d in F.duplicates(repo, i["title"]) if d["number"] != i["number"]]
    except F.DuplicateCheckError: dups = []
    paths = paths_in(i["body"])
    add = mission.missing_tags(i["labels"], i["title"], paths, F.resolve(None, paths)[0])
    have = sorted(l for l in i["labels"] if l.startswith(("model:", "effort:")))
    d = decide(paths, [] if have in ([], SAFETY) else have)   # someone's own pick (opus, high, fable) is kept; only the safety net is replaced
    new = apply([*i["labels"], *add], d)
    plus, minus = [l for l in new if l not in i["labels"]], [l for l in i["labels"] if l not in new]
    line = f"#{i['number']}: +{','.join(plus) or '-'} -{','.join(minus) or '-'} ({d['why']})" + (f"; same title as #{', #'.join(map(str, dups))}: the inbox decides" if dups else "")
    if not dry:
        if plus: F.gh(F.label_args(repo, i["number"], plus), capture_output=True, text=True)
        for l in minus: F.gh(["api", "-X", "DELETE", f"repos/{repo}/issues/{i['number']}/labels/{l}"], capture_output=True, text=True)
        log(line)
    return line

def main(argv=None):
    import argparse
    a = argparse.ArgumentParser(prog="triage_auto.py")
    a.add_argument("numbers", nargs="*", type=int); a.add_argument("--last", type=int, default=0); a.add_argument("--dry-run", action="store_true")
    o = a.parse_args(argv)
    sys.path.insert(0, str(HERE.parent))
    import projects as P
    repo = P.get(P.load()["default"])["repo"]
    if o.last:
        if not o.dry_run: print("--last only with --dry-run", file=sys.stderr); return 2
        got = [*(_gh(["api", f"repos/{repo}/issues?state=all&per_page=100&page=1"]) or []), *(_gh(["api", f"repos/{repo}/issues?state=all&per_page=100&page=2"]) or [])]
        items = [{"number": i["number"], "title": i["title"], "body": i.get("body") or "", "labels": [l["name"] for l in i["labels"]]} for i in got if "pull_request" not in i][:o.last]
        res = [compare(i) for i in items]
        for _, line in res: print(line)
        same, diff, left = sum(s is True for s, _ in res), sum(s is False for s, _ in res), sum(s is None for s, _ in res)
        print(f"TRIAGE_AUTO dry-run over {len(items)}: {same} same, {diff} different, {left} left for the inbox")
        return 0
    for n in o.numbers:
        i = _issue(repo, n)
        print(run_one(repo, i, o.dry_run) if i else f"#{n}: unreadable")
    return 0

if __name__ == "__main__": sys.exit(main())
