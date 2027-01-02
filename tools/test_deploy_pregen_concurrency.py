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
# #5350: pregen state saved right after the pregen step, and never over a state that was not restored
def steps_of(body):
    steps = re.findall(r"^      - (?:name: )?(.*?)\n((?:        .*\n|\s*#.*\n)*)", body, re.M)
    return [n for n, _ in steps], dict(steps)
def if_of(step):
    m = re.search(r"^        if: (.*)$", step, re.M)
    return m.group(1) if m else ""
names, by = steps_of(p)
i = names.index("Voice pregen")   # #5710: only the step that takes the kid's name out of the state stands between pregen and its save
assert names[i + 1].startswith("Take the kid's name out") and names[i + 2] == "Save pregen state", "the state is saved right after the pregen step: %s" % names
assert "steps.hide.outcome == 'success'" in if_of(by["Save pregen state"]) and "steps.pgstate.outcome == 'success'" in if_of(by[names[i + 1]])
# #5415: the voice check is its own job: a newer deploy cancels the pregen job, not the sweep
assert "voicecheck.js" not in p, "the voice check must not sit in the pregen job: a newer deploy cancels that job"
v = job("voicecheck")
assert re.search(r"^    needs: \[plan, deploy, pregen\]$", v, re.M), "the check runs after pregen"
assert re.search(r"^    if: .*always\(\) && needs\.deploy\.outputs\.deployed == 'true'", v, re.M), "it runs also when pregen was cancelled, only after a real deploy"
assert re.search(r"cancel-in-progress:\s*false", v), "a newer deploy must not cancel a running voice check"
assert re.search(r"group:\s*voicecheck-main\s*$", v, re.M), "its own queue, never the pregen or deploy one"
assert re.search(r"restore-keys:\s*pregen-state-\s*$", v, re.M), "the sentence list comes from the newest pregen state"
assert "cache/save" not in v.split("voicecheck-state-")[0], "this job never writes the pregen state"
names, by = steps_of(v)
rs = by["Restore voice check state (#405)"]
assert "id: vcstate" in rs and if_of(rs) == "always()", "the restore can never be skipped while the check runs: " + if_of(rs)
assert names.index("Restore voice check state (#405)") < names.index("Voice check (#405)") < names.index("Save voice check state")
for name in ("Voice check (#405)", "Save voice check state"):   # never an unrestored (empty) cache, never an empty state saved over a good one
    assert "steps.vcstate.outcome == 'success'" in if_of(by[name]), name
assert "!cancelled()" in if_of(by["Voice check (#405)"])
# #5761: the local check writes the same state, so it waits in the same queue, only from main, and never over a state that was not restored
w = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/voice-local.yml").read_text(encoding="utf-8")
assert "github.ref == 'refs/heads/main' && 'voicecheck-main'" in w and "cancel-in-progress: false" in w
assert "\n  push:" not in w and "pull_request" not in w, "only the daily run and a manual one"
assert not re.search(r"upload-artifact|oren-pregen-nikud", w), "the nikud pairs of the real build never leave the machine (#5760)"
names, by = steps_of(w)
save = if_of(by["Save voice check state"])
assert "steps.vcstate.outcome == 'success'" in save and "github.ref == 'refs/heads/main'" in save, save
m = "Measure against the parent's marks (reads the site only)"
assert "continue-on-error" not in w, "a checker that crashes must be a red run"
assert by[m].rstrip().endswith("--local --measure") and names.index("Restore voice check state (#405)") < names.index(m)
for name in ("Build", "Collect the sentences and their nikud", "Local pronunciation check"):   # only after a pass, only from main (a branch never writes to the site)
    assert names.index(m) < names.index(name) and if_of(by[name]) == "steps.measure.outputs.pass && github.ref == 'refs/heads/main'", name
print("ok")
