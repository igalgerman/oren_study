"""#5755: Codex enabled but not set up on this machine = ONE alarm per episode; set up again clears it; disabled or on the PC = silent."""
import json, os, sys, tempfile, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = tempfile.mkdtemp()
os.environ["CODEX_SETTINGS"] = str(Path(os.environ["OREN_HOME"]) / "codex.json")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import provider_run as PR
import providers as P

runs = tempfile.mkdtemp()
on = {"providers": {"codex": {"enabled": True}}}
R = types.SimpleNamespace(RUNS=runs, CFG=P.for_machine(on, "posix"), log_line=print, now=lambda: "now")
assert R.CFG["providers"]["codex"]["enabled"] is False      # as runner.py builds it on a server with no settings
sent, now = [], ["the Codex settings file is missing"]
for _ in range(3): PR.setup_watch(R, sent.append, lambda: now[0], on)
assert len(sent) == 1 and "not set up" in sent[0] and "codex-server-5755" in sent[0], sent
now[0] = ""; PR.setup_watch(R, sent.append, lambda: now[0], on); assert len(sent) == 1
now[0] = "gone again"; PR.setup_watch(R, sent.append, lambda: now[0], on); assert len(sent) == 2
R.RUNS = tempfile.mkdtemp()
PR.setup_watch(R, sent.append, lambda: "missing", {"providers": {"codex": {"enabled": False}}}); assert len(sent) == 2

assert PR.not_set_up("nt") == ""
if os.name != "nt":
    f = Path(os.environ["CODEX_SETTINGS"])
    assert "missing" in PR.not_set_up()
    f.write_text(json.dumps({"user": "no_such_user_5755", "codex": "/x", "work": "/y", "deny": ["/root"]}))
    assert "does not exist" in PR.not_set_up()
# #6174: the card of the browser closes only when the owner script proved it; the older card does not wait for it
if os.name != "nt":
    import owner_todo as OT
    real, said = Path.read_text, {}
    Path.read_text = lambda self, *a, **k: json.dumps(said) if str(self) == "/etc/factory-codex-setup.json" else real(self, *a, **k)
    try:
        for st, want in (({}, [False, False]), ({"done": True}, [True, False]), ({"done": True, "browser": True}, [True, True]), ({"browser": True}, [False, False])):
            said.clear(); said.update(st)
            assert [bool(OT.run_check(c, "o/r", None)) for c in ("codex-set-up", "codex-set-up:browser")] == want, st
    finally: Path.read_text = real
print("OK")
