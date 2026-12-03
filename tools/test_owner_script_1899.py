"""#1899: the owner script 1899_slack_dot_link.py writes dot_id (copied from roy_id), bot_id and dot_channel into the private slack folder.
--check changes nothing; backup first; bad ids / missing roy_id / dot_id equal to owner or bot -> nothing changed; a second run changes nothing.
Run: python3 tools/test_owner_script_1899.py"""
import importlib.util, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1899", HERE / "owner_scripts" / "1899_slack_dot_link.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def snap(d): return {p.name: p.read_text() for p in sorted(d.parent.rglob("*")) if p.is_file()} if d.parent.exists() else {}
def fresh(**files):
    root = Path(tempfile.mkdtemp(prefix="t1899-")); d = root / "slack"; d.mkdir()
    for k, v in files.items(): (d / k).write_text(v + "\n")
    return d
def asker(*vals):
    it = iter(vals); return lambda prompt: next(it)

d = fresh(roy_id="UROY1234", owner_id="UOWNER12")
before = snap(d)
assert S.main(check=True, d=d, ask=asker()) == 0 and snap(d) == before, "--check changes nothing"
assert S.main(d=d, ask=asker("UBOT12345", "CDOT12345")) == 0
assert (d / "dot_id").read_text().strip() == "UROY1234" and (d / "bot_id").read_text().strip() == "UBOT12345" and (d / "dot_channel").read_text().strip() == "CDOT12345"
assert list(d.parent.glob("slack.bak-*")), "backup made first"
after = snap(d)
assert S.main(d=d, ask=asker()) == 0 and snap(d) == after, "second run: already done, nothing changed"
# refusals change nothing
for files, vals, why in [({}, ("UBOT12345", "CDOT12345"), "no roy_id"),
                         ({"roy_id": "UROY1234"}, ("nope", "CDOT12345"), "bad bot id"),
                         ({"roy_id": "UROY1234"}, ("UBOT12345", "nope"), "bad channel id"),
                         ({"roy_id": "UROY1234"}, ("UROY1234", "CDOT12345"), "bot id equals the dot id"),
                         ({"roy_id": "UOWNER12", "owner_id": "UOWNER12"}, ("UBOT12345", "CDOT12345"), "dot id equals owner")]:
    d = fresh(**files); b = snap(d)
    assert S.main(d=d, ask=asker(*vals)) == 1 and snap(d) == b, why
    assert not list(d.parent.glob("slack.bak-*")), why + ": no backup on a refusal"
print("ok")
