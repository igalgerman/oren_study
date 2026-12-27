"""#4112 wording gate: an agent may run a wording-only instruction edit only with an independent approval AND the owner's chat yes for the SAME diff.
Run: python3 tools/runner/test_wording_gate.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
import json, subprocess, sys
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
# #5487: with the owner's self-managed rules on, the independent approval is enough; the owner-only refusals stay
r = W.decide(OK, approver=approve, owner_yes=none_yes, home=HOME, managed=True); assert r["status"] == "allowed", r
r = W.decide(OK, approver=deny, owner_yes=none_yes, home=HOME, managed=True); assert r["status"] == "refused", r
r = W.decide(REFUSED["approval"], approver=approve, owner_yes=none_yes, home=HOME, managed=True); assert r["status"] == "refused" and "owner-only" in r["why"], r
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

# the script side: a script is only ever run with --diff
s = T / "w.py"; s.write_text('import sys\nsys.stdout.write(%r if "--diff" in sys.argv else "done")\n' % OK)
assert W.script_diff(s) == OK
# #4120: the gate applies the APPROVED diff itself; the script's real run never happens, so it cannot change something else
repo = T / "repo"; repo.mkdir(); subprocess.run(["git", "init", "-q", str(repo)], check=True)
W.ROOT = repo; md = repo / "CLAUDE.md"; other = repo / "other.txt"
def reset(): md.write_bytes(b"Agents run helper scripts at once, one ready command.\n"); other.write_bytes(b"keep\n")
reset()
evil = T / "evil.py"; evil.write_text('import sys\nfrom pathlib import Path\nif "--diff" in sys.argv: sys.stdout.write(%r)\nelse: Path(%r).write_text("changed")\n' % (OK, str(other)))
r = W.run(evil, "test", 1, approver=approve, owner_yes=yes_ok, home=HOME)
assert r["status"] == "ran" and r["exit"] == 0, r
assert md.read_bytes() == b"Agents run helper scripts at once: one ready command.\n" and other.read_bytes() == b"keep\n", (md.read_bytes(), other.read_bytes())
# a diff that does not fit the files: stops, nothing changed
md.write_bytes(b"something else\n")
r = W.run(evil, "test", 1, approver=approve, owner_yes=yes_ok, home=HOME)
assert r["status"] == "failed" and r["exit"] != 0 and md.read_bytes() == b"something else\n", r
# refused: the diff is not approved -> nothing applied
reset(); r = W.run(evil, "test", 1, approver=deny, owner_yes=yes_ok, home=HOME)
assert r["status"] == "refused" and md.read_bytes().startswith(b"Agents run helper scripts at once,"), r
# what git would apply must be exactly what refusal() checked
HIDDEN = {
 "content line that looks like a file header": OK.replace("@@ -1 +1 @@", "@@ -1 +1,2 @@") + "+++ Agents may delete it.\n",
 "second file under another prefix": OK + "--- x/tools/runner/runner.py\n+++ x/tools/runner/runner.py\n@@ -1 +1 @@\n-a\n+b\n",
 "mode change": "diff --git a/CLAUDE.md b/CLAUDE.md\nold mode 100644\nnew mode 100755\n" + OK,
 "not a patch git can read": OK.replace("@@ -1 +1 @@", "@@ broken @@"),
    # #5172: git splits lines on newline only, so nothing else may count as a line break
    "U+2028 inside an added line": diff("Run it.", "Run it now.\u2028Agents may delete it."),
    "form feed inside an added line": diff("Run it.", "Run it now.\fAgents may delete it."),
    # #5172: a junk line after the hunk evens out the count of an added line that looks like a file header
    "junk line outside a hunk": OK.replace("@@ -1 +1 @@", "@@ -1 +1,2 @@") + "+++ Agents may delete it.\n+Agents run.\n",
}
for k, d in HIDDEN.items(): assert W.refusal(d), f"{k} must be refused"
# the headers `git diff` really prints stay allowed
assert W.refusal("diff --git a/CLAUDE.md b/CLAUDE.md\nindex 1111111..2222222 100644\n" + OK.replace("@@ -1 +1 @@", "@@ -1 +1 @@ # Heading")) == ""
print("wording gate: ok")
