"""#5755: Codex enabled but not set up on this machine = ONE alarm per episode; set up again clears it; disabled or on the PC = silent."""
import json, os, sys, tempfile, types
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import provider_run as PR

runs = tempfile.mkdtemp()
R = types.SimpleNamespace(RUNS=runs, CFG={"providers": {"codex": {"enabled": True}}}, log_line=print, now=lambda: "now")
sent, now = [], ["the Codex settings file is missing"]
for _ in range(3): PR.setup_watch(R, sent.append, lambda: now[0])
assert len(sent) == 1 and "not set up" in sent[0] and "codex-server-5755" in sent[0], sent
now[0] = ""; PR.setup_watch(R, sent.append, lambda: now[0]); assert len(sent) == 1
now[0] = "gone again"; PR.setup_watch(R, sent.append, lambda: now[0]); assert len(sent) == 2
R.CFG = {"providers": {"codex": {"enabled": False}}}; R.RUNS = tempfile.mkdtemp()
PR.setup_watch(R, sent.append, lambda: "missing"); assert len(sent) == 2

assert PR.not_set_up("nt") == ""
if os.name != "nt":
    f = Path(tempfile.mkdtemp()) / "codex.json"; os.environ["CODEX_SETTINGS"] = str(f)
    assert "missing" in PR.not_set_up()
    f.write_text(json.dumps({"user": "no_such_user_5755", "codex": "/x", "work": "/y", "deny": ["/root"]}))
    assert "does not exist" in PR.not_set_up()
print("OK")
