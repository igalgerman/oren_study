"""#5710 kidname_ci.py: mask / hide / show, and the workflows that get the secret use them."""
import contextlib, io, json, os, pathlib, re, sys, tempfile

D = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(D))
import kidname_ci as K
import deploy_ci

FIX = {"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}
ENV = {"KID_NAME": json.dumps(FIX, ensure_ascii=False)}

class Out:
    buffer = io.BytesIO()
    def write(self, s): self.buffer.write(s.encode("utf-8"))
    def flush(self): pass

with contextlib.redirect_stdout(Out()):
    assert K.main(["mask"], ENV) == 0
assert sorted(Out.buffer.getvalue().decode().splitlines()) == sorted("::add-mask::" + v for v in FIX.values())
with contextlib.redirect_stdout(io.StringIO()):
    assert K.main(["hide", "x"], {}) == 1 and K.main(["show", "x"], {"KID_NAME": "broken"}) == 1 and K.main(["hide"], ENV) == 2

with tempfile.TemporaryDirectory() as t:
    f = pathlib.Path(t, "sub", "said.json"); f.parent.mkdir()
    text = json.dumps(["לזיבו", "זִיבוֹ!", "Hi Zivo", "אחר"], ensure_ascii=False).encode("utf-8") + b"\x00\xff"
    f.write_bytes(text); os.utime(f, (1000, 1000))
    assert K.main(["hide", t], ENV) == 0
    hidden = f.read_bytes()
    assert not any(v.encode() in hidden for v in FIX.values()) and b"__KIDNAME_HE__" in hidden and f.stat().st_mtime == 1000
    assert K.main(["hide", t], ENV) == 0 and f.read_bytes() == hidden
    assert K.main(["show", t], ENV) == 0 and f.read_bytes() == text

os.environ.pop("PRIVATE_NAMES", None); os.environ["KID_NAME"] = ENV["KID_NAME"]
s = deploy_ci.scrub("screen: זִיבוֹ / זיבו / Zivo")
assert not any(v in s for v in FIX.values()), s

# every job that gets the secret masks it before any step that uses it
for wf in sorted((D.parents[1] / ".github" / "workflows").glob("*.yml")):
    for job in re.split(r"(?m)^(?=  [\w-]+:\n)", wf.read_text(encoding="utf-8").split("\njobs:\n", 1)[-1]):
        if "secrets.KID_NAME" not in job: continue
        mask = job.find("kidname_ci.py mask")
        assert 0 <= mask < job.find("secrets.KID_NAME", mask) and job.find("secrets.KID_NAME") > mask - 400, wf.name + ": no mask step first: " + job.split(":")[0].strip()

# a state cache with sentences is saved only after `hide` worked
for name in ("deploy.yml", "voice-local.yml"):
    steps = re.split(r"(?m)^(?=      - )", (D.parents[1] / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    for s in steps:
        if "actions/cache/save@" in s and re.search(r"path: ~/\.cache/\S*(pregen|voicecheck)", s):
            assert re.search(r"if: .*steps\.hide\w*\.outcome == 'success'", s), name + ": " + s
# the PR preview gets no secret and never runs the deploy script (#6163)
pv = (D.parents[1] / ".github" / "workflows" / "preview.yml").read_text(encoding="utf-8")
steps = "\n".join(l for l in pv.splitlines() if not l.lstrip().startswith("#"))
assert "secrets." not in steps and "deploy.sh" not in steps and "pull_request_target" not in steps
print("PASS")
