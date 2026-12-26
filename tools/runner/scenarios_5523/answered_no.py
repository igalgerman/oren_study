# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5685 (24 Dec): the owner said 'no: only record it' to a design question, the fix round did that and the approver approved the new head: the gate stayed closed
    on his old 'no' and no card was asked. The sweep asks ONE card for the new head."""
    global R, alarm_keys, json
    import merge_ok as M, owner_q as OQ
    old, new, me, asked = "a" * 40, "b" * 40, {"login": "igalgerman"}, []
    q = "QUESTION: delete the folders? 1) no: only record it 2) yes"; key = OQ.key_of("#701", q)
    qcs = [{"body": OQ.body(key, "#701", q, gates=[701]), "author": me, "createdAt": "2026-12-24T00:56:00Z"}]
    ics = [{"body": OQ.answer_body(key, "לא: רק לרשום ביומן"), "author": {"login": "oren-study-bot"}, "createdAt": "2026-12-24T05:33:18Z"}]
    pr = {"number": 7, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": new, "baseRefName": "main", "body": "Fixes #701",
          "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "startedAt": "2026-12-24T06:00:00Z"}], "files": [{"path": "tools/runner/x.py"}],
          "commits": [{"oid": old, "committedDate": "2026-12-23T16:00:00Z"}, {"oid": new, "committedDate": "2026-12-24T05:43:14Z"}],
          "comments": [{"body": "VERDICT: PASS", "createdAt": "2026-12-24T06:01:00Z", "author": me}]}
    R.gh = lambda *a, **k: (0, json.dumps(pr))
    R._pr_git = lambda *a, **k: (lambda args: (0, ""))
    OQ.gate_read = lambda n, *a, **k: (ics, qcs)
    R._approved_for = lambda *a: True; R._approver_code = lambda *a: "c0de"; R.APPROVER_STUCK = lambda *a: ""; R._approver_rerun = lambda *a, **k: None
    sweep = lambda: R.merge_ok_sweep([pr], post=lambda p, sha, *a: asked.append((p, sha)) or "url", issue_labels=lambda n: [], first=lambda *a: "merge-system")
    assert sweep() == [7] and asked == [(7, new)], asked
    pr["commits"].pop(); pr["headRefOid"] = old      # no work since his 'no': nothing to ask
    assert sweep() == [] and len(asked) == 1 and not alarm_keys(), (asked, alarm_keys())
