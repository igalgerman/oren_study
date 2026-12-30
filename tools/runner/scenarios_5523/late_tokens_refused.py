# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#4884 (30 Dec): a worker reported its tokens after its run line was written; GitHub reads were refused for hours, the late read took that for
    'no comment' and gave up after 3 h: the line stayed at zero and the ZERO-TOKEN-RUNS alarm fired although the report was on the issue."""
    global R, json, time
    from unittest.mock import patch
    import token_settlement as TS, usage_monitor as M
    t0, mark, logs, alarms = time.time(), TS.RECEIPT + "f" * 32, [], []
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": int(t0), "issue": 4884, "lane": "pack", "event": "worker_done", "where": "remote", "input": 0, "output": 0, "cache_read": 0, "token_receipt": mark}) + "\n")
    refused = (1, "GitHub budget guard: under 20% left for the time to the reset (app:core), only the merger and canary read until the reset")
    posted = (0, json.dumps([{"user": {"login": "igalgerman"}, "body": f"{mark}\nTOKENS: input=7 output=2 cache_read=3\nRESULT: DONE https://p", "created_at": "2026-12-30T00:00:00Z"}]))
    for hour in range(6):
        with patch.object(R.remote, "sh", lambda cmd, env=None: refused if hour < 5 else posted):
            M.tick(lambda *a: None, logs.append, now=t0 + 60 + hour * 3600, alarm=lambda *a: alarms.append(a))
    assert any("1 not read" in str(l) for l in logs), logs
    line = [e for e in M.jsonl("stats.jsonl", runs=R.RUNS) if e.get("token_receipt") == mark]
    assert [e["input"] for e in line] == [7] and M.zero_token_check(line)[0], line
