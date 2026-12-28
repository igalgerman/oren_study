"""#3537/#3689: owner script 3290 never pushes CLAUDE.md over its cap (tools/runner/startup.py), alone and together with 3295; the privacy-merge
rule keeps its key clauses; --check changes nothing; the trims cut only examples, paths and parentheticals (every rule clause stays).
Works on a temp copy of the real CLAUDE.md. Run: python3 tools/test_owner_scripts_caps_3537.py"""
import importlib.util, os, shutil, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")
sys.path.insert(0, str(HERE / "runner"))
import startup
def load(f):
    sp = importlib.util.spec_from_file_location("o" + f[:4], HERE / "owner_scripts" / f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
S3295, S3290 = load("3295_owner_load.py"), load("3290_claude_privacy_not_merge_reason.py")
CAP = dict(startup.SHARED)["CLAUDE.md"]
def fresh():
    r = Path(tempfile.mkdtemp(prefix="r3689-")); shutil.copy2(REPO / "CLAUDE.md", r / "CLAUDE.md"); return r
def run3295(r):
    p = r / "CLAUDE.md"; t = p.read_text(encoding="utf-8")
    if S3295.OLD in t: p.write_text(t.replace(S3295.OLD, S3295.NEW), encoding="utf-8", newline="\n")
def size(r): return len((r / "CLAUDE.md").read_text(encoding="utf-8"))
# alone, and with 3295 in either order: within the cap
for order in (("3290",), ("3295", "3290"), ("3290", "3295")):
    r = fresh()
    for n in order: run3295(r) if n == "3295" else S3290.main(root=r)
    assert size(r) <= CAP, f"{'+'.join(order)}: CLAUDE.md is {size(r)} chars, cap {CAP}"
# the privacy-merge rule keeps its meaning: who decides, what is touched, what stays unchanged
r = fresh(); assert S3290.main(root=r) == 0
t = (r / "CLAUDE.md").read_text(encoding="utf-8")
for w in ("Kid privacy is no reason for the owner's merge OK (#3290, owner 10 Dec 2026)", "a PR touching only play-log events, the play-data guard or the privacy scrub",
          "goes to the Opus approver like other Tier R PRs", "The rules that play data and the kid's name never go to GitHub, and their CI checks, are unchanged"): assert w in t, w
# no other rule clause is dropped: who decides, what reaches the owner
for w in ("the orchestrator decides inside the bounds", "Never `TZ=Asia/Jerusalem date`", "Never guess a time", "Never wait idle", "Play data never goes to GitHub", "(KEEP)"): assert w in t, w
# --check changes nothing
r = fresh(); before = (r / "CLAUDE.md").read_bytes()
assert S3290.main(check=True, root=r) == 0 and (r / "CLAUDE.md").read_bytes() == before
# #3691: script 2885 never pushes FLOW.md over its cap, alone and with the other rule-text scripts (3295, 3290)
S2885, FCAP = load("2885_wake_rule_text.py"), dict(startup.SHARED)["FLOW.md"]
for order in (("2885",), ("3295", "3290", "2885"), ("2885", "3290", "3295")):
    r = fresh()
    for n in ("FLOW.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md"): (r / n).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / n, r / n)
    for n in order:
        if n == "3295": run3295(r)
        elif n == "3290": S3290.main(root=r)
        else: assert S2885.main(root=r) == 0
    got = len((r / "FLOW.md").read_text(encoding="utf-8"))
    assert got <= FCAP, f"{'+'.join(order)}: FLOW.md is {got} chars, cap {FCAP}"
    assert size(r) <= CAP, f"{'+'.join(order)}: CLAUDE.md is {size(r)} chars, cap {CAP}"
print("ok #3691 owner script 2885 keeps FLOW.md within its cap")
print("ok #3689 owner script 3290 keeps CLAUDE.md within its cap")
