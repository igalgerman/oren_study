#!/usr/bin/env python3
"""#3370 the Dot gets status on request, and nothing is posted to it on a timer any more: the 30-minute FACTORY SYNC post, its alarm (DOT SYNC STALE)
and the console "Dot sync" line are gone, while `ROY REQUEST <id> STATUS` is still answered by script (the `status` op of dot_ops.py).
Fakes only: the real wired bridge (slack_fakes.wired) on a fake clock. Run: python3 tools/runner/test_dot_status_request.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-status-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_fakes as E, slack_bridge as B, dot_exec as X, dot_ops as D

H = tempfile.mkdtemp(prefix="dotstatus-"); (Path(H) / "slack").mkdir()
ran = []
def run(cmd): ran.append(cmd); return 0, "STATE: 2 open PRs, 1 lane running"
def go(body, rid=None): return X.execute(body, alarm=lambda m: None, call=lambda op, a=None: D.call(op, a, home=H, run=run, alarm=lambda m: None, repo="o/r"))

# 1 the wired bridge, 24 fake hours: no FACTORY SYNC, no DOT SYNC STALE, no timer post of any kind to the dot
clk = E.Clk(); br, hc, slack, flags = E.wired(clk)
E.drive(br, clk, [], [], seconds=24 * 3600, recv_s=60)
assert not [p for p in slack.posts if "SYNC" in p[1]], f"no sync post in 24 h: {slack.posts}"
assert not [t for _, t in hc if "SYNC" in t], f"no sync alarm in 24 h: {hc}"
assert slack.posts == [], "the bridge posts nothing to the dot on its own while nobody asks"
assert "dot_sync" not in br.state, "no sync state is kept"

# 2 the Dot asks for status at any time and gets the live answer in the thread (the `status` operation)
br.dot_run = go; br.roy_channels = lambda: {E.DOT_CH}
slack.posts.clear(); hc.clear()
br.handle(E.REQ("st-0001", "STATUS", "500.1"))
answers = [p for p in slack.posts if p[1].startswith("FACTORY OK st-0001")]
assert answers and answers[0][0] == E.DOT_CH and answers[0][2] == "500.1" and "2 open PRs" in answers[0][1], f"STATUS answered in its thread by script: {slack.posts}"
assert ran and any("dot_reads.py" in " ".join(c) for c in ran), "the answer comes from the script (the snapshot of live state), not from notes"
assert not [t for _, t in hc if "st-0001" in t], "a STATUS never wakes the inspector"

# 3 the sync verbs are gone from the code and the Dot prompt
import dot_factory as DF
src = (HERE / "dot_factory.py").read_text(encoding="utf-8")
assert "SYNC" not in DF.DOT_PROMPT and "_sync_post" not in src and "SYNC_RE" not in src and "DOT SYNC STALE" not in src.replace("FACTORY SYNC post (#1982)", ""), "no sync code in dot_factory"
cn = (HERE / "console_now.py").read_text(encoding="utf-8")
assert "dot_sync" not in cn and "sync_line_of" not in cn, "the console no longer builds a Dot sync line"
print("ok test_dot_status_request")
