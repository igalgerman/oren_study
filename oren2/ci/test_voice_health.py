"""Offline regression for the count published by voicecheck and read by the daily report."""
import json
import os
import shutil
import sys
from pathlib import Path
import subprocess
import tempfile

TOOLS = Path(__file__).resolve().parents[1] / "cf" / "tools"

if not shutil.which("node"):
    sys.exit(0)

tmp = tempfile.mkdtemp(prefix="voice-health-")
home = Path(tmp)
pregen = home / ".cache/oren-pregen"
voice = home / ".cache/oren-voicecheck"
pregen.mkdir(parents=True)
voice.mkdir()
(pregen / "said.json").write_text(json.dumps(["Recorded", "Bad", "Missing"]))
(pregen / "said.kind").write_text("real")
(pregen / "state.json").write_text(json.dumps({"done": {"Recorded": 1, "Bad": 1}}))
(voice / "state.json").write_text(json.dumps({"items": {
    "he-IL-Chirp3-HD-Kore|0.90|Bad": {"t": "Bad", "v": "he-IL-Chirp3-HD-Kore", "r": 0.9, "st": "bad"},
}}))
snapshot = home / "health.json"
mock = home / "site.cjs"
mock.write_text("""
const fs = require('node:fs');
global.fetch = async (url, opts = {}) => {
  const route = new URL(url).pathname;
  if (route === '/api/tts/listen/q') {
    fs.writeFileSync(process.env.QUEUE, JSON.stringify(JSON.parse(opts.body).choose));
  }
  if (route === '/api/tts/review') {
    const [row] = JSON.parse(opts.body);
    if (row.voiceHealth) fs.writeFileSync(process.env.SNAPSHOT, JSON.stringify(row.voiceHealth));
  }
  if (route === '/api/tts/health') {
    return Response.json(JSON.parse(fs.readFileSync(process.env.SNAPSHOT)));
  }
  return Response.json({ ok: true });
};
""")
queue = home / "queue.json"
env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, HTTPS_PROXY="", SNAPSHOT=str(snapshot), QUEUE=str(queue))

def run(script, *args):
    return subprocess.check_output(
        ["node", "--require", str(mock), str(TOOLS / script), *args],
        env=env, text=True, timeout=10,
    )

run("voicecheck.js", "--pages")
# Simulate the independent pregen job, which has no checker cache.
pregen_home = home / "pregen-job"
pregen_home.mkdir()
separate_pregen = pregen_home / ".cache/oren-pregen"
separate_pregen.mkdir(parents=True)
for name in ("said.json", "state.json"):
    (separate_pregen / name).write_bytes((pregen / name).read_bytes())
env.update(HOME=str(pregen_home), USERPROFILE=str(pregen_home), PREGEN_DIR=str(separate_pregen))
assert "missing 1 · bad 1" in run("voicemissing.js")
health = json.loads(snapshot.read_text())
assert {k: health[k] for k in ("missing", "unchecked", "bad")} == {
    "missing": 1, "unchecked": 1, "bad": 1,
}, health
assert health["waiting"] == len(json.loads(queue.read_text())) > 0
assert health["waitingSince"] > 0 and health["uncheckedSince"] > 0

# Previously recorded ages survive another run, even when the queue is rebuilt.
state = voice / "state.json"
data = json.loads(state.read_text())
for ages in data["healthSince"].values():
    for key in ages:
        ages[key] -= 86400
state.write_text(json.dumps(data))
env.update(HOME=tmp, USERPROFILE=tmp)
run("voicecheck.js", "--pages")
again = json.loads(snapshot.read_text())
assert again["uncheckedSince"] == health["uncheckedSince"] - 86400
assert again["waitingSince"] == health["waitingSince"] - 86400

# A run without pregen state (voice-local) keeps the missing count and the ages.
(pregen / "state.json").unlink()
run("voicecheck.js", "--pages")
local = json.loads(snapshot.read_text())
for key in ("missing", "unchecked", "uncheckedSince"):
    assert local[key] == again[key], (key, local, again)
