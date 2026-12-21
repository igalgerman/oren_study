"""#2885: the owner script puts the wake rule into FLOW.md, ORCHESTRATOR.md and docs/roles/EXECUTOR.md: --check changes nothing, backup first, already done = untouched,
unexpected text = nothing changed; and it applies to the REAL files of the repo. Run: python3 tools/test_owner_script_2885.py"""
import importlib.util, os, shutil, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")        # before the script loads playlog.py (its HOME)
spec = importlib.util.spec_from_file_location("owner2885", HERE / "owner_scripts" / "2885_wake_rule_text.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
FILES = ("FLOW.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md")
def repo():
    r = Path(tempfile.mkdtemp(prefix="r2885-"))
    for n in FILES: (r / n).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / n, r / n)
    return r
r = repo(); before = {n: (r / n).read_bytes() for n in FILES}
rc = m.main(check=True, root=r)
assert rc == 0 and {n: (r / n).read_bytes() for n in FILES} == before, "--check changes no file"
assert not (Path(os.environ["OREN_HOME"]) / "backups").exists(), "--check makes no backup"
assert m.main(root=r) == 0, "the old wording is found exactly once in the real files"
f, o, e = (r / "FLOW.md").read_text(encoding="utf-8"), (r / "ORCHESTRATOR.md").read_text(encoding="utf-8"), (r / "docs/roles/EXECUTOR.md").read_text(encoding="utf-8")
assert "## When to wake an agent (#2885" in f and ("No `FYI:` lines" in f or m.FLOW_3357 in f) and "ROY REQUEST UNANSWERED, DOT NO ACK, refused" not in f and "3-hour digest (#2885)" in f
# #3343 already put the no-FYI rule into ORCHESTRATOR.md and EXECUTOR.md (link to FLOW.md 'Task and report rule'): both stay as they are
assert all((m.RULE_3343 in x or m.RULE_3357 in x) and "FYI to the orchestrator" not in x for x in (o, e)), "the #3343 wording counts as done"
assert {n: (r / n).read_bytes() for n in FILES[1:]} == {n: before[n] for n in FILES[1:]}, "ORCHESTRATOR.md and EXECUTOR.md untouched"
assert len(list((Path(os.environ["OREN_HOME"]) / "backups").glob("*.md.*"))) == 1, "the changed file (FLOW.md) backed up first"
# the old wording (before #3343) still gets the #2885 text
r3 = repo()
for n, old, new_, *_ in m.EDITS[4:]: (r3 / n).write_text(f"x {old} y\n", encoding="utf-8")
assert m.main(root=r3) == 0 and m.ORCH_NEW in (r3 / "ORCHESTRATOR.md").read_text(encoding="utf-8") and m.EXEC_NEW in (r3 / "docs/roles/EXECUTOR.md").read_text(encoding="utf-8")
snap = {n: (r / n).read_bytes() for n in FILES}
assert m.main(root=r) == 0 and {n: (r / n).read_bytes() for n in FILES} == snap, "already done: untouched"
r2 = repo(); (r2 / "ORCHESTRATOR.md").write_text("something else", encoding="utf-8"); b2 = (r2 / "FLOW.md").read_bytes()
assert m.main(root=r2) == 1 and (r2 / "FLOW.md").read_bytes() == b2, "unexpected text: nothing changed, not even FLOW.md"
print("ok #2885 owner script")
