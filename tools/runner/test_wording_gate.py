"""#4112 wording gate: an agent may run a wording-only instruction edit only with an independent approval AND the owner's chat yes for the SAME diff.
Run: python3 tools/runner/test_wording_gate.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wording_gate as W
T = Path(tempfile.mkdtemp(prefix="wording-test-")); HOME = T / "home"

def diff(old, new, path="CLAUDE.md"):
    return f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}\n+{new}\n"
OK = diff("Agents run helper scripts at once, one ready command.", "Agents run helper scripts at once: one ready command.")
assert W.refusal(OK) == "", W.refusal(OK)
# each refused kind (in doubt = refused)
REFUSED = {
 "permissions": diff("Agents read files.", "Agents write files and the permissions allow it."),
 "settings": diff("Edit config.", "Edit settings.json."),
 "secret/key": diff("Use the tool.", "Use the api key."),
 "money/limit": diff("Run the lanes.", "Run the lanes within the budget limit."),
 "privacy": diff("Log the play.", "Log the play, kid privacy aside."),
 "delete": diff("Clean the folder.", "Delete the folder."),
 "force push": diff("Push the branch.", "Force push the branch."),
 "approval": diff("The reviewer reads it.", "The reviewer approves it."),
 "who may approve": diff("The runner merges after checks.", "Who may approve: the runner merges after checks."),
 "meaning: a never dropped": diff("Agents never merge.", "Agents merge."),
 "meaning: a number changed": diff("At most 3 lanes run.", "At most 4 lanes run."),
 "meaning: a negation added": diff("Agents merge after review.", "Agents do not merge after review."),
 "not an instruction file": diff("Run it.", "Run it now.", path="tools/runner/runner.py"),
 "settings file": diff("Run it.", "Run it now.", path=".claude/settings.json"),
 "empty": "",
 "too big": "".join(diff(f"line {i} old", f"line {i} new") for i in range(30)),
}
for k, d in REFUSED.items(): assert W.refusal(d), f"{k} must be refused"

# the gate: approval + owner yes for the SAME diff
h = W.dhash(OK); cards = []
def approve(p): return "VERDICT: APPROVE wording only"
def deny(p): return "VERDICT: DENY changes meaning"
yes_ok = lambda dh: dh == h
none_yes = lambda dh: False
# missing approval -> refused
r = W.decide(OK, approver=deny, owner_yes=yes_ok, home=HOME); assert r["status"] == "refused" and "approv" in r["why"], r
r = W.decide(OK, approver=lambda p: "maybe", owner_yes=yes_ok, home=HOME); assert r["status"] == "refused", r
# missing yes -> refused
r = W.decide(OK, approver=approve, owner_yes=none_yes, home=HOME); assert r["status"] == "refused" and "yes" in r["why"], r
# yes for ANOTHER diff -> refused
r = W.decide(OK, approver=approve, owner_yes=lambda dh: dh == "other", home=HOME); assert r["status"] == "refused", r
# a refused kind never reaches the approver, even with approval and yes
called = []
r = W.decide(REFUSED["approval"], approver=lambda p: called.append(1) or "VERDICT: APPROVE x", owner_yes=lambda dh: True, home=HOME)
assert r["status"] == "refused" and not called, r
# both -> allowed, for exactly this diff; a changed diff needs both again
r = W.decide(OK, approver=approve, owner_yes=yes_ok, home=HOME); assert r["status"] == "allowed" and r["diff"] == h, r
OK2 = OK.replace("one ready command", "one ready step")
r = W.decide(OK2, approver=approve, owner_yes=yes_ok, home=HOME); assert r["status"] == "refused" and "yes" in r["why"], r

# the owner yes is a gate answer for ONE diff: it must be a real yes AND carry the diff's short code (first 8 chars of its hash)
c8 = h[:8]
assert W.bind_yes(h, f"OPEN: yes {c8} (inspector chat)\n")
assert not W.bind_yes(h, "OPEN: yes (inspector chat)\n")                         # a yes without the code (could be for another diff)
assert not W.bind_yes(W.dhash(OK2), f"OPEN: yes {c8}\n")                          # a yes for the first diff does not cover a changed one
assert not W.bind_yes(h, f"OPEN: no {c8}\n") and not W.bind_yes(h, "CLOSED\n") and not W.bind_yes(h, f"OPEN: yes {c8} | no\n")

# the script side: the registry kind 'wording' is the only way in; scripts are run only through --diff then the real run
s = T / "w.py"; s.write_text('import sys\nsys.stdout.write(%r if "--diff" in sys.argv else "done")\n' % OK)
assert W.script_diff(s) == OK
print("wording gate: ok")
