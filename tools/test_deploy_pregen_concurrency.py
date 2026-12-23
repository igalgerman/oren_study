"""#2430: pregen must never block a later deploy.
deploy.yml: the deploy job and the pregen job use different concurrency groups, and a newer
deploy cancels a running pregen (cancel-in-progress: true; pregen is resumable). The pregen
state is saved with `if: always()` (runs on cancel too) and restored with a restore-keys prefix,
so a cancelled run is continued by the next one."""
import re, pathlib

txt = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/deploy.yml").read_text(encoding="utf-8")

def job(name):
    m = re.search(r"^  %s:\n(.*?)(?=^  [a-z-]+:\n|\Z)" % name, txt, re.M | re.S)
    assert m, "no job " + name
    return m.group(1)

def conc(body, name):
    m = re.search(r"concurrency:\n\s+group:\s*(\S+)\n\s+cancel-in-progress:\s*(\S+)", body)
    assert m, name + " has no concurrency block"
    return m.group(1), m.group(2)

dg, dc = conc(job("deploy"), "deploy")
pg, pc = conc(job("pregen"), "pregen")
assert dg != pg, "deploy and pregen share the concurrency group %s: a deploy waits behind pregen (#2430)" % dg
assert dc == "false", "a running deploy must never be cancelled"
assert pc == "true", "a newer deploy must cancel a running pregen (resumable), got cancel-in-progress: " + pc

p = job("pregen")
assert re.search(r"Save pregen state\n\s+if: always\(\)", p), "pregen state must be saved even when the job is cancelled"
assert re.search(r"restore-keys:\s*pregen-state-\s*$", p, re.M), "pregen state must restore from the newest earlier run"
assert "needs: [plan, deploy]" in p and "deployed == 'true'" in p, "deploy order unchanged"
# #5350: pregen state saved right after the pregen step; the voice check never runs on a cancelled job or an unrestored state
steps = re.findall(r"^      - (?:name: )?(.*?)\n((?:        .*\n|\s*#.*\n)*)", p, re.M)
names = [n for n, _ in steps]
by = dict(steps)
assert names[names.index("Voice pregen") + 1] == "Save pregen state", "the state is saved right after the pregen step: %s" % names
assert "id: vcstate" in by["Restore voice check state (#405)"]
for name, need in (("Voice check (#405)", "!cancelled()"), ("Voice check (#405)", "steps.vcstate.outcome == 'success'"),
                   ("Save voice check state", "steps.vcstate.outcome == 'success'"), ("Save pregen state", "steps.pgstate.outcome == 'success'")):
    cond = re.search(r"^        if: (.*)$", by[name], re.M)
    assert cond and need in cond.group(1), "%s: its if: must hold %s" % (name, need)
print("ok")
