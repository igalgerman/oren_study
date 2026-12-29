"""#2885: the owner script puts the wake rule into FLOW.md, ORCHESTRATOR.md and docs/roles/EXECUTOR.md: --check changes nothing, backup first, already done = untouched,
unexpected text = nothing changed. The files are made here from the script's own old wording: the repo's files already hold the new one. Run: python3 tools/test_owner_script_2885.py"""
import importlib.util, os, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")        # before the script loads playlog.py (its HOME)
spec = importlib.util.spec_from_file_location("owner2885", HERE / "owner_scripts" / "2885_wake_rule_text.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
FILES = ("FLOW.md", "ORCHESTRATOR.md", "docs/roles/EXECUTOR.md")
def repo():
    r = Path(tempfile.mkdtemp(prefix="r2885-"))
    flow = f"{m.FLOW_OLD1}\n- Never filtered: {m.FLOW_OLD2} {m.FLOW_OLD3}\n{m.FLOW_ANCHOR}"
    for n, text in zip(FILES, (flow, m.RULE_3343, m.RULE_3343)):
        (r / n).parent.mkdir(parents=True, exist_ok=True); (r / n).write_text(text + "\n", encoding="utf-8", newline="\n")
    return r
r = repo(); before = {n: (r / n).read_bytes() for n in FILES}
rc = m.main(check=True, root=r)
assert rc == 0 and {n: (r / n).read_bytes() for n in FILES} == before, "--check changes no file"
assert not (Path(os.environ["OREN_HOME"]) / "backups").exists(), "--check makes no backup"
assert m.main(root=r) == 0, "the old wording is found exactly once"
f, o, e = (r / "FLOW.md").read_text(encoding="utf-8"), (r / "ORCHESTRATOR.md").read_text(encoding="utf-8"), (r / "docs/roles/EXECUTOR.md").read_text(encoding="utf-8")
assert "## When to wake an agent (#2885" in f and ("No `FYI:` lines" in f or m.FLOW_3357 in f) and "ROY REQUEST UNANSWERED, DOT NO ACK, refused" not in f and "3-hour digest (#2885)" in f
# #3343 already put the no-FYI rule into ORCHESTRATOR.md and EXECUTOR.md (link to FLOW.md 'Task and report rule'): both stay as they are
assert all((m.RULE_3343 in x or m.RULE_3357 in x) and "FYI to the orchestrator" not in x for x in (o, e)), "the #3343 wording counts as done"
assert {n: (r / n).read_bytes() for n in FILES[1:]} == {n: before[n] for n in FILES[1:]}, "ORCHESTRATOR.md and EXECUTOR.md untouched"
assert len(list((Path(os.environ["OREN_HOME"]) / "backups").glob("*.md.*"))) == 1, "the changed file (FLOW.md) backed up first"
# #3691: the wake rule keeps its meaning in the text the script really writes
w = f.split("## When to wake an agent (#2885")[1].split("\n## ")[0]
for clause in ("Wake an agent only if it must act or answer now", "| Restart notes | no wake; a failed refresh wakes |", "The orchestrator never re-sends Dot text the bridge already delivered",
               "`NEEDS OWNER:` / `NEEDS YOU:`", "always sent as a question, even if worded as news", "wake the one who asked", "wake the receiver", "one owner per alarm",
               "| News and progress | no wake", "3-hour digest", "Dot requests stay pushed", "first usage alarm of the day stays", "`hc run --no-notify`"):
    assert clause in w, clause
# the old wording (before #3343) still gets the #2885 text
r3 = repo()
for n, old, new_, *_ in m.EDITS[4:]: (r3 / n).write_text(f"x {old} y\n", encoding="utf-8")
assert m.main(root=r3) == 0 and m.ORCH_NEW in (r3 / "ORCHESTRATOR.md").read_text(encoding="utf-8") and m.EXEC_NEW in (r3 / "docs/roles/EXECUTOR.md").read_text(encoding="utf-8")
# #3357 reworded the first FLOW.md line: that wording counts as done, the line stays
r4 = repo(); p4 = r4 / "FLOW.md"; p4.write_text(p4.read_text(encoding="utf-8").replace(m.FLOW_OLD1, m.FLOW_3357), encoding="utf-8")
assert m.main(root=r4) == 0 and m.FLOW_3357 in p4.read_text(encoding="utf-8") and m.FLOW_NEW1 not in p4.read_text(encoding="utf-8")
snap = {n: (r / n).read_bytes() for n in FILES}
assert m.main(root=r) == 0 and {n: (r / n).read_bytes() for n in FILES} == snap, "already done: untouched"
r2 = repo(); (r2 / "ORCHESTRATOR.md").write_text("something else", encoding="utf-8"); b2 = (r2 / "FLOW.md").read_bytes()
assert m.main(root=r2) == 1 and (r2 / "FLOW.md").read_bytes() == b2, "unexpected text: nothing changed, not even FLOW.md"
# #3691: one to-do card says it is ready, with a done check
import json
cards = [c for c in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")) if "--only 2885" in " ".join(c["steps_he"])]
assert len(cards) == 1 and cards[0]["check"] == "script-done:2885_wake_rule_text.py" and len(cards[0]["steps_he"]) <= 3, "one owner to-do item with a done check"
print("ok #2885 owner script")
