"""The live watchdog scans reuse PR details without reusing checks or merge state."""
import json
import os
from pathlib import Path
import tempfile

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="5847-pr-scan-")
os.environ["OREN_TEST"] = "1"

import pr_list
import watchdog as W

FIELDS = "number,headRefOid,mergeable,body,comments,commits,files,statusCheckRollup"
DETAILS = {"body", "comments", "commits", "files"}
row = {
    "number": 7, "headRefOid": "head", "baseRefName": "main", "baseRefOid": "base",
    "updatedAt": "time", "mergeable": "MERGEABLE", "body": "Fixes #6",
    "comments": [], "commits": [], "files": [], "statusCheckRollup": ["green"],
}
calls = []


def gh(*args):
    if args[0] == "api":
        return 0, json.dumps([{"number": row["number"], "head": {"sha": row["headRefOid"]},
                              "base": {"ref": row["baseRefName"], "sha": row["baseRefOid"]}}])
    fields = args[args.index("--json") + 1].split(",")
    if "baseRefOid" in fields:
        return 1, 'Unknown JSON field: "baseRefOid"'
    calls.append((args[1], set(fields)))
    data = {field: row[field] for field in fields}
    return 0, json.dumps([data] if args[1] == "list" else data)


def read():
    with pr_list.scanning():
        return pr_list.read(gh, FIELDS, repo="test/repo")[0]


assert read()["body"] == "Fixes #6"
assert any(fields & DETAILS for _, fields in calls)
calls.clear()
row.update(statusCheckRollup=["red"], mergeable="CONFLICTING")
p = read()
assert p["statusCheckRollup"] == ["red"] and p["mergeable"] == "CONFLICTING"
assert calls and all(not fields & DETAILS for _, fields in calls), calls

for key in ("headRefOid", "baseRefOid", "baseRefName", "updatedAt"):
    calls.clear()
    row[key] += "-new"
    assert read()["comments"] == []
    assert any(fields & DETAILS for _, fields in calls), (key, calls)

calls.clear()
pr_list.read(gh, FIELDS, repo="test/repo")
assert any(fields & DETAILS for _, fields in calls), "a normal decision read still asks for PR details"
# A node-limit refusal switches to a small list, with live point reads
# for checks only after the scan has already filled the detail cache.
def limited_gh(*args):
    if args[0] == "api":
        return gh(*args)
    fields = args[args.index("--json") + 1].split(",")
    if args[1] == "list" and "statusCheckRollup" in fields:
        return 1, "GraphQL query exceeds node limit"
    return gh(*args)


calls.clear()
row["statusCheckRollup"] = ["green again"]
with pr_list.scanning():
    result = pr_list.read(limited_gh, FIELDS, repo="test/repo")
assert result[0]["statusCheckRollup"] == ["green again"]
assert [fields for kind, fields in calls if kind == "view"] == [{"statusCheckRollup"}]
print("ok #5847 scan details and live checks")

# Exercise the real ticks with a fake GitHub and cloud launcher. Even during
# the main loop, these scans must ask GitHub for current PR state.
row.update(number=8, title="Example", isDraft=False, autoMergeRequest=None,
           labels=[], createdAt="2023-01-01T00:00:00Z", updatedAt="2023-01-01T00:00:00Z",
           headRefName="lane/6", baseRefName="main", mergeable="CONFLICTING",
           body="Fixes #6", statusCheckRollup=[{"name": "tests", "conclusion": "FAILURE"}])
started = []
api_reads = []
suite = False


def fake_run(cmd, **kwargs):
    if cmd[:2] != ["gh", "api"]:
        return 1, ""
    path = cmd[2].split("/", 3)[-1]
    api_reads.append(path)
    if path.endswith("/check-suites"):
        return 0, json.dumps({"check_suites": [{"app": {"slug": "github-actions"}}] if suite else []})
    if path.startswith("commits/"):
        return 0, json.dumps({"commit": {"committer": {"date": "2023-01-01T00:00:00Z"}}})
    if path.startswith("pulls/") and "--jq" in cmd:
        assert W.R.ghcache.fresh_needed()
        return 0, row["headRefOid"]
    if path.startswith("pulls?"):
        return 0, "[]"
    return 0, "{}"


def fake_gh(*args, **kwargs):
    if args[:2] == ("pr", "diff"):
        assert W.R.ghcache.fresh_needed()
        return 0, "diff --git a/example b/example"
    if args[:2] == ("pr", "list") or args[:2] == ("pr", "view"):
        assert W.R.ghcache.fresh_needed()
        return gh(*args)
    if args[0] == "api" and "per_page=100" in args[1]:
        return gh(*args)
    if args[0] == "api":
        return fake_run(["gh", *args], **kwargs)
    return 0, "[]"


W.R.gh = fake_gh
W.R.run = fake_run
W.alarm = lambda *args, **kwargs: None
W._in_tick["on"] = True


def review():
    calls.clear()
    W.step("review_gap_tick", W.review_gap_tick, now=1e10, ts=[],
           launch=lambda n, *args, **kwargs: started.append(n) or {"ok": True},
           seen_path=Path(W.R.RUNS) / "seen.json", limit=10)
    return list(calls)


def sweep():
    calls.clear()
    W._sweep_last[0] = 0
    test = os.environ.pop("OREN_TEST")
    try:
        W.step("merge_ok_sweep_tick", W.merge_ok_sweep_tick, limit=10)
    finally:
        os.environ["OREN_TEST"] = test
    return list(calls)


def ci():
    calls.clear()
    api_reads.clear()
    W._cig["last"] = 0
    W.step("ci_gate_tick", W.ci_gate_tick, limit=10)
    return json.loads((W.R.RUNS / "actions_health.json").read_text())["no_suite"]


assert any(fields & {"body", "comments", "commits"} for _, fields in review())
assert not started
row["statusCheckRollup"] = [{"name": "tests", "conclusion": "SUCCESS"}]
assert all(not fields & DETAILS for _, fields in review())
assert started == [6], started

assert any("files" in fields for _, fields in sweep())
warm = sweep()
assert warm and all(not fields & DETAILS for _, fields in warm), warm
row["baseRefOid"] += "-moved"
assert any("files" in fields for _, fields in sweep())
row["updatedAt"] = "2023-01-02T00:00:00Z"
assert any("comments" in fields for _, fields in sweep())

row["mergeable"] = "MERGEABLE"
assert ci() == [8] and any(path.startswith("commits/") for path in api_reads), api_reads
suite = True
assert ci() == []
assert calls and all(not fields & DETAILS for _, fields in calls), calls
assert [path for path in api_reads if path.startswith("commits/")] == [
    f"commits/{row['headRefOid']}/check-suites"], api_reads
print("ok #5847 watchdog ticks reuse details and see decisions change on the same head")

# Make a Tier R candidate eligible only when its list checks turn green.
# The same-head check can then turn red again at the actual card gate.
row.update(headRefOid="a1" * 20, labels=[{"name": "owner-merge"}],
           statusCheckRollup=[{"name": "tests", "conclusion": "FAILURE"}],
           comments=[{"author": {"login": "igalgerman"}, "body": "TEST: T0\nVERDICT: PASS",
                      "createdAt": "2023-01-03T00:00:00Z"}],
           commits=[{"committedDate": "2023-01-01T00:00:00Z"}])
gate_reads, cards = [], []
original_sweep = W.R.merge_ok_sweep
original_gh = W.R.gh


def card_gh(*args, **kwargs):
    if args[:2] == ("pr", "view") and args[-1] == W.MO.FINAL_FIELDS:
        assert W.R.ghcache._live_pr(["gh", "pr", "view"]) and not pr_list.is_scanning()
        gate_reads.append(args)
        result = {f: row[f] for f in W.MO.FINAL_FIELDS.split(",")}
        result["statusCheckRollup"] = [{"name": "tests", "conclusion": "FAILURE"}]
        return 0, json.dumps(result)
    return original_gh(*args, **kwargs)


def post_card(pr, head, issues, title, verdict):
    if W.MO._final(pr, head) == "":
        cards.append(pr)
        return "card"
    return ""


W.R.gh = card_gh
W.R.merge_ok_sweep = lambda prs, **kwargs: original_sweep(
    prs, post=post_card, first=lambda *args: False, issue_labels=lambda n: [])
sweep()
assert not gate_reads
row["statusCheckRollup"] = [{"name": "tests", "conclusion": "SUCCESS"}]
sweep()
assert len(gate_reads) == 1 and not cards, (gate_reads, cards)

# Watchdog timing keeps its existing slow line and includes real endpoint
# counts, including repeats, without printing query values.
logs = []
W.log = logs.append
W.STEP_SLOW_S = 0


def note_reads():
    for _ in range(2):
        endpoint = W.R.ghcache.endpoint_of(["gh", "api", "repos/test/repo/issues/42/comments?per_page=100"])
        W.R.ghcache.note_call(endpoint=endpoint)


W.step("ci_gate_tick", note_reads, limit=10)
assert any("ci_gate_tick took " in line and "repos/{o}/{r}/issues/{n}/comments 2" in line for line in logs), logs

# Refresh unchanged entries in batches, and keep the rest of the scan when
# one PR changes after the list request.
batch = {n: dict(row, number=n) for n in range(100, 100 + pr_list.REFILL_MAX + 3)}
views = []
move = False


def batch_gh(*args):
    if args[0] == "api":
        return 0, json.dumps([{"number": n, "head": {"sha": p["headRefOid"]},
                              "base": {"ref": p["baseRefName"], "sha": p["baseRefOid"]}}
                             for n, p in batch.items()])
    fields = args[-1].split(",")
    if args[1] == "list":
        return 0, json.dumps([{f: p[f] for f in fields} for p in batch.values()])
    n = int(args[2])
    if DETAILS.intersection(fields):
        views.append(n)
    p = batch[n]
    if move and n == 100:
        p = dict(p, body="Updated", headRefOid="moved")
    return 0, json.dumps({f: p[f] for f in fields})


def read_batch(now):
    return pr_list.read(batch_gh, FIELDS, repo="test/batch", now=now, scan=True)


assert len(read_batch(1000)) == len(batch)
views.clear()
expiry = 1000 + W.R.ghcache.COMMENTS_KEEP
assert len(read_batch(expiry)) == len(batch)
assert len(views) == pr_list.REFILL_MAX, views
views.clear()
assert len(read_batch(expiry + 1)) == len(batch)
assert len(views) == 3, views
views.clear()
batch[100]["updatedAt"] = "changed"
move = True
got = {p["number"]: p for p in read_batch(expiry + 2)}
assert len(got) == len(batch) and views == [100], views
assert got[100]["body"] == "Updated" and got[100]["statusCheckRollup"] == []
views.clear()
assert len(read_batch(expiry + 3)) == len(batch) and views == [100], views
