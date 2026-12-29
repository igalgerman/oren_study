# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, ...).
def scenario():
    """#6534 (29 Dec): no worker ran and 0 tasks could start while wanted work sat parked by the daily cap of 5. Under the floor the parked entry is filed, once."""
    global R, json, subprocess, time
    import week_fill as WF, value_gate as VG
    now = time.time()
    entry = {"title": "A slow step", "labels": ["area:factory"], "creator": "agent", "project": "infra", "paths": [],
             "body": "Problem: x\nGain: speed\nMeasured: 4 failed runs\nRepeated: 4 times\nTarget: 0 runs\nCheck date: 2099-01-01\n"}
    line = {"id": 1, "body": "line " + VG.cap_marker(entry), "created_at": "2026-12-28T00:00:00Z", "user": {"login": "igalgerman"}}
    calls = []
    def run(args, **kw):
        a = " ".join(args)
        if "PATCH" in args: line["body"] = args[-1][5:]; out = {}
        elif "/comments" in a: out = [line]
        else: out = [{"number": 7, "title": "Rolling list: agent", "body": "", "user": {"login": "igalgerman"}}] if "creator:agent" in a else []
        return subprocess.CompletedProcess(args, 0, json.dumps(out), "")
    def call(cmd, **kw):
        calls.append(cmd); return subprocess.CompletedProcess(cmd, 0, "https://x/issues/9", "")
    st = {}; WF.reading(st, now, 0, 3); WF.save(st, R.RUNS)
    passes = [WF.promote(now, run, state=st, call=call, repos=["o/r"], runs=R.RUNS, log=lambda *_: None) for _ in range(2)]
    assert passes == [[9], []] and len(calls) == 1 and "TAKEN #9" in line["body"], (passes, calls, line)
