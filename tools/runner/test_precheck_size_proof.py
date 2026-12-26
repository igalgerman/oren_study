"""#5282: the pre-check names a PR with over 10 code files and no `Cannot split:` line, and an Acceptance point with no proof line in the PR body.
Log mode (default) only records; on refuses; off does nothing. Run: python3 tools/runner/test_precheck_size_proof.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import precheck as P, runner as R, prfake

def f(path): return {"path": path, "additions": 1, "deletions": 0}
ISSUE = {"labels": [], "body": "Intro\n\n## Acceptance\n- [ ] The box is red.\n- [ ] The box is round.\n  with a second line\n- [ ] LIVE: 7 days later, posted here.\n\n## Out of scope\n- not this\n"}
BODY = "Fixes o/r#7\n\nAcceptance:\n1. red: `tools/runner/test_box.py`\n2. round: `tools/runner/box.py`\n"
CODE = [f(f"tools/runner/m{i}.py") for i in range(11)]
NOISE = [f("tools/runner/test_m.py"), f("docs/a.md"), f("README.md"), f("oren2/index.html"), f("oren2/cf/public/index.html"), f("oren2/tests/x.test.js")]
PR = {"body": BODY, "files": CODE[:10] + NOISE, "labels": [], "statusCheckRollup": [], "isDraft": False}

# size: tests, docs and built files are not counted
assert P.new_fails(PR, ISSUE) == [], P.new_fails(PR, ISSUE)
big = {**PR, "files": CODE}
got = P.new_fails(big, ISSUE)
assert len(got) == 1 and "11 files" in got[0] and "Cannot split:" in got[0], got
assert P.new_fails({**big, "body": BODY + "\nCannot split: one mechanical rename\n"}, ISSUE) == []
assert P.new_fails({**big, "body": BODY + "\nCannot split:\n"}, ISSUE), "an empty reason is no reason"

# proof: every point needs a numbered line with a test or a file; LIVE points are proven after the merge
got = P.new_fails({**PR, "body": "Fixes o/r#7\n\n## Acceptance\n1. red: `test_box.py`\n2. round, trust me\n\n## Merge\n2. `x.py`\n"}, ISSUE)
assert len(got) == 1 and "2 (The box is round." in got[0] and "1 (" not in got[0] and "LIVE" not in got[0], got
got = P.new_fails({**PR, "body": "Fixes o/r#7"}, ISSUE)
assert "1 (The box is red." in got[0] and "2 (The box is round." in got[0], got
for body in ("Acceptance 1: test_box\nAcceptance 2: tools/x.py", "**Acceptance**\n\n| # | proof |\n|---|---|\n| 1 | `a.test.js` |\n| 2 | `b.mjs` |",
             "Acceptance:\n- 1) red\n      `tools/a.py`\n- 2) round: LIVE-PROOF: seen on the phone"):
    assert P.new_fails({**PR, "body": body}, ISSUE) == [], (body, P.new_fails({**PR, "body": body}, ISSUE))
assert P.new_fails({**PR, "body": ""}, None) == [] and P.new_fails({**PR, "body": ""}, {"body": "no section"}) == [], "unknown issue = no proof rule"

# modes: log (default) passes, on refuses, off is silent
bad = {**big, "body": "Refs o/r#7", "files": CODE + NOISE[:1]}
assert P.check(bad, 7, info=ISSUE) == [] and P.run(bad, 7, info=ISSUE) is None
assert len(P.check(bad, 7, info=ISSUE, new="on")) == 2
assert P.run(bad, 7, {"precheck_new": "on"}, ISSUE).startswith("VERDICT: FIX")
assert P.run(bad, 7, {"precheck_new": "off"}, ISSUE) is None

# the runner records a would-be refusal in log mode, and nothing in off mode
seen, orig = [], (R.gh, R.stat, P.issue_info, dict(R.CFG))
try:
    R.gh = prfake.gh(bad); P.issue_info = lambda n, gh=None: ISSUE
    R.stat = lambda n, lane, event, **k: seen.append((n, event, k))
    assert R.precheck_text(7, 5) is None
    assert seen == [(7, "precheck_would", {"pr": 5, "rules": ["files", "proof"]})], seen
    seen.clear(); R.CFG["precheck_new"] = "off"; assert R.precheck_text(7, 5) is None and seen == []
    R.CFG["precheck_new"] = "on"; assert R.precheck_text(7, 5).startswith("VERDICT: FIX") and seen == []
finally:
    R.gh, R.stat, P.issue_info = orig[:3]; R.CFG.clear(); R.CFG.update(orig[3])

# the 3-day log report: posted once, counting each PR once per rule
import nightly as N
ev = [{"event": "precheck_would", "ts": t, "pr": p, "rules": r} for t, p, r in ((10, 1, ["files"]), (20, 1, ["files", "proof"]), (30, 2, ["proof"]))]
posts, st = [], {}
day = 86400
N.precheck_log_report(st, ev, 0, "log", posts.append)
assert st["precheck_log_v2_since"] == 0 and posts == []
N.precheck_log_report(st, ev, 2 * day, "log", posts.append); assert posts == []
N.precheck_log_report(st, ev, 3 * day, "log", posts.append)
assert len(posts) == 1 and "2 PRs" in posts[0] and "files: 1" in posts[0] and "proof line: 2" in posts[0] and 'precheck_files = "on"' in posts[0] and 'precheck_proof = "on"' in posts[0], posts
N.precheck_log_report(st, ev, 4 * day, "log", posts.append); assert len(posts) == 1, "once"
st2 = {}; N.precheck_log_report(st2, ev, 0, "on", posts.append); assert st2 == {} and len(posts) == 1
def boom(text): raise RuntimeError("gh down")
st3 = {"precheck_log_v2_since": 0}; N.precheck_log_report(st3, ev, 3 * day, "log", boom); assert not st3.get("precheck_log_v2_posted"), "a failed post is tried again"

# Slash-separated prose and issue references supply no proof, even in a heading.
false_proofs = (
    "Acceptance:\n1. n/a\n2. n/a",
    "Acceptance:\n1. checked by hand and/or by eye",
    "Acceptance: done, checked on desktop/mobile",
    "Acceptance: https://github.com/o/r/issues/7",
    "Acceptance:\n1. o/r#7",
)
for body in false_proofs:
    failures = P.new_fails({**PR, "body": body}, ISSUE)
    assert len(failures) == 1 and "1 (The box is red." in failures[0] and "2 (The box is round." in failures[0], (body, failures)

for prose in ("", "Checks are described below.\n"):
    body = f"{BODY.split('2. round:')[0]}{prose}LIVE-PROOF: the box is round"
    assert P.new_fails({**PR, "body": body}, ISSUE) == [], body
one_live = P.new_fails({**PR, "body": "LIVE-PROOF: observed in the deployed app"}, ISSUE)
assert len(one_live) == 1 and "1 (The box is red." not in one_live[0] and "2 (The box is round." in one_live[0]

closing = {**PR, "body": BODY.replace("Fixes o/r#7", "Fixes #5282")}
assert P.refs_rewrite(closing, 5282, ISSUE, new=P.cfg_new_mode({"precheck_proof": "on"})) == closing["body"].replace("Fixes", "Refs", 1)

# PR body formats reported as false positives during the first log window.
for body in (
    "## Acceptance (`tests/test_box.py`)\n1. Red\n2. Round",
    "## Acceptance\n1. `images/box.png`\n2. same file",
    "## Acceptance\n1. `fixtures/box.txt`\n2. same test",
    "## Acceptance\n1. `fixtures/boxes/`\n2. tools/runner",
    "## Acceptance\n1. `test_box.py`\n2. Verified manually\n\nLIVE-PROOF: observed in the deployed app",
):
    assert P.new_fails({**PR, "body": body}, ISSUE) == [], (body, P.new_fails({**PR, "body": body}, ISSUE))

related = {"body": "## Acceptance\n- [ ] Related: #42\n- [ ] The box is round."}
assert P.new_fails({**PR, "body": "Acceptance 2: box.txt"}, related) == []
assert P.new_fails({**PR, "body": "Acceptance 1: same test/file\nAcceptance 2: same test"}, ISSUE)
assert P.new_fails({**PR, "body": "Acceptance 1: red\nLIVE-PROOF:"}, ISSUE)

phone_suite = {"body": "## Acceptance\n- [ ] Related: #42\n- [ ] The `flow phone` suite passes.\n- [ ] Verify on the phone."}
failures = P.new_fails({**PR, "body": ""}, phone_suite)
assert len(failures) == 1 and "2 (The `flow phone` suite passes." in failures[0] and "1 (" not in failures[0] and "3 (" not in failures[0], failures
assert P.new_fails({**PR, "body": "LIVE-PROOF: observed in CI"}, phone_suite) == []

for enforced, logged in (("files", "proof"), ("proof", "files")):
    recorded = []
    cfg = {"precheck_new": "off", f"precheck_{enforced}": "on", f"precheck_{logged}": "log"}
    gate, verdict = P.gate_logged(bad, 7, cfg, ISSUE, lambda rules, why: recorded.extend(rules))
    assert gate == "fix" and recorded == [logged], (gate, verdict, recorded)
    assert ("11 files" in verdict) == (enforced == "files")
    assert ("missing" in verdict or "no proof line" in verdict) == (enforced == "proof")
    assert P.run(bad, 7, cfg, ISSUE) == verdict


# The previous report does not suppress remeasurement, and only the logging rule is counted.
st = {"precheck_log_since": 0, "precheck_log_posted": True}
posts = []
modes = P.cfg_new_mode({"precheck_files": "on"})
start = 10 * day
N.precheck_log_report(st, ev, start, modes, posts.append)
assert posts == []
new_events = [
    {"event": "precheck_would", "ts": start + 1, "pr": 3, "rules": ["files"]},
    {"event": "precheck_would", "ts": start + 2, "pr": 4, "rules": ["proof"]},
]
N.precheck_log_report(st, ev + new_events, start + 3 * day, modes, posts.append)
assert len(posts) == 1 and "1 PRs" in posts[0] and "missing proof line: 1" in posts[0], posts
assert 'precheck_proof = "on"' in posts[0] and "precheck_files" not in posts[0]
print("ok #5282")
