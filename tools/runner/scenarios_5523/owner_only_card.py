# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5680 (24 Dec, PR 5560): the approver rejected the head as owner-only, the PR had no owner label, the card sweep skipped it: no card, no way to say yes.
    Also: an older 'FIX pre-check: CI failed' line on a head whose checks are now green does not block the card."""
    global R, json
    import merge_ok as M, owner_q as OQ
    K, H = "0123456789abcdef", "a" * 40
    cm = lambda body, at: {"body": body, "createdAt": at, "author": {"login": "igalgerman"}}
    passed = cm(f"review head {H[:7]}\nTEST: T0\nVERDICT: PASS", "2030-01-02T00:00:00Z")
    bounce = lambda pts: cm(f"VERDICT: FIX pre-check (no review was started): {pts}\nFix these points.", "2030-01-03T00:00:00Z")
    ci = bounce("CI check failed: tools (reproduce: python3 tools/run_tool_tests.py)")
    # #5299: `flag` "card" = the line `OWNER-CARD: secret-or-money`, the one REJECT that is the owner's; a bare `OWNER-ONLY: yes` makes no card
    line = {"card": "OWNER-ONLY: yes\nOWNER-CARD: secret-or-money", "yes": "OWNER-ONLY: yes", "no": "OWNER-ONLY: no"}
    reject = lambda n, flag: cm(f"It changes what is paid.\n{line[flag]}\napprover PR #{n} head {H} REJECT {K}", "2030-01-04T00:00:00Z")
    prs, cards, added = {}, [], []
    fixed, plain = [{"path": ".claude/settings.json", "status": "modified"}], [{"path": "tools/x.py", "status": "modified"}]
    R._approver_files_read = lambda n, log=None: (fixed if n in (4, 5, 6, 7) else plain, {}, "ok")      # 4-7: a file of his fixed list
    def pr(n, *comments, rejected="", red=False):
        if rejected:
            comments += (reject(n, rejected),)
            mark = R._approver_mark(n, H, [n + 100]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(K, encoding="utf-8")
        prs[n] = {"number": n, "title": "t", "labels": [], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": H, "body": f"Fixes #{n + 100}", "state": "OPEN", "baseRefName": "main",
                  "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "FAILURE" if red else "SUCCESS"}], "files": [{"path": "tools/x.py"}],
                  "commits": [{"committedDate": "2030-01-01T00:00:00Z"}], "comments": list(comments)}
        return prs[n]
    def gh(*a, **k):
        if a[:2] == ("pr", "view"): return 0, json.dumps({f: prs[int(a[2])].get(f) for f in a[a.index("--json") + 1].split(",")})
        if a[:3] == ("api", "-X", "POST") and a[3].endswith("/labels"): added.append((int(a[3].split("/")[-2]), a[-1])); return 0, "[]"
        return 1, "not faked"
    R.gh, R.APPROVER_FIRST, R.ISSUE_LABELS = gh, lambda *a, **k: "", lambda n, log=None: []
    OQ.post = lambda target, text, **k: cards.append(text) or f"url-{len(cards)}"
    OQ.question_comments = lambda *a, **k: []
    M.auto_carry_live = lambda *a, **k: False
    M.card_info = lambda n: ("ok", "tools", "")      # the file list read (R.run) is outside this scenario
    sweep = lambda p: R.merge_ok_sweep([p], issue_labels=lambda n: [])
    # rejected as owner-only, no owner label: the label is added and the card says who rejected
    assert sweep(pr(1, passed, rejected="card")) == [1], cards
    assert added == [(1, "labels[]=owner-merge")] and len(cards) == 1 and M.is_rejection(cards[0]), (added, cards)
    # #5299: only `OWNER-ONLY: yes`, no OWNER-CARD line, no file of the fixed list: no label, no card
    added.clear(); cards.clear()
    assert sweep(pr(9, passed, rejected="yes")) == [] and not added and not cards, (added, cards)
    # the same for an approver-first kind (its approver run is in the review log)
    import review_log
    added.clear(); cards.clear(); R.APPROVER_FIRST = lambda *a, **k: "merge-system"
    p = pr(8, passed, rejected="card");review_log.record(8, H, "opus", "medium", "approver", "", R.RUNS)
    assert sweep(p) == [8] and len(added) == 1 and M.is_rejection(cards[0]), (added, cards)
    R.APPROVER_FIRST = lambda *a, **k: ""
    # a fixable rejection (OWNER-ONLY: no) is the worker's: no label, no card
    added.clear(); cards.clear()
    assert sweep(pr(2, passed, rejected="no")) == [] and not added and not cards, (added, cards)
    # an older 'CI failed' pre-check on a head that is green now: the card is posted, with and without the rejection
    assert sweep(pr(3, passed, ci, rejected="card")) == [3] and len(cards) == 1, cards
    cards.clear(); p = pr(4, passed, ci); p["labels"] = [{"name": "owner-merge"}]
    assert sweep(p) == [4] and len(cards) == 1, cards
    cards.clear(); p = pr(5, passed, ci); p["labels"] = [{"name": "owner-merge"}]      # the held head's ask (no rollup in its own read)
    real, R.gh = R.gh, lambda *a, **k: (0, json.dumps([{"name": "tools", "bucket": "pass"}])) if a[:2] == ("pr", "checks") else real(*a, **k)
    R.merge_ok_post_if_green(5, H, [105]); R.gh = real
    assert len(cards) == 1, cards
    # the other half: still red, or a pre-check with another point, blocks as before
    cards.clear()
    for n, p in ((6, pr(6, passed, ci, red=True)), (7, pr(7, passed, bounce("CI check failed: tools; the PR body has no `Fixes #107` line")))):
        p["labels"] = [{"name": "owner-merge"}]
        assert sweep(p) == [] and not cards, (n, cards)
