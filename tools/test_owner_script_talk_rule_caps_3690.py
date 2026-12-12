"""#3690: owner script talk_rule.py never pushes CLAUDE.md, EXECUTOR.md or the inspector template over their caps (tools/runner/startup.py), alone and
together with 3290 and 3295 (either order); the rule line keeps every clause (who decides, what reaches the owner); --check changes nothing; only examples,
issue numbers and parentheticals are cut. Works on temp copies of the real files. Run: python3 tools/test_owner_script_talk_rule_caps_3690.py"""
import importlib.util, os, shutil, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")
sys.path.insert(0, str(HERE / "runner"))
import startup
def load(f):
    sp = importlib.util.spec_from_file_location("o" + f[:4], HERE / "owner_scripts" / f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
TR, S3295, S3290 = load("talk_rule.py"), load("3295_owner_load.py"), load("3290_claude_privacy_not_merge_reason.py")
FILES = ("CLAUDE.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md")
CAP = {f: c for _, rows in startup.CAPS.items() for f, c in rows}
def fresh():
    r = Path(tempfile.mkdtemp(prefix="r3690-"))
    for f in FILES + ("ORCHESTRATOR.md",): (r / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / f, r / f)
    return r
def targets(r):   # the repo targets of the script, on the temp copy
    return [(r / t[0].relative_to(TR.ROOT), t[1], t[2]) for t in TR.TARGETS if TR.ROOT in t[0].parents]
def talk(r, check=False): return TR.main(check=check, targets=targets(r), backup_dir=r / "bak")
def run3295(r):
    p = r / "CLAUDE.md"; t = p.read_text(encoding="utf-8")
    if S3295.OLD in t: p.write_text(t.replace(S3295.OLD, S3295.NEW), encoding="utf-8", newline="\n")
def size(r, f): return len((r / f).read_text(encoding="utf-8"))
def within(r, tag):
    for f in FILES + ("ORCHESTRATOR.md",):
        c = CAP.get(f, 8400 if f == "ORCHESTRATOR.md" else None)
        assert size(r, f) <= c, f"{tag}: {f} is {size(r, f)} chars, cap {c}"
# alone, and with 3290 and 3295 in any order: every file within its cap
for order in (("talk",), ("3295", "3290", "talk"), ("talk", "3290", "3295"), ("3290", "talk", "3295")):
    r = fresh()
    for n in order:
        if n == "talk": assert talk(r) == 0
        elif n == "3295": run3295(r)
        else: assert S3290.main(root=r) == 0
    within(r, "+".join(order))
# every who-decides / what-reaches-the-owner clause of the rule is there, in each file
r = fresh(); assert talk(r) == 0
for f in FILES + ("ORCHESTRATOR.md",):
    t = (r / f).read_text(encoding="utf-8")
    assert t.count(TR.LINE) == 1, f
    for w in ("every role (orchestrator, executor, governor, inspector) stays free to talk", "all work runs in background sub-agents", "reply to any message within 2 minutes"): assert w in t, (f, w)
c = (r / "CLAUDE.md").read_text(encoding="utf-8")
for w in ("Only these reach the owner (KEEP)", "the orchestrator decides inside the bounds", "Never `TZ=Asia/Jerusalem date`", "Never guess a time", "Never wait idle",
          "Play data never goes to GitHub", "This is the agents' decision, not his approval; it never covers a KEEP item", "Ask the owner only what only he can decide",
          "Tests of the question channel never ask the real owner", "Original characters and art only", "Simplicity first"): assert w in c, w
e = (r / "docs/roles/EXECUTOR.md").read_text(encoding="utf-8")
for w in ("You never talk to the owner directly unless a task says so", "Never merge, never force push, never skip checks", "Opus rule (owner 29 Nov, #1264)", "Never Fable", "owner priority"): assert w in e, w
assert "owner priority" in (r / "docs/roles/INSPECTOR_HANDOFF.template.md").read_text(encoding="utf-8"), "inspector: owner priority"
# the trims cut only parentheticals / issue numbers: the old text minus the new text has no rule words left over
for f in FILES:
    old, new = (REPO / f).read_text(encoding="utf-8"), (r / f).read_text(encoding="utf-8")
    assert TR.trim(old, Path(f).name) == new.replace("\n" + TR.LINE, "", 1), f
# --check changes nothing (no file, no backup)
r = fresh(); before = {f: (r / f).read_bytes() for f in FILES}
import contextlib, io
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = talk(r, check=True)
assert "cut examples" in buf.getvalue() and "EXECUTOR.md" in buf.getvalue(), "--check names the cuts"
assert rc == 0 and all((r / f).read_bytes() == before[f] for f in FILES) and not (r / "bak").exists()
# run twice: the second run changes nothing more
r = fresh(); assert talk(r) == 0; once = {f: (r / f).read_bytes() for f in FILES}
assert talk(r) == 0 and all((r / f).read_bytes() == once[f] for f in FILES)
print("ok #3690 owner script talk_rule keeps CLAUDE.md, EXECUTOR.md and the inspector template within their caps")
