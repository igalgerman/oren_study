"""#2052: cut conflict-resolve churn. (1) A daily line with the top causes of conflict-resolve runs (overlapping open PRs,
shared built files, stale base). (2) At intake an open issue that names the same files is named in a note (#5268: no `Blocked by` line).
Pure functions plus a tiny event log (.runs/churn.jsonl); no model tokens."""
import json, os, re, sys, time
from collections import Counter
from pathlib import Path

BUILT = ("oren2/index.html", "oren2/cf/public/index.html")      # game-tree-ok: names of paths in PR file lists, never read from disk (#503)
PATH = re.compile(r"\b((?:oren2|tools|docs|\.github|\.claude)/[\w./-]*\w)")
BLOCKED = re.compile(r"Blocked by:?\s*([#\d,\s and]+)", re.I)
CAUSES = ("overlapping issues", "same files", "stale base")

def cause_of(pr, others):
    """Why does this PR conflict? overlapping = another open PR changes one of its (non-built) files; same files = only the
    built outputs are shared; else the base is just stale."""
    mine = {f for f in pr.get("files", [])}
    for o in others:
        if o is not pr and (mine & set(o.get("files", []))) - set(BUILT): return "overlapping issues"
    if mine & set(BUILT): return "same files"
    return "stale base"

def shared_files(pr, others):
    """#3496: the (non-built) files this PR shares with another open PR: the places the conflicts come from."""
    mine = set(pr.get("files", [])) - set(BUILT)
    return sorted({f for o in others if o is not pr for f in mine & set(o.get("files", []))})

def log_path():
    R = sys.modules.get("runner")      # #5283, #5068 (g4): file.py and the pure readers below must not load the runner just to find the run folder
    return (R.RUNS if R else Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")) / "churn.jsonl"

def record(pr_number, cause, now=None, path=None, files=None):
    p = Path(path or log_path())
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"t": time.time() if now is None else now, "pr": pr_number, "cause": cause, **({"files": files} if files else {})}) + "\n")
    except OSError: pass

def read(path=None, since=0):
    try: lines = Path(path or log_path()).read_text(encoding="utf-8").splitlines()
    except OSError: return []
    out = []
    for l in lines:
        try: e = json.loads(l)
        except ValueError: continue
        if e.get("t", 0) >= since: out.append(e)
    return out

def summary_line(events, target=10):
    """CONFLICTS: N resolve runs in 24 h (target < 10): top causes ..."""
    c = Counter(e.get("cause", "stale base") for e in events)
    top = ", ".join(f"{k} {v}" for k, v in c.most_common(3)) or "none"
    f = Counter(x for e in events for x in e.get("files") or [])
    top_files = f" | top files: {', '.join(f'{k} {v}' for k, v in f.most_common(3))}" if f else ""   # #3496
    return f"CONFLICTS: {len(events)} resolve runs in 24 h (target under {target}): {top}{top_files} (#2052{', #3496' if f else ''})"

def line_now(now=None, path=None):
    now = time.time() if now is None else now
    try: return summary_line(read(path, now - 86400))
    except Exception as e: return f"CONFLICTS: unavailable ({e!r})"

def paths_in(text): return {m.rstrip(".") for m in PATH.findall(text or "")}

# #5068 (g4): the groomer's file guess for a task that names none is ONE line in its body; paths_in reads it like a normal Files line (the split and the tree check use it), but a guess never makes a task wait: intake, in-progress overlap
GUESS = re.compile(r"(?im)^[ \t>*-]*files[ \t]*\(groomer-guessed\)[ \t]*:.*$")
FILES_ANY = re.compile(r"(?i)^\W*files?\s*(?:\(groomer-guessed\)\s*)?:")      # a Files line, written by a person or guessed
def strip_guess(text): return GUESS.sub("", text or "")
def plain_paths(text): return paths_in(strip_guess(text))

def already_blocked(body):
    return {int(n) for m in BLOCKED.findall(body or "") for n in re.findall(r"\d+", m)}

STOP = {"owner", "task", "batch", "that", "this", "with", "from", "into", "the", "and", "for", "please", "make", "add", "fix"}
def title_words(title): return {w for w in re.findall(r"[a-z\u0590-\u05ff]{4,}", (title or "").lower())} - STOP

def title_overlap(title, open_issues):
    """#2916: open issues whose title shares most significant words with `title` (at least 3 shared and 60 % of the shorter title)."""
    mine = title_words(title); out = []
    for i in open_issues:
        o = title_words(i.get("title", "")); k = len(mine & o)
        if mine and o and k >= 3 and k >= 0.6 * min(len(mine), len(o)): out.append(i["number"])
    return sorted(out)

def overlaps(title, body, open_issues):
    """#5268: the open issues (dicts number/title/body) that name a file this one names (built outputs ignored), or, when it names none, share its title words.
    Only for a note at filing: a shared file never writes a `Blocked by` line, the start-time rule (doublework.overlap_why) keeps the two apart."""
    mine = plain_paths(f"{title}\n{body}") - set(BUILT)      # #5068 (g4): a guessed file list is never read at filing
    if not mine: return title_overlap(title, open_issues)       # #2916: no file named -> compare title words
    return sorted(i["number"] for i in open_issues if mine & (plain_paths(f"{i.get('title','')}\n{i.get('body','')}") - set(BUILT)))
