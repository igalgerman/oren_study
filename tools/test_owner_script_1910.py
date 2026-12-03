"""#1910: the owner script puts the new merge wording into CLAUDE.md and FLOW.md: --check changes nothing, backup first, already done = untouched,
unexpected text = nothing changed. Run: python3 tools/test_owner_script_1910.py"""
import importlib.util, os, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1910", HERE / "owner_scripts" / "1910_merge_rule_wording.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")
def repo(claude=m.CLAUDE_OLD, flow=m.FLOW_OLD):
    r = Path(tempfile.mkdtemp(prefix="r1910-")); (r / "CLAUDE.md").write_text("a " + claude + " b\n", encoding="utf-8"); (r / "FLOW.md").write_text("x " + flow + " y\n", encoding="utf-8"); return r
r = repo(); before = [(r / n).read_bytes() for n in ("CLAUDE.md", "FLOW.md")]
assert m.main(check=True, root=r) == 0 and [(r / n).read_bytes() for n in ("CLAUDE.md", "FLOW.md")] == before and not list(Path(os.environ["OREN_HOME"]).rglob("*.md.*")), "--check changes nothing"
assert m.main(root=r) == 0
c, f = (r / "CLAUDE.md").read_text(encoding="utf-8"), (r / "FLOW.md").read_text(encoding="utf-8")
assert m.CLAUDE_NEW in c and m.CLAUDE_OLD not in c and m.FLOW_NEW in f and "no owner card (#1910)" in f
assert len(list((Path(os.environ["OREN_HOME"]) / "backups").glob("*.md.*"))) == 2, "both files backed up first"
assert m.main(root=r) == 0 and (r / "CLAUDE.md").read_text(encoding="utf-8") == c, "already done: untouched"
r2 = repo(claude="something else"); b2 = (r2 / "FLOW.md").read_bytes()
assert m.main(root=r2) == 1 and (r2 / "FLOW.md").read_bytes() == b2, "unexpected text: nothing changed, not even FLOW.md"
print("ok #1910 owner script")
