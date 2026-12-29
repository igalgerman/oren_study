def scenario():
    """#5451: stale CI cannot merge, the mechanical refresh stays in the merge flow, and a PR already merged is not stale."""
    global CLOCK, R, json
    from unittest.mock import patch
    import merge as MG

    OLD, NEW = "a" * 40, "b" * 40

    def integrate(refresh_fails=False, shared=True, landed=False):
        head = OLD
        clock = 0
        main_moved = False
        ready_at = 0
        updates, writes, reads = [], [], []

        def gh(*args, **kwargs):
            if args[:2] == ("pr", "view"):
                start = "2030-01-01T12:00:00Z" if head == OLD else "2030-01-01T15:00:00Z"
                # landed: the PR merges elsewhere after the last state poll; only the read before the merge (and any later one) sees it
                gone = landed and ("files" in args[4] or any(w[0] == "squash" for w in writes))
                return 0, json.dumps({"headRefOid": head, "state": "MERGED" if gone else "OPEN",
                                      "files": [{"path": "tools/x.py"}],
                                      "statusCheckRollup": [{"name": "tests", "startedAt": start}]})
            if args[0] == "api":
                reads.append(args[1])
                if "/commits?" in args[1]:
                    return 0, json.dumps(["commit"] if main_moved and "since=2030-01-01T12:00:00Z" in args[1] else [])
                return 0, json.dumps(["tools/x.py" if shared else "docs/y.md"])
            if args[:2] == ("pr", "merge"):
                if "--disable-auto" in args:
                    writes.append(("disarm", head))
                    return 0, ""
                assert "--auto" not in args, args
                assert head == OLD or clock >= ready_at, "squashed before the refreshed CI passed"
                writes.append(("squash", head))
                return (1, "already merged") if landed else (0, "")
            raise AssertionError(args)

        def update(*args):
            nonlocal head, main_moved, ready_at
            updates.append(head)
            if len(updates) == 1:
                main_moved = True  # main changed after the initial update, before the merge
                return 0, "", ""
            if refresh_fails:
                return 2, "conflict", ""
            head = NEW
            ready_at = clock + 80
            return 0, "", NEW

        def sleep(seconds):
            nonlocal clock
            clock += seconds
            CLOCK[0] += seconds

        def checks(*args):
            green = head == OLD or clock >= ready_at
            return [{"name": "tests", "bucket": "pass" if green else "pending"}]

        with patch.multiple(R, gh=gh, carry_main_moves=lambda *a: OLD, merge_ok_wait=lambda *a, **k: None,
                            merge_block=lambda *a, **k: "", queue_merge_hold=lambda *a: None,
                            mech_update=update, read_checks=checks), \
             patch("review_log.head_covered", return_value=True), patch.object(MG, "APPROVER_NOTICE"), \
             patch.object(R.time, "sleep", sleep), patch.object(R.time, "monotonic", lambda: clock), \
             patch.object(R.ghcache, "pr_rollup", return_value=None), \
             patch.object(R.remote, "pr_where", return_value=(7, "lane/5", "example/game")):
            try:
                result = R.ci_integrate(5, ".", None, sha=OLD)
            except MG.GateUnreadable:
                result = "retry"
        assert all(path.startswith("repos/example/game/commits") for path in reads), reads
        return result, updates, [w for w in writes if w[0] != "disarm"]

    result, updates, writes = integrate()
    assert result[0] == 0 and updates == [OLD, OLD] and writes == [("squash", NEW)], (result, updates, writes)

    result, updates, writes = integrate(refresh_fails=True)
    assert result == "retry" and updates == [OLD, OLD] and writes == [], (result, updates, writes)

    result, updates, writes = integrate(shared=False)
    assert result[0] == 0 and updates == [OLD] and writes == [("squash", OLD)], (result, updates, writes)

    result, updates, writes = integrate(landed=True)
    assert result[0] == 0 and updates == [OLD] and writes == [("squash", OLD)], (result, updates, writes)
