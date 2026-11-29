# #791 the voice tools never upload a dummy-name build: pregen.js with no KID_NAME secret (an empty env) refuses with one
# line before any network call; voicecheck.js refuses a voice list collected from a dummy build (or one with no kind).
# Needs node (GitHub's ubuntu image has it); skipped without. Run: python3 oren2/ci/test_voice_refuse.py
import json, os, pathlib, shutil, subprocess, sys, tempfile
G = pathlib.Path(__file__).resolve().parents[1]
if not shutil.which("node"):
    print("skip: no node"); sys.exit(0)
tmp = pathlib.Path(tempfile.mkdtemp(prefix="voice-refuse-"))
try:
    base = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp), "USERPROFILE": str(tmp), "SITE": "http://127.0.0.1:9"}   # a dead site: any call fails
    def node(tool, *a, **env):
        r = subprocess.run(["node", str(G / "cf" / "tools" / tool), *a], env={**base, **env}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return r.returncode, (r.stdout + r.stderr).strip()
    for args in ((), ("--upload",)):
        rc, out = node("pregen.js", *args)
        assert rc == 1 and out.startswith("pregen refused (#791)") and len(out.splitlines()) == 1, (args, rc, out)
    rc, out = node("pregen.js", "--upload", KID_NAME=json.dumps({"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}, ensure_ascii=False))
    assert rc == 1 and "refused" in out, out        # the secret alone is not enough: the built page must be a real build too
    pre = tmp / ".cache" / "oren-pregen"; pre.mkdir(parents=True, exist_ok=True)   # pregen made it
    (pre / "said.json").write_text(json.dumps(["שלום נועם"], ensure_ascii=False), encoding="utf-8")
    rc, out = node("voicecheck.js"); assert rc == 1 and "voicecheck refused (#791)" in out, out          # an old list, no kind
    (pre / "said.kind").write_text("dummy")
    rc, out = node("voicecheck.js"); assert rc == 1 and "voicecheck refused (#791)" in out, out
    rc, out = node("voicecheck.js", "--report"); assert "refused" not in out, out                         # local report only
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ok: pregen and voicecheck refuse a dummy-name build")
