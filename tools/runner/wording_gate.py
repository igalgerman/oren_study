"""#4112 wording gate: ONE narrow class, 'wording-only instruction edit'. Nothing else gets looser (script_gate.py's approver still denies a script that changes CLAUDE.md, #5726).
An owner script of this class prints its exact change as a unified diff with `--diff` (changes nothing). An agent may run it ONLY when:
  1. refusal(diff) is empty: only instruction files, few lines, no owner-only term, and the meaning words/numbers are unchanged (in doubt = refused);
  2. an independent tool-less Opus approver approved THAT diff (hash);
  3. (not while the owner's self-managed rules are on, #5487) the owner's recorded chat yes names THAT diff: a gate answer `yes <code>`, code = first 8 chars of the diff hash. A changed diff = a new code = both again.
Permissions, settings, keys/secrets, money/limits, privacy, deletes, force pushes, approvals and who may approve are owner-only: refused here.
  decide(diff, approver, owner_yes, home) -> {status: allowed|refused, diff, why}      (pure; tests inject approver and owner_yes)
  run(script, who, issue) -> runs `--diff`, decides with the real approver and the owner_q gate of the issue, then applies THAT diff itself with
  `git apply` (audit line). The script's real run never happens (#4120), so the effect cannot differ from the approved diff; no commit, push or PR here."""
import hashlib, json, os, re, subprocess, sys, time
import model_pins
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FILES = re.compile(r"^(CLAUDE\.md|FLOW\.md|ORCHESTRATOR\.md|HOWTO\.md|docs/roles/[\w.-]+\.md|docs/agents/[\w.-]+\.md)$")
MAX_LINES = 20
NW = 0x08000000 if os.name == "nt" else 0      # no console window (#284), same as runner.no_window()
OWNER_ONLY = re.compile(   # on every changed line, old and new text; a hit = owner-only (conservative: a false hit only means the owner runs it)
    r"permission|allow|deny|denied|settings|secret|token|\bkeys?\b|password|credential|login|money|paid|\bpay|limit|budget|cost|credit|spend|billing|"
    r"privacy|\bkid|play data|playlog|delet|remov|rmtree|unlink|irreversible|force|--hard|bypass|no-verify|"
    r"approv|\bokay?\b|merge ok|sign.?off|who may|owner-only|\bkeep\b|hard stop|gate|\.claude", re.I)
MEANING = re.compile(r"\b(not|never|no|none|nothing|only|always|any|all|every|must|may|can|cannot|at most|at least|except|unless|without|before|after|until|and|or|if|each|both|either)\b|\d+", re.I)

OTHER_BREAKS = re.compile("[\r\v\f\x1c-\x1e\x85\u2028\u2029]")   # str.splitlines() breaks on these, git does not (#5172)
HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
HEADER = re.compile(r"diff --git a/\S+ b/\S+|index [0-9a-f]+\.\.[0-9a-f]+(?: \d+)?|--- a/\S+|\+\+\+ b/\S+")
NO_EOL = "\\ No newline at end of file"

def dhash(diff): return hashlib.sha256((diff or "").encode("utf-8")).hexdigest()

def _changed(diff):
    """(old lines, new lines) of the hunks, split on newline only as git does; None when a line outside a hunk is not a header (#5172)."""
    old, new, minus, plus = [], [], 0, 0      # minus/plus: lines the open hunk still owes
    for l in diff.removesuffix("\n").split("\n"):
        if l == NO_EOL: continue
        if minus > 0 or plus > 0:
            k = l[:1] or " "
            if k not in "-+ ": return None
            if k != "+": minus -= 1
            if k != "-": plus -= 1
            if k == "-": old.append(l[1:])
            if k == "+": new.append(l[1:])
        elif m := HUNK.match(l): minus, plus = (int(x or 1) for x in m.groups())
        elif not HEADER.fullmatch(l): return None
    return old, new

def refusal(diff):
    """'' when the diff is a wording-only instruction edit, else the reason it is owner-only."""
    if not (diff or "").strip(): return "empty diff"
    if OTHER_BREAKS.search(diff): return "a line break other than newline (CR, form feed, U+2028...) in the diff"
    paths = re.findall(r"^\+\+\+ b/(\S+)", diff, re.M) + re.findall(r"^--- a/(\S+)", diff, re.M)
    if not paths: return "no file named in the diff"
    for p in paths:
        if not FILES.match(p): return f"not an instruction file: {p}"
    hunks = _changed(diff)
    if hunks is None: return "a line outside a hunk that is not a file header"
    old, new = hunks
    if not old and not new: return "no changed line"
    if len(old) + len(new) > MAX_LINES: return f"more than {MAX_LINES} changed lines (not a wording edit)"
    for l in old + new:
        m = OWNER_ONLY.search(l)
        if m: return f"owner-only term '{m[0].strip()}' on a changed line"
    c = lambda ls: sorted(x.lower() for l in ls for x in (m[0] for m in MEANING.finditer(l)))
    if c(old) != c(new): return "meaning words or numbers (never/not/only/all/may/3...) differ: not wording-only"
    return _not_as_read(diff, len(old), len(new))

def _git_apply(diff, *flags):
    """`git apply` of the diff text (bytes, so Windows adds no CR). Atomic: it applies everything or nothing."""
    return subprocess.run(["git", "apply", "--unidiff-zero", *flags], input=diff.encode("utf-8"), capture_output=True, cwd=str(ROOT), creationflags=NW)

def _not_as_read(diff, minus, plus):
    """'' when git would change exactly what the checks above read (the same files and line counts, no mode/rename/create/delete)."""
    p = _git_apply(diff, "--numstat", "--summary")
    if p.returncode != 0: return "git cannot read the diff"
    rows = [l.split("\t") for l in p.stdout.decode("utf-8", "replace").splitlines()]
    if any(len(r) != 3 or not FILES.match(r[2]) for r in rows): return "git would change more than the text of instruction files"
    if (sum(int(r[1]) for r in rows), sum(int(r[0]) for r in rows)) != (minus, plus): return "git would change other lines than the ones checked"
    return ""

PROMPT = """You are the independent REVIEWER of a proposed wording-only edit to instruction files (#4112). Read-only, no tools.
APPROVE only if the diff changes WORDING (clearer, shorter, typo, rephrase) and NOT the meaning: no rule added, removed, loosened or tightened; nothing about
permissions, settings, keys or secrets, money or limits, the kid's privacy, deletes, force pushes, approvals or who may approve. If unsure, DENY.
Reply with exactly one line: `VERDICT: APPROVE <short reason>` or `VERDICT: DENY <short reason>`.
----- diff (sha256 {head}) -----
{diff}
"""

def claude_approver(prompt):
    import shutil; import usage_entities as UE; UE.log_start("wording-gate-approver", "opus")
    p = subprocess.run(model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", "opus", "--effort", "medium", "--no-session-persistence", "--tools", ""]),
                       input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, cwd=str(ROOT), creationflags=NW)
    if p.returncode != 0: raise OSError("approver failed: " + (p.stderr or "")[:200])
    return p.stdout

def verdict_of(text):
    ms = re.findall(r"^\s*VERDICT:\s*(APPROVE|DENY)\b", text or "", re.M)
    return ms[0] if len(ms) == 1 else "DENY"

def bind_yes(dh, gate_out):
    """The owner_q gate output counts only as a real yes (no no) that carries this diff's code. -> bool."""
    out = gate_out or ""
    if dh[:8] not in out: return False
    sys.path.insert(0, str(HERE)); import owner_q
    return owner_q.yes_in(out)

def _audit(home, who, dh, verdict, note=""):
    h = Path(home or os.environ.get("RUNNER_RUNS") or ROOT / ".runs"); h.mkdir(parents=True, exist_ok=True)
    row = {"who": who, "diff": dh, "verdict": verdict, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "note": note[:200]}
    with open(h / "wording_gate.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")

def _managed():
    """#5487: the owner's self-managed rules (his script): a reviewed wording change needs no yes of his."""
    try: sys.path.insert(0, str(HERE)); import owner_auto; return owner_auto.self_managed()
    except Exception: return False

def decide(diff, approver=None, owner_yes=None, home=None, who="?", managed=None):
    dh = dhash(diff)
    def no(why): _audit(home, who, dh, "REFUSED", why); return {"status": "refused", "diff": dh, "why": why}
    why = refusal(diff)
    if why: return no("owner-only: " + why)
    try: v = verdict_of((approver or claude_approver)(PROMPT.format(head=dh, diff=diff)))
    except Exception as e: return no(f"no reviewer approval (approver failed: {type(e).__name__})")
    if v != "APPROVE": return no("no reviewer approval of this diff")
    managed = _managed() if managed is None else managed
    if not managed and not (owner_yes and owner_yes(dh)): return no(f"no owner yes for this diff (needs a chat yes with code {dh[:8]})")
    _audit(home, who, dh, "ALLOWED"); return {"status": "allowed", "diff": dh, "why": ""}

def script_diff(script, timeout=120):
    p = subprocess.run([sys.executable, str(script), "--diff"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, cwd=str(ROOT), stdin=subprocess.DEVNULL, creationflags=NW)
    return p.stdout if p.returncode == 0 else ""

def run(script, who, issue, approver=None, owner_yes=None, home=None):
    """Only the diff that was approved and yes'd is applied, by the gate itself; the script only ever runs with --diff."""
    d = script_diff(script); r = decide(d, approver=approver, owner_yes=owner_yes or (lambda dh: _gate_yes(dh, issue)), home=home, who=who)
    if r["status"] != "allowed": return r
    p = _git_apply(d)
    _audit(home, who, r["diff"], "RAN" if p.returncode == 0 else "FAILED", f"exit {p.returncode}")
    return dict(r, status="ran" if p.returncode == 0 else "failed", exit=p.returncode, output=p.stderr.decode("utf-8", "replace")[-2000:])

def _gate_yes(dh, issue):
    sys.path.insert(0, str(HERE)); import owner_q
    p = subprocess.run(owner_q.gate_child_cmd(issue), capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NW)
    return bind_yes(dh, p.stdout)

def main(a=None):
    a = sys.argv[1:] if a is None else a
    if len(a) != 4 or a[0] != "run": print("usage: wording_gate.py run <script> <who> <issue>"); return 2
    r = run(a[1], a[2], int(a[3])); print(json.dumps({k: r.get(k) for k in ("status", "why", "diff", "exit")})); return 0 if r["status"] == "ran" else 1

if __name__ == "__main__": sys.exit(main())
