def scenario():
    """#5451: stale CI cannot merge or arm, and mechanical refresh stays in the merge flow."""
    global CLOCK, R, json
    from unittest.mock import patch
    import merge as MG

    OLD, NEW = "a" * 40, "b" * 40

    def integrate(stage, refresh_fails=False, shared=True):
        head = OLD
        clock = 0
        main_moved = False
        ready_at = 0
        updates, writes, reads = [], [], []

        def gh(*args, **kwargs):
            nonlocal main_moved
            if args[:2] == ("pr", "view"):
                start = "2030-01-01T12:00:00Z" if head == OLD else "2030-01-01T15:00:00Z"
                return 0, json.dumps({"headRefOid": head, "state": "OPEN", "files": [{"path": "tools/x.py"}],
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
                if "--auto" in args:
                    writes.append(("arm", head))
                    if head == NEW:
                        return 1, "auto-merge is not allowed"
                    if stage == "poll":
                        return 0, ""
                    if stage == "merge":
                        main_moved = True
                    return 1, "Pull request is in clean status"
                assert head == OLD or clock >= ready_at, "squashed before the refreshed CI passed"
                writes.append(("squash", head))
                return 0, ""
            raise AssertionError(args)

        def update(*args):
            nonlocal head, main_moved, ready_at
            updates.append(head)
            if len(updates) == 1:
                main_moved = stage == "arm"  # main changed after the initial update
                return 0, "", ""
            if refresh_fails:
                return 2, "conflict", ""
            head = NEW
            ready_at = clock + 80
            return 0, "", NEW

        def sleep(seconds):
            nonlocal clock, main_moved
            clock += seconds
            CLOCK[0] += seconds
            if stage == "poll":
                main_moved = True

        def checks(*args):
            green = head == NEW and clock >= ready_at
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
        assert reads and all(path.startswith("repos/example/game/commits") for path in reads), reads
        return result, updates, writes

    for stage in ("arm", "merge", "poll"):
        result, updates, writes = integrate(stage)
        before_refusal = [] if stage == "arm" else [("arm", OLD)]
        assert result[0] == 0 and updates == [OLD, OLD], (stage, result, updates, writes)
        assert writes == before_refusal + [("disarm", OLD), ("arm", NEW), ("squash", NEW)], (stage, writes)

    result, updates, writes = integrate("arm", refresh_fails=True)
    assert result == "retry" and updates == [OLD, OLD] and writes == [("disarm", OLD)], (result, updates, writes)

    result, updates, writes = integrate("arm", shared=False)
    assert result[0] == 0 and updates == [OLD] and writes == [("arm", OLD), ("squash", OLD)], (result, updates, writes)
