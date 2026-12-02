"""#1322 compact start-up: one place for the size caps of every file a control role reads at start, a check, the live-state
script (no model call) and the automatic archive of notes whose issue closed.
  python tools/runner/startup.py check     -> exit 1 + the list when a start-up file is over its cap
  python tools/runner/startup.py report    -> start-up size per role (characters)
  python tools/runner/startup.py state     -> live state in a few lines (open PRs, freeze, governor, issue counts); never written into notes
  python tools/runner/startup.py archive   -> move closed-issue entries of every role state file to <role>-archive.md (no role reads that at start)
Notes entry = a line starting with '- ' that names its issue as #n. An entry whose issues are all closed is archived; entries without an issue stay."""
import json, os, re, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

# THE one place of the caps (characters). role -> [(file relative to the repo, cap)]. A role's start-up = the sum of its files.
# Detail that a role needs only for one job lives in docs/agents/* and is read when needed (a pointer stays in the short file).
SHARED = [("CLAUDE.md", 10500), ("FLOW.md", 26000)]
CAPS = {
    "orchestrator": SHARED + [("ORCHESTRATOR.md", 8000)],
    "inbox":        SHARED,
    "inspector":    [("docs/roles/INSPECTOR_HANDOFF.template.md", 5000)],
    "executor":     [("docs/roles/EXECUTOR.md", 6000)],
}
STATE_CAP = 4000          # the rolling handoff (.runs/roles/<role>-state.md) of every control role
ROLES = tuple(CAPS)

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def state_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-state.md"
def archive_path(role, runs=None): return Path(runs or _runs()) / "roles" / f"{role}-archive.md"

def _size(p):
    try: return len(Path(p).read_text(encoding="utf-8"))
    except OSError: return None

def measure(root=None, runs=None):
    """-> {role: [(name, size or None, cap)]}; the live state file is part of every role's start-up."""
    root = Path(root or ROOT); out = {}
    for role, files in CAPS.items():
        out[role] = [(f, _size(root / f), cap) for f, cap in files] + [(f"{role}-state.md", _size(state_path(role, runs)), STATE_CAP)]
    return out

def over(root=None, runs=None):
    """-> list of 'role: file is N chars, cap M' for every start-up file over its cap (a missing file is not over)."""
    return [f"{r}: {n} is {s} chars, cap {c}" for r, rows in measure(root, runs).items() for n, s, c in rows if s is not None and s > c]

def report(root=None, runs=None):
    lines = []
    for r, rows in measure(root, runs).items():
        tot = sum(s or 0 for _, s, _ in rows)
        lines.append(f"{r}: {tot} chars (~{tot // 4} tokens) = " + ", ".join(f"{n} {s if s is not None else '-'}/{c}" for n, s, c in rows))
    return "\n".join(lines)

# ---------- 3: an entry moves to the archive when its issue closes (no model) ----------
ISSUE = re.compile(r"#(\d+)")

def split_entries(text):
    """-> list of entries; an entry is a '- ' line plus its indented continuation lines; anything else is one-line entries of its own kind."""
    out = []
    for l in text.splitlines():
        if out and out[-1][0].startswith("- ") and l[:1] in (" ", "\t") and l.strip(): out[-1].append(l)
        else: out.append([l])
    return out

def archive_text(text, is_closed):
    """Pure: -> (kept_text, archived_lines). An entry is archived when it names issues and every one is closed."""
    kept, gone = [], []
    for e in split_entries(text):
        nums = [int(n) for n in ISSUE.findall(e[0])] if e[0].startswith("- ") else []
        (gone if nums and all(is_closed(n) for n in nums) else kept).extend(e)
    return "\n".join(kept) + ("\n" if text.endswith("\n") else ""), gone

def archive_role(role, is_closed, runs=None):
    """Archive the closed entries of one role's state file. -> number of lines moved. A file that cannot be read or written stays as it is."""
    p = state_path(role, runs)
    try: text = p.read_text(encoding="utf-8")
    except OSError: return 0
    kept, gone = archive_text(text, is_closed)
    if not gone: return 0
    try:
        with open(archive_path(role, runs), "a", encoding="utf-8", newline="\n") as f: f.write("\n".join(gone) + "\n")
        p.write_text(kept, encoding="utf-8", newline="\n")
    except OSError: return 0
    return len(gone)

# ---------- 1: live state by script ----------
def _gh(*a):
    try: r = subprocess.run(["gh", *a], capture_output=True, text=True, timeout=60); return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError): return 1, ""

def _repo():
    try:
        import tomllib; return tomllib.loads((ROOT / "projects.toml").read_text(encoding="utf-8")).get("infra_repo") or "igalgerman/oren_study"
    except Exception: return "igalgerman/oren_study"

def live_state(gh=_gh, runs=None, repo=None):
    """-> a few plain lines: freeze, governor, open PRs, open issues by label. No model, nothing written. A source that fails says 'unknown'."""
    runs = Path(runs or _runs()); repo = repo or _repo(); L = []
    L.append("freeze: " + ("FROZEN" if (runs / "frozen").exists() else "off"))
    try:
        g = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
        L.append("governor: lanes=%s stop=%s pct=%s" % (g.get("lanes"), g.get("stop"), g.get("pct")))
    except Exception: L.append("governor: unknown")
    rc, out = gh("api", f"repos/{repo}/pulls?state=open&per_page=100")
    try: prs = json.loads(out) if rc == 0 else None
    except ValueError: prs = None
    if prs is None: L.append("open PRs: unknown")
    else:
        L.append(f"open PRs: {len(prs)}" + "".join(f"\n  #{p['number']} {'draft ' if p.get('draft') else ''}{p['title'][:70]}" for p in prs[:15]))
    rc, out = gh("api", f"repos/{repo}/issues?state=open&per_page=100")
    try: iss = [i for i in json.loads(out) if "pull_request" not in i] if rc == 0 else None
    except ValueError: iss = None
    if iss is None: L.append("open issues: unknown")
    else:
        by = {}
        for i in iss:
            for lb in i.get("labels", []) or [{"name": "(none)"}]: by[lb["name"]] = by.get(lb["name"], 0) + 1
        L.append(f"open issues: {len(iss)} (" + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])[:8]) + ")")
    return "\n".join(L)

def closed_checker(gh=_gh, repo=None):
    repo = repo or _repo(); cache = {}
    def is_closed(n):
        if n not in cache:
            rc, out = gh("api", f"repos/{repo}/issues/{n}")
            try: cache[n] = rc == 0 and json.loads(out).get("state") == "closed"
            except ValueError: cache[n] = False
        return cache[n]
    return is_closed

def tick(alarm, log=print, is_closed=None, root=None, runs=None):
    """Watchdog (every 30 min): alarm for each start-up file over its cap, and archive closed-issue notes. Never raises. -> (over list, lines archived)."""
    try:
        o = over(root, runs)
        for line in o: alarm("startup-over-cap", line.split(" is ")[0], "START-UP FILE OVER ITS CAP (#1322): " + line + ". Move detail to docs/agents/ and leave a pointer.")
        n = sum(archive_role(r, is_closed or closed_checker(), runs) for r in ROLES)
        if n: log(f"startup: archived {n} note lines of closed issues")
        return o, n
    except Exception as e:
        log(f"startup tick failed: {e}"); return [], 0

def main(argv):
    cmd = argv[0] if argv else "report"
    if cmd == "check":
        o = over(); print("\n".join(o) if o else "start-up files within caps"); return 1 if o else 0
    if cmd == "report": print(report()); return 0
    if cmd == "state": print(live_state()); return 0
    if cmd == "archive":
        c = closed_checker(); print("archived lines:", {r: archive_role(r, c) for r in ROLES}); return 0
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
