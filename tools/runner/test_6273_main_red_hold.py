"""Regression coverage for the model admission, merge and auto-wait paths."""
import json
import os
import sys
import tempfile
from unittest.mock import patch

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6273-")
os.environ["OREN_TEST"] = "1"
import fakegh
fakegh.install()
sys.argv.append("--dry-run")
import auto_wait
import precheck
import runner as r


def pr_view(conclusion, head="old", started="2026-12-26T14:00:00Z"):
    return {"state": "OPEN", "headRefOid": head, "headRefName": "lane/42",
            "statusCheckRollup": [{"name": "tools", "workflowName": "CI",
                                   "status": "COMPLETED", "conclusion": conclusion,
                                   "startedAt": started, "detailsUrl": "https://github.com/example/repo/actions/runs/99"}]}


issue = {"number": 42, "labels": ["ready-for-agent", "pack"], "body": "Acceptance"}
with (patch.object(r, "find_pr", return_value=7),
      patch.object(r.pr_rest, "view", return_value=(0, json.dumps(pr_view("FAILURE")))),
      patch.object(r, "main_red_checks", return_value=["tools"]),
      patch.object(r, "set_labels") as labels,
      patch.object(r, "set_where") as worker_entry):
    before = r.starts.day_count(42)
    for _ in range(8):
        assert r.process_locked(issue, "remote").startswith("WAITING:")
    worker_entry.assert_not_called()
    assert r.starts.day_count(42) == before
    assert all("blocked" not in call.kwargs.get("add", ()) for call in labels.call_args_list)


def auto_wait_pass(rows):
    by_number = {row["number"]: row for row in rows}

    def edit(n, add, remove, body):
        row = by_number[n]
        row["labels"] = sorted((set(row["labels"]) - set(remove)) | set(add))
        if body is not None:
            row["body"] = body
        return True

    held = auto_wait.holds(rows, r, [])
    return auto_wait.tick(rows, by_number.get, edit, with_pr={42}, pending=set(by_number), held=held)


alarm = {"number": 43, "labels": ["main-red"], "body": ""}
assert auto_wait_pass([issue, alarm]) == [42]
assert set(issue["labels"]) == {"pack", "blocked", "auto-wait"}
assert "Blocked by: #43" in issue["body"].splitlines()
assert not auto_wait_pass([issue, alarm])
assert auto_wait_pass([issue]) == [42]
assert set(issue["labels"]) == {"pack", "ready-for-agent"}
assert issue["body"] == "Acceptance"


class AdmissionPassed(Exception):
    """Stop at the boundary between the CI guard and normal runner work."""


def reaches_normal_path(task):
    try:
        r.process_locked(task, "remote")
    except AdmissionPassed:
        return
    raise AssertionError("the task never returned to normal runner work")


with (patch.object(r, "find_pr", return_value=7),
      patch.object(r.pr_rest, "view") as view,
      patch.object(r, "main_red_checks", return_value=[]),
      patch.object(r, "set_labels"),
      patch.object(r, "mech_update", return_value=(0, "", "synced")) as sync,
      patch.object(r, "set_where", side_effect=AdmissionPassed)):
    for rollup in (pr_view("FAILURE"), pr_view("FAILURE"),
                   {**pr_view("", "synced"), "statusCheckRollup": []}):
        view.return_value = (0, json.dumps(rollup))
        assert r.process_locked(issue, "remote").startswith("WAITING:")
    sync.assert_called_once()
    view.return_value = (0, json.dumps(pr_view("SUCCESS", "synced")))
    reaches_normal_path(issue)
    assert r.take_resume(42) == "review"


# The pre-check is also called after a worker opens a PR. It must not send
# a fix verdict or try even a flaky rerun for a failure known to be on main.
fresh_failure = pr_view("FAILURE")
with (patch.object(r.pr_rest, "view", return_value=(0, json.dumps(fresh_failure))),
      patch.object(r, "main_red_checks", return_value=["tools"]),
      patch.object(r, "flaky_rerun") as flaky):
    try:
        r.precheck_text(44, 7)
    except r.MainRedWaiting:
        pass
    else:
        raise AssertionError("the pre-check did not hold the main-only failure")
    flaky.assert_not_called()


# Main can go green by a rerun of its own head. In that case syncing creates
# no commit and the PR's failed jobs need an explicit rerun.
task = {**issue, "number": 44}
with (patch.object(r, "find_pr", return_value=7),
      patch.object(r.pr_rest, "view", return_value=(0, json.dumps(fresh_failure))) as view,
      patch.object(r, "main_red_checks", return_value=[]),
      patch.object(r, "set_labels"),
      patch.object(r, "head_oid_live", return_value="old"),
      patch.object(r, "mech_update", return_value=(0, "", "")) as sync,
      patch.object(r, "rerun_failed", return_value=(0, "")) as rerun,
      patch.object(r, "set_where", side_effect=AdmissionPassed)):
    for _ in range(2):
        assert r.process_locked(task, "remote").startswith("WAITING:")
    sync.assert_called_once()
    assert [call.args[0] for call in rerun.call_args_list] == ["99"]
    view.return_value = (0, json.dumps(pr_view("FAILURE", started="2099-01-01T00:00:00Z")))
    reaches_normal_path(task)
    assert r.take_resume(44) == "review"
    with (patch.dict(r.CFG, {"flaky_rerun": False}),
          patch.object(precheck, "issue_info", return_value={}),
          patch.object(precheck, "with_test_files", side_effect=lambda pr, data, *args: data),
          patch.object(r, "gh", return_value=(0, ""))):
        assert "CI check failed: tools" in r.precheck_text(44, 7)


mixed = pr_view("FAILURE")
mixed["statusCheckRollup"].append({**mixed["statusCheckRollup"][0], "name": "another check"})
for data, main in ((mixed, ["tools"]), (fresh_failure, None)):
    with (patch.object(r, "find_pr", return_value=7),
          patch.object(r.pr_rest, "view", return_value=(0, json.dumps(data))),
          patch.object(r, "main_red_checks", return_value=main),
          patch.object(r, "set_where", side_effect=AdmissionPassed)):
        reaches_normal_path(issue)

# CI can turn red after the merge starts. The merge's proof survives a main
# status change between the resolver decision and recording the task hold.
with (patch.object(r.pr_rest, "view", return_value=(1, "read refused")),
      patch.object(r, "main_red_checks", return_value=[]) as main_read):
    def resolver(_):
        raise AssertionError("a resolver was started for main-red CI")

    outcome = r.integrate_with_resolve(lambda: (6, "CI RED\ntools\n"), resolver, main_red=lambda: ["tools"])
    assert outcome[0] == "main_red"
    try:
        r.main_red_gate(45, 7, confirmed=outcome[1])
    except r.MainRedWaiting:
        pass
    else:
        raise AssertionError("the merge failure lost the main-red hold")
    main_read.assert_not_called()
    held_task = {**issue, "number": 45, "labels": ["pack", "ready-for-agent"]}
    assert auto_wait_pass([held_task, alarm]) == [45]
    assert auto_wait_pass([held_task]) == [45]

# A result that turned green before recovery still needs fresh CI if no new
# head was pushed. Rerun the whole workflow since it has no failed jobs.
with (patch.object(r, "find_pr", return_value=7),
      patch.object(r.pr_rest, "view", return_value=(0, json.dumps(pr_view("SUCCESS")))),
      patch.object(r, "main_red_checks", return_value=[]),
      patch.object(r, "set_labels"),
      patch.object(r, "head_oid_live", return_value="old"),
      patch.object(r, "mech_update", return_value=(0, "", "")),
      patch.object(r, "rerun_failed", return_value=(0, "")) as rerun,
      patch.object(r, "set_where", side_effect=AdmissionPassed)):
    assert r.process_locked(held_task, "remote").startswith("WAITING:")
    assert rerun.call_args.kwargs == {"all_jobs": True}

print("test_6273_main_red_hold ok")
