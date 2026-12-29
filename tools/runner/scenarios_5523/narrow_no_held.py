# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6570 (29 Dec, PR 6068): the owner said 'no, finish the rest without it', the reviewed PR left that part out, and his answer still held it for good. The watchdog's merge pass
    starts one check, waits with no alarm and no card, and merges the head once the check confirmed it."""
    global R, alarm_keys, json
    import re, merge_ok as M, mergegap, narrow_no, owner_q as OQ
    head, me, started, merged, cards, alarms = "a" * 40, {"login": "igalgerman"}, [], [], [], []
    q = "QUESTION: use the login token? 1) no, leave the rest of the fix without it 2) yes"; key = OQ.key_of("#701", q)
    qcs = [{"body": OQ.body(key, "#701", q, gates=[701]), "author": me, "createdAt": "2026-12-28T21:59:00Z"}]
    ics = [{"body": OQ.answer_body(key, "no, leave the rest of the fix without it"), "author": {"login": "oren-study-bot"}, "createdAt": "2026-12-29T09:22:22Z"}]
    pr = {"number": 7, "title": "t", "labels": [], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": head, "headRefName": "lane/701", "baseRefName": "main", "body": "Fixes #701",
          "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "completedAt": "2026-12-29T09:50:00Z"}], "files": [{"path": "tools/runner/x.py"}],
          "commits": [{"oid": head, "committedDate": "2026-12-29T09:40:00Z"}], "comments": [{"body": "TEST: T0\nVERDICT: PASS", "createdAt": "2026-12-29T09:55:00Z", "author": me}]}
    R.gh = lambda *a, **k: (0, "diff --git a/tools/runner/x.py b/tools/runner/x.py\n+x = 1\n" if a[:2] == ("pr", "diff") else json.dumps(pr if a[:2] == ("pr", "view") else [{"number": 701, "labels": [], "body": ""}] if a[:2] == ("issue", "list") else {"labels": [], "body": ""}))
    OQ.gate_read = lambda n, *a, **k: (list(ics), list(qcs))
    R._approver_files_read = lambda *a, **k: ([{"path": "tools/runner/x.py", "previous": "", "status": "modified"}], {}, "ok")
    R.HIS_REASON = lambda *a: ""; R.REVIEW_OK = lambda *a: True; R.head_oid_live = lambda p: head
    R.remote.start = lambda n, prompt, cwd, **kw: started.append(prompt) or {"ok": True}
    def merge(k):
        why = R.merge_block(int(k), sha=head)
        if why: return 1, f"REFUSED: PR #{k}: {why}"
        merged.append(k); return 0, "merged"
    tick = lambda: mergegap.tick(R.gh, merge, lambda *a, **k: alarms.append(a), R.RUNS / "mergegap.json", now=M.time.time() + 14 * 86400, card=lambda r: cards.append(r), read_prs=lambda: [pr])
    tick(); tick()
    assert len(started) == 1 and not merged and not cards and not alarms, (len(started), merged, cards, alarms)
    code = re.search(r"CONFIRM ([0-9a-f]{16})", started[0])[1]
    pr["comments"].append({"body": f"REASON: the part is gone\nnarrow-no PR #7 head {head} card {key} CONFIRM {code}", "createdAt": "2026-12-29T10:10:00Z", "author": me})
    tick()
    assert merged == ["7"] and len(started) == 1 and not cards and not alarms, (merged, cards, alarms)
