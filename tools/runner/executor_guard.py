#!/usr/bin/env python3
"""#1482 PreToolUse hook of the EXECUTOR session (matcher `Agent`): its sub-agents run on Sonnet unless the owner asked for Opus.
The rule of #1264 (docs/roles/EXECUTOR.md) was only written; this enforces it. The hook reads the tool call on stdin and DENIES an Agent call
whose model is Opus (any Opus id) unless the sub-agent prompt/description carries the marker `owner-opus` (the executor copies it from a task
the owner asked to run on Opus). No model given = the sub-agent inherits the executor (Sonnet) = allowed.
Fable (#1215, #3333, #4803: only the owner chooses Fable): denied unless the description carries `owner-fable #<issue>` AND that issue is the
owner's Fable order: an owner label (OWNER_LABELS) and its body or an owner/bot comment names Fable. The issue is read via gh (short file cache);
a gh error denies. `fable_reason` is the one check every control role's hook can call.
Wired by recover.control_argv (the executor's `--settings`); the orchestrator, inbox and inspector get it with `--fable-only` (#4841:
only the Fable check, not the executor's Opus rule). Never raises: an unreadable call is allowed (the role file still says Sonnet)."""
import json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "owner-opus"
FABLE_MARK = "owner-fable"  # #3333
FABLE_REF = re.compile(r"owner-fable\s*#(\d+)", re.I)   # #4803
FABLE_WORD = re.compile(r"\bfable\b", re.I)
OWNER_LABELS = {"owner-order", "owner-now", "creator:owner"}
CACHE = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs") / "fable_guard_cache.json"
CACHE_TTL = 600   # s: one gh read per issue per 10 min

def _repo():
    try:
        import localcfg; return str(localcfg.load(HERE).get("repo") or "")
    except Exception: return ""

def gh_issue(n, now=None, run=subprocess.run, cache=None):
    """Issue n as {labels, body, comments} (gh JSON), cached CACHE_TTL s in a small file. Raises RuntimeError on a gh error."""
    now = time.time() if now is None else now
    cache = CACHE if cache is None else Path(cache)
    try: data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError): data = {}
    hit = data.get(str(n)) if isinstance(data, dict) else None
    if isinstance(hit, dict) and now - float(hit.get("at") or 0) < CACHE_TTL: return hit.get("issue") or {}
    repo = _repo()
    if not repo: raise RuntimeError("no repo in the runner config")
    try: r = run(["gh", "issue", "view", str(n), "-R", repo, "--json", "labels,body,comments"], capture_output=True, text=True, encoding="utf-8", timeout=30)
    except Exception as e: raise RuntimeError(f"gh could not run: {e}")
    if r.returncode != 0: raise RuntimeError((r.stderr or r.stdout or f"gh exit {r.returncode}").strip()[:200])
    try: issue = json.loads(r.stdout or "{}")
    except ValueError: raise RuntimeError("gh gave no JSON")
    data = data if isinstance(data, dict) else {}
    data = {k: v for k, v in data.items() if isinstance(v, dict) and now - float(v.get("at") or 0) < CACHE_TTL}
    data[str(n)] = {"at": now, "issue": issue}
    try: cache.parent.mkdir(parents=True, exist_ok=True); cache.write_text(json.dumps(data), encoding="utf-8")
    except OSError: pass
    return issue

def owner_fable_order(issue):
    """Pure: '' when the issue is the owner's Fable order, else what is missing."""
    if not isinstance(issue, dict): return "it could not be read"
    labels = {str(l.get("name") if isinstance(l, dict) else l) for l in issue.get("labels") or []}
    if not labels & OWNER_LABELS: return "it has no owner label (" + ", ".join(sorted(OWNER_LABELS)) + ")"
    if FABLE_WORD.search(str(issue.get("body") or "")): return ""
    try:
        import trust; owner_ok = trust.ok
    except Exception: owner_ok = lambda c: False
    if any(owner_ok(c) and FABLE_WORD.search(str(c.get("body") or "")) for c in issue.get("comments") or [] if isinstance(c, dict)): return ""
    return "neither its body nor an owner comment names Fable"

def fable_reason(tool_input, fetch=None):
    """The Fable check for any control role: '' (allow) or the reason to deny. fetch(n) -> issue dict, raises on a gh error."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    if "fable" not in str(ti.get("model") or "").lower(): return ""
    text = str(ti.get("description") or "") + " " + str(ti.get("prompt") or "")
    m = FABLE_REF.search(text)
    how = f"Only the owner chooses Fable (#4803): use Sonnet or Opus. For the owner's Fable order put `{FABLE_MARK} #<issue>` in the description."
    if not m: return how
    n = int(m.group(1))
    try: issue = (fetch or gh_issue)(n)
    except Exception as e: return f"Fable refused: issue #{n} could not be read ({e}). " + how
    why = owner_fable_order(issue)
    return f"Fable refused: #{n} is not the owner's Fable order: {why}. " + how if why else ""

def decide(tool_input, fetch=None):
    """The Agent tool_input -> '' (allow) or the reason to deny. Pure when fetch is given."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    m = str(ti.get("model") or "").lower()
    if "fable" in m: return fable_reason(ti, fetch)
    text = (str(ti.get("prompt") or "") + " " + str(ti.get("description") or "")).lower()
    if "opus" in m and MARK not in text:
        return ("Executor helpers run on Sonnet (#1264, #1482). Opus only for a task where the owner asked for Opus: "
                f"then put `{MARK}` in the sub-agent's description. Otherwise pass model sonnet at the matching effort.")
    return ""

def main(stdin=None, fetch=None, fable_only=False):
    """fable_only (#4841, flag --fable-only): the hook of the orchestrator/inbox/inspector, only fable_reason."""
    try: call = json.loads((stdin or sys.stdin).read() or "{}")
    except ValueError: return 0
    if not isinstance(call, dict) or call.get("tool_name") not in ("Agent", "Task"): return 0
    try: why = (fable_reason if fable_only else decide)(call.get("tool_input"), fetch)
    except Exception: why = ""
    if why: print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}))
    return 0

if __name__ == "__main__": sys.exit(main(fable_only="--fable-only" in sys.argv[1:]))
