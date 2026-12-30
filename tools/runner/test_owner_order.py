"""#1860 fast path for owner orders (label `owner-order`): lane A read-only investigation, lane B owner script, lane C front of the queue.
Run: python3 tools/runner/test_owner_order.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, time; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r; r.FACTORY_MAX = 100   # #3766
import owner_order as O

R, OO = "ready-for-agent", "owner-order"
def I(n, labels, t=None): return {"number": n, "labels": labels, "createdAt": t or f"2026-01-{n:02d}"}
def nums(x): return [i["number"] for i in x]

# --- Lane C: an owner-order issue is picked before express; #5720: only a show stopper (P0) goes first; it takes the next free lane without a batch ---
q = [I(1, [R, "pack", "P0"], "2026-01-01"), I(2, [R, "pack", "express"], "2026-01-02"), I(3, [R, "pack", "P3", OO], "2026-02-01")]
assert nums(sorted(q, key=r.queue_key)) == [1, 3, 2], "show stopper, then owner orders: owner-order before express"
assert nums(r.select(q, 3, 5, history={"game": 0, "infra": 0})) == [1, 3, 2], "the factory cap keeps it in front (and holds none of them)"
assert nums(r.select(q[1:], 1)) == [3], "the one free lane goes to the owner order"
assert sorted(nums(r.select(q[1:] + [I(4, [R, "core", OO], "2026-03-01")], 2, max_core=1))) == [3, 4], "two orders, two free lanes (express waits)"
assert r.queue_order(q)[1] == 3, "the board queue shows it first"
# the order in front of the older orders: oldest owner order first
assert nums(sorted([I(5, [R, "pack", OO], "2026-05-02"), I(6, [R, "pack", OO], "2026-05-01")], key=r.queue_key)) == [6, 5]
# ... and an order that is blocked, running, or labelled manual (lane B) is not started by the runner
assert r.select([I(7, [R, "pack", OO, "manual"])], 3) == [], "lane B (manual) is never started by the runner"
assert nums(r.select([I(8, [R, "pack", OO]), {**I(9, [R, "pack", OO]), "body": "Blocked by: #8"}], 3)) == [8], "an open Blocked by still holds an order"
# not in a batch
import nightly
assert nightly.batchable([{**I(10, [R, "pack", OO, "P3"]), "title": "x"}]) == {}, "an owner order is never put into a batch"

# --- NO usage brake bypass: the governor lane number, the core limit, the pace hold and the stop filter apply to it as to any issue ---
assert r.select([I(11, [R, "pack", OO])], 0) == [], "0 lanes from the governor = nothing starts, owner order included"
assert nums(r.select([I(12, [R, "core", OO]), I(13, [R, "core", OO])], 5, max_core=1)) == [12], "max_core still holds"
assert r.select([I(14, [R, "pack", OO])], 3, hold=lambda labels: OO in labels) == [], "the pace hold still holds it"
assert r.select([I(15, [R, "pack", OO])], 1, express_lanes=2) != [] and not r.glass_ok([OO, R], None), "no extra express lane for an owner order"
act = [I(16, ["in-progress", "pack"]), I(17, ["in-progress", "pack"])]
assert r.select(act + [I(18, [R, "pack", OO])], 2) == [], "lanes full: it waits for the next free lane (no extra lane)"
import pace
assert OO not in pace.URGENT, "the pace brake list is unchanged"

# --- Lane of an order ---
assert O.lane([OO, "review"]) == "A" and O.lane([OO, "manual"]) == "B" and O.lane([OO, "hand"]) == "B" and O.lane([OO, "pack"]) == "C" and O.lane([OO, "core"]) == "C"
assert O.is_order([OO, "pack"]) and not O.is_order(["pack", "express"])

# --- Lane A: read-only. The lane refuses any write: no write tool, no git push/commit, no scripts, gh only reads + comments ---
tools = r.owner_order_tools([OO, "review"], "review")
assert tools == O.LANE_A_TOOLS
for bad in ("Edit", "Write", "NotebookEdit", "Agent", "Bash(git:*)", "Bash(python3:*)", "Bash(node:*)", "Bash(gh:*)", "Bash(bash tools/:*)", "Bash(mkdir:*)", "Bash(npx:*)"):
    assert bad not in tools, bad
assert all(not t.startswith("Bash(git") or t.split("(")[1].split(":")[0] in ("git diff", "git log", "git show", "git status") for t in tools)
for ok in ("Read", "Grep", "Glob", "Bash(gh issue comment:*)", "Bash(git log:*)"):
    assert ok in tools, ok
assert not any(t in ("Bash(gh pr create:*)", "Bash(gh pr merge:*)", "Bash(gh issue create:*)", "Bash(gh issue edit:*)", "Bash(gh issue close:*)", "Bash(gh api:*)") for t in tools), "gh cannot create, edit, close or merge"
assert O.refuses_write("Edit") and O.refuses_write("Write") and O.refuses_write("Bash(git push origin x)") and O.refuses_write("Bash(gh pr create --title x)")
assert O.refuses_write("Bash(python3 -c 'open(1,\"w\")')") and O.refuses_write("Bash(gh issue edit 5 --body x)")
assert not O.refuses_write("Read") and not O.refuses_write("Bash(gh issue comment 5 --body x)") and not O.refuses_write("Bash(git log -3)")
assert r.owner_order_tools([OO, "pack"], "pack") is None and r.owner_order_tools(["review"], "review") is None, "only an owner-order review issue gets the strict list"
p = O.lane_a_prompt(1860, "owner/repo")
assert "change NO files" in p and "open no PR" in p and "--body" in p and "RESULT: DONE" in p and "#1860" in p
assert O.lane_a_prompt(5, "x") != p

# --- Lane B: an owner script, no PR (TEMPLATE.py shape) ---
b = O.lane_b_task(1860)
assert "tools/owner_scripts/TEMPLATE.py" in b and "--check" in b and "no PR" in b.replace("NO PR", "no PR") and "exit 2" in b and "undo" in b and "backup" in b
assert os.path.exists(os.path.join(os.path.dirname(__file__), "..", "owner_scripts", "TEMPLATE.py"))

# --- The inspector triages each order into A, B or C in one message with the ETA and its basis ---
m = O.triage_line(1861, "C", "today ~21:00", "3 ahead, ~4 merges/h, 1 cycle ~2 h")
assert m == "OWNER ORDER #1861 -> lane C (repo code): ETA today ~21:00 (basis: 3 ahead, ~4 merges/h, 1 cycle ~2 h)", m
assert "lane A (read-only investigation)" in O.triage_line(1, "A", "e", "b") and "lane B (owner script)" in O.triage_line(1, "B", "e", "b")
for bad in (("D", "e", "b"), ("C", "", "b"), ("C", "e", "")):
    try: O.triage_line(1, *bad); assert False, bad
    except ValueError: pass
inspector_docs = open(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "agents", "flow-runner.md"), encoding="utf-8").read()
assert "owner-order" in inspector_docs and "eta.py" in inspector_docs.split("owner-order", 1)[1][:1500], "the rule for the inspector is written down"
import eta
assert eta._rank({"labels": [OO, "express"]}) < eta._rank({"labels": ["express"]}) < eta._rank({"labels": ["P0"]}), "ETA counts an owner order ahead of express"

# --- Metric: owner-order to done, from issue open to done ---
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
T0, M = 1_800_000_000, 60
def issue(n, opened_min, closed_min=None, labels=(OO, "pack")):
    d = {"number": n, "createdAt": iso(T0 + opened_min * M), "labels": [{"name": l} for l in labels]}
    if closed_min is not None: d["closedAt"] = iso(T0 + closed_min * M)
    return d
cache = {"open": [issue(1, 0), issue(2, 10, labels=("pack",))], "closed": [issue(3, 0, 30), issue(4, 5, 65), issue(5, 0, 20, labels=("pack",)), issue(6, 0, 90, labels=(OO, "review"))]}
os_ = O.orders(cache)
assert sorted(o["number"] for o in os_) == [1, 3, 4, 6], "only owner-order issues, open and closed"
assert O.done_minutes(os_) == {3: 30, 4: 60, 6: 90}, "open to done in minutes, from the issue's open time"
line = O.metric_line(os_, T0 + 100 * M)
assert line == "OWNER-ORDER: 3 done, median 60 min, max 90 min; 1 open, oldest 100 min", line
assert O.metric_line([], T0) == "OWNER-ORDER: none yet"
assert O.metric_line(O.orders({"closed": [issue(9, 0, 30)]}), T0 + M).startswith("OWNER-ORDER: 1 done, median 30 min, max 30 min; 0 open")
import stats
assert "OWNER-ORDER: 3 done" in stats.report([], now=T0, orders=os_) and "OWNER-ORDER" not in stats.report([], now=T0), "the status output (stats.py) shows it"
assert "OWNER-ORDER: 3 done" in nightly.owner_order_line(cache, T0 + 100 * M), "the nightly retro shows it"

# --- Alarm: an owner order open over 2 h goes to the orchestrator only (#2356), and fires once ---
open_ = O.orders({"open": [issue(1, 0), issue(2, 100), issue(3, 119, labels=(OO, "pack")), issue(4, 0, labels=("pack",))], "closed": []})
assert O.overdue(open_, T0 + 119 * M) == [], "before 2 h nothing is overdue"
assert O.overdue(open_, T0 + 121 * M) == [1] and O.overdue(open_, T0 + 221 * M) == [1, 2]
sent = []; st = {}
def tick(now, orders):
    return O.alarm_tick(orders, now, st, lambda w, t: sent.append((w, t)))
assert tick(T0 + 119 * M, open_) == [] and not sent
assert tick(T0 + 121 * M, open_) == [1]
assert [w for w, _ in sent] == ["orchestrator"] and all("#1" in t and "2 h" in t for _, t in sent), sent
assert tick(T0 + 130 * M, open_) == [] and tick(T0 + 219 * M, open_) == [] and len(sent) == 1, "fires once (order 2 is not yet 2 h old)"
assert tick(T0 + 221 * M, open_) == [2] and len(sent) == 2, "a second order alarms by itself, once"
assert tick(T0 + 900 * M, open_) == [3] and len(sent) == 3, "the third order alarms by itself"
assert tick(T0 + 901 * M, open_) == [] and tick(T0 + 5000 * M, open_) == [] and len(sent) == 3, "and never again"
O.save_state(st, os.path.join(os.environ["RUNNER_RUNS"], "oo.json")); assert O.load_state(os.path.join(os.environ["RUNNER_RUNS"], "oo.json")) == st, "the state survives a restart"
assert O.load_state(os.path.join(os.environ["RUNNER_RUNS"], "none.json")) == {}
# a hc failure is not "sent": it is tried again next time
st3 = {}; fail = [True]; got3 = []
def bad_send(w, t):
    if fail[0]: raise OSError("hc down")
    got3.append(w)
assert O.alarm_tick(open_, T0 + 125 * M, st3, bad_send) == [] and got3 == []
fail[0] = False
assert O.alarm_tick(open_, T0 + 127 * M, st3, bad_send) == [1] and got3 == ["orchestrator"], "the retry reaches the orchestrator once (#2356: never the inspector)"
assert O.alarm_tick(open_, T0 + 128 * M, st3, bad_send) == [] and got3 == ["orchestrator"]

# --- #3237 states: the alarm names the real state and stays silent for a normal wait; ONE batched line per sweep ---
H = 3600; NOW = T0 + 1000 * M
def oi(n, labels=(OO, "pack"), body="", upd=0, closed=None):
    d = issue(n, 0, closed, labels); d["body"] = body; d["updatedAt"] = iso(NOW - upd); return d
def pr(n, upd, merged=False, num=None):
    return {"number": num or 900 + n, "headRefName": f"lane/{n}", "state": "MERGED" if merged else "OPEN", "body": "", "updatedAt": iso(NOW - upd), "mergedAt": iso(NOW - upd) if merged else None}
c3 = {"open": [oi(1, (OO, "pack", "in-progress"), upd=H // 2), oi(2, upd=5 * H), {**oi(3), "title": "Tracker: weekly sweep"}, oi(4, (OO, "pack", "ready-for-human")), oi(10, (OO, "pack", "owner-merge"), upd=5 * H), oi(11, upd=5 * H),
               oi(5, body="Blocked by: #1"), oi(6, body="Blocked by: #2"), oi(7, upd=5 * H), oi(8, upd=5 * H), oi(9, (OO, "pack", "in-progress"), upd=5 * H),
               {**oi(12, (OO, "pack", "P2"), upd=5 * H), "title": "Quest mapping tracker: 22 slices in 4 packets (A my-path, B curriculum, C rewards, D wow quests)"}],
      "closed": [], "prs": [pr(2, H // 2), pr(7, 5 * H), pr(8, 5 * H, merged=True), pr(10, 5 * H)], "game": {"prs": [pr(11, H // 2)]}}
S = O.states(c3, NOW)
assert S == {1: "running", 2: "in review", 3: "tracker", 4: "owner card", 5: "chained behind #1", 6: "chained behind #2", 7: "in review", 8: "merged", 9: "stuck", 10: "owner card", 11: "in review", 12: "tracker"}, S
assert not O.is_tracker({"title": "Fix the trackers page"}) and not O.is_tracker({"title": "Epicenter quest"}), "whole word only"
assert O.reportable(c3, NOW) == {7: "in review", 9: "stuck"}, "only a stale PR and a dead run are reported; 6 waits behind #2 whose PR is moving"
assert O.reportable({**c3, "open": [oi(6, body="Blocked by: #2"), oi(2, upd=5 * H)], "prs": []}, NOW) == {2: "stuck"}, "#4361: an idle head is reported, its tail waits quietly behind it"
# #6574: a live-check wait must survive the merged PR aging out of the cache.
from unittest.mock import patch
future = {"open": [oi(5281, body="Due: 2030-01-01 08:00", upd=5 * H)]}
cached_merge = {**future, "prs": [pr(5281, 5 * H, merged=True)]}
assert O.reportable(cached_merge, NOW) == {}, "cached merged PR with future Due"
with patch.object(r, "find_pr_merged", return_value=True) as merged:
    assert O.reportable(future, NOW) == {}, "merged PR outside the cache with future Due"
    merged.assert_called_once_with(5281)
with patch.object(r, "find_pr_merged", return_value=False):
    assert O.reportable(future, NOW) == {5281: "stuck"}, "future Due alone"
past_due = {**cached_merge, "open": [oi(5281, body="Due: 2000-01-01 08:00", upd=5 * H)]}
assert O.reportable(past_due, NOW) == {5281: "stuck"}, "merged PR with past Due"
assert O.reportable({"open": past_due["open"]}, NOW) == {5281: "stuck"}, "past Due after eviction"
# --- #4361: a planned serial chain of 3 orders (head <- mid <- tail) is a normal wait ---
def chain(head_labels=(OO, "pack"), head_upd=5 * H):
    return {"open": [oi(21, head_labels, upd=head_upd), oi(22, body="Blocked by: #21", upd=5 * H), oi(23, body="Blocked by: #22", upd=5 * H)], "prs": [], "game": {"prs": []}}
assert O.reportable(chain((OO, "pack", "in-progress"), head_upd=H // 2), NOW) == {}, "head running, mid and tail open over 2 h: no alarm"
assert O.reportable(chain(), NOW, allowed=3) == {21: "stuck"}, "head idle over 2 h and lanes allowed: the head only"
assert O.reportable(chain(), NOW, allowed=0) == {}, "governor 0 lanes: no alarm for the chain"
assert O.reportable({"open": [oi(31, upd=5 * H)], "prs": []}, NOW, allowed=0) == {}, "0 lanes: nothing can start, a free order is quiet too"
assert O.reportable({"open": [oi(31, upd=5 * H)], "prs": []}, NOW, allowed=2) == {31: "stuck"}, "the real alarm for an unblocked order over 2 h still fires"
# one batched line per sweep, with the states; silent issues are not marked sent (they alarm later if they get stuck)
sent3 = []; st4 = {}
os3 = O.orders(c3)
assert O.alarm_tick(os3, NOW, st4, lambda w, t: sent3.append(t), states=O.reportable(c3, NOW)) == [7, 9] and len(sent3) == 1, sent3
assert "#7 in review" in sent3[0] and "#9 stuck" in sent3[0] and "#1 " not in sent3[0] and "2 h" in sent3[0], sent3
assert O.alarm_tick(os3, NOW + M, st4, lambda w, t: sent3.append(t), states=O.reportable(c3, NOW)) == [] and len(sent3) == 1, "once"
assert O.alarm_tick(os3, NOW, {}, lambda w, t: sent3.append(t), states={}) == [], "nothing to report = no line"
# the watchdog runs the tick
import watchdog
assert callable(watchdog.owner_order_tick) and '("owner_order_tick", owner_order_tick)' in open(os.path.join(os.path.dirname(__file__), "watchdog.py"), encoding="utf-8").read(), "the watchdog runs the tick as its own step"
# --- the prompts the runner gives: lane A is read-only in the local and the cloud worker, no PR; other lanes unchanged ---
wp = r.worker_prompt(1860, "review", labels=[OO, "review"]); cp = r.remote_worker_prompt(1860, "review", labels=[OO, "review"])
for t in (wp, cp): assert O.LANE_A_MARK in t and "OWNER ORDER, lane A" in t and "change NO files" in t and "open no PR" in t, t[-300:]
assert "file.py pr" not in cp and "gh pr create" not in cp and "lane/1860" not in cp, "the cloud lane A worker has no branch and no PR"
assert "OWNER ORDER" not in r.worker_prompt(1860, "review") and "tools/file.py pr " in r.remote_worker_prompt(1860, "pack", labels=[OO, "pack"]), "lane C builds and opens a PR as before"
REST = f"gh api repos/{r.REPO}/issues/1860/comments -f body="
assert REST + "'<text>'" in cp and "`RESULT: DONE`" in cp and "gh issue comment" not in cp, "#5134: the cloud lane A worker posts over REST"
assert O.RUN_TOKENS in cp and "two plain lines" in cp and "The very last line" in wp
# both prompts carry the lane A mark at their head (the guard hook keys on it), also behind the runner's start prefixes
assert O.is_lane_a_task(wp) and O.is_lane_a_task(cp) and O.is_lane_a_task(r.gitid.prompt_prefix() + r.remote.sibling_line("a/b", "../x", "/c") + cp)
assert not O.is_lane_a_task(r.worker_prompt(1860, "pack", labels=[OO, "pack"])) and not O.is_lane_a_task(r.remote_worker_prompt(1860, "review"))
assert not O.is_lane_a_task("Fix round for #1860. " + "x" * 900 + O.LANE_A_MARK), "a review quoting the mark deep in a fix-round task does not lock that session"
# the local claude command line of lane A: only Read/Grep/Glob/Bash exist, the write tools are denied (not just left off --allowedTools)
assert r.lane_a_cli(O.LANE_A_TOOLS) == O.LANE_A_CLI and r.lane_a_cli(r.WORKER_TOOLS) == [] and r.lane_a_cli(r.REVIEW_LANE_TOOLS) == []
assert O.LANE_A_CLI[O.LANE_A_CLI.index("--tools") + 1] == "Read,Grep,Glob,Bash" and all(t in O.LANE_A_CLI for t in ("Edit", "Write", "NotebookEdit", "Agent"))
_src = open(os.path.join(os.path.dirname(__file__), "runner.py"), encoding="utf-8").read()
assert _src.count('"--disallowedTools", *DENY_TOOLS, *lane_a_cli(tools), "--allowedTools", *tools') == 2, "both local launch paths (hidden and herdr) pass the lane A flags"

# --- Tested: the lane refuses any write, through the real repo hook (.claude/hooks/guard.py) as Claude Code runs it ---
import json, subprocess
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GUARD = os.path.join(ROOT, ".claude", "hooks", "guard.py")
env = dict(os.environ, LANE_A_MARKS=tempfile.mkdtemp(prefix="lane-a-"))
def hook(d):
    p = subprocess.run([sys.executable, GUARD], input=json.dumps(d), capture_output=True, text=True, env=env, cwd=ROOT, timeout=30)
    return p.returncode, p.stderr
def pre(session, tool, inp): return hook({"hook_event_name": "PreToolUse", "session_id": session, "tool_name": tool, "tool_input": inp})
settings = json.load(open(os.path.join(ROOT, ".claude", "settings.json"), encoding="utf-8"))["hooks"]
m = settings["PreToolUse"][0]["matcher"].split("|")
assert all(t in m for t in ("Bash", "Edit", "Write", "NotebookEdit", "Agent")) and "guard.py" in settings["PreToolUse"][0]["hooks"][0]["command"], "the guard sees the write tools"
assert "guard.py" in settings["UserPromptSubmit"][0]["hooks"][0]["command"], "the guard sees the task (to mark a lane A session)"
WRITES = [("Write", {"file_path": "x.txt", "content": "x"}), ("Edit", {"file_path": "x.txt", "old_string": "a", "new_string": "b"}),
          ("NotebookEdit", {"notebook_path": "x.ipynb"}), ("Agent", {"prompt": "x"}),
          ("Bash", {"command": "git push origin lane/1860"}), ("Bash", {"command": "git commit -am x"}), ("Bash", {"command": "echo x > f.txt"}),
          ("Bash", {"command": "python3 -c 'open(\"f\",\"w\")'"}), ("Bash", {"command": "gh pr create --title x"}), ("Bash", {"command": "gh issue edit 5 --body x"})]
READS = [("Read", {"file_path": "CLAUDE.md"}), ("Bash", {"command": "git log -3"}), ("Bash", {"command": "gh issue view 1860"}),
         ("Bash", {"command": f"gh issue comment 1860 --repo {r.REPO} --body 'findings: the queue is fine'"})]
# #5924: lane A comments on its own order only
own = ("a/b", 1860)
assert not O.refuses_write("Bash(gh issue comment 1860 --repo a/b --body x)", own)
assert O.refuses_write("Bash(gh issue comment 5 --repo a/b --body x)", own) and O.refuses_write("Bash(gh issue comment 1860 --repo other/repo --body x)", own)
# a normal session (no mark): the guard lets writes through as before
for tool, inp in WRITES[:3] + [("Bash", {"command": "git push origin lane/1860"})]: assert pre("normal-1", tool, inp)[0] == 0, (tool, inp)
assert hook({"hook_event_name": "UserPromptSubmit", "session_id": "normal-1", "prompt": "Fix round. " + "x" * 900 + O.LANE_A_MARK})[0] == 0
assert pre("normal-1", "Write", WRITES[0][1])[0] == 0, "a quoted mark deep in a task does not lock the session"
# the lane A session: its task (the runner's real prompt) marks it, then every write is blocked with exit 2, reads and the comment pass
assert hook({"hook_event_name": "UserPromptSubmit", "session_id": "laneA-1", "prompt": r.gitid.prompt_prefix() + cp})[0] == 0
for tool, inp in WRITES:
    rc, err = pre("laneA-1", tool, inp); assert rc == 2 and "lane A" in err, (tool, inp, rc, err)
for tool, inp in READS:
    rc, err = pre("laneA-1", tool, inp); assert rc == 0, (tool, inp, rc, err)
# #4493: lane A is read-only for every way of writing, not only the common ones (a quote split, a wrapper, a substitution, another interpreter, a git or gh write)
MORE_WRITES = ["git pull", "git switch x", "git restore f", "git revert HEAD", "git clean -fd", "git config user.name x", "git update-ref refs/heads/x HEAD", "git worktree add ../x",
               "git fetch", "git remote add x y", "git diff --output=f", "git -C . commit -m x", "perl -e 'unlink 1'", "perl -pi -e s/a/b/ f", "ruby -e 1", "awk 'BEGIN{system(\"x\")}'",
               "dd if=/dev/zero of=f", "ln -s a b", "install a b", "truncate -s0 f", "patch -p1 < x", "find . -delete", "sed --in-place s/a/b/ f", "sed -ni 1p f", "r''m f", "\\rm f",
               "gh pr update-branch 5", "gh pr lock 5", "gh pr reopen 5", "gh issue pin 5", "gh secret set X", "gh gist create f", "gh cache delete x", "gh auth login", "gh alias set a b",
               "gh extension install x", "gh -R a/b pr close 5", "pwsh -c x", "unzip a.zip", "tar xf a.tar", "rsync a b", "zsh -c x", "eval ls", "timeout 5 ls", "nice ls", "xargs ls",
               "ls $(pwd)", "cat `pwd`", "cat <(ls)", "source x.sh", "make", "pytest", "pip install x"]
MORE_READS = ["git log -3 --oneline", "git diff main", "git show HEAD", "git status", "git --no-pager log", "git -C . log -1", "git blame f", "git grep x", "git ls-files", "git rev-parse HEAD",
              "gh issue view 5", "gh -R a/b issue view 5", "gh --repo a/b pr view 5 --json files", "gh pr diff 5", "gh pr checks 5", "gh issue list --label x", "ls -la", "cat CLAUDE.md", "grep -rn x tools",
              "find . -name '*.py'", "head -5 f", "wc -l f", "sed -n 1,5p f", "python3 tools/runner/view.py issue 5", "gh issue comment 1860 --repo a/b --body 'RESULT: DONE'"]
bad = [c for c in MORE_WRITES if not O.refuses_write(f"Bash({c})")]; assert not bad, ("lane A must refuse", bad)
bad = [c for c in MORE_READS if O.refuses_write(f"Bash({c})")]; assert not bad, ("lane A must allow", bad)
for c in MORE_WRITES[:6]:
    rc, err = pre("laneA-1", "Bash", {"command": c}); assert rc == 2 and "do not look for another way" in err and "RESULT: STUCK" in err, (c, rc, err)
assert pre("laneA-1", "Bash", {"command": "git push origin main"})[0] == 2 and pre("normal-1", "Bash", {"command": "git push origin main"})[0] == 2, "the #800 guard still holds"
# --- #5134: a cloud lane A worker can post its report: ONE REST write, a new comment on the order's own issue ---
OWN = r.REPO
API = f"repos/{OWN}/issues/1860/comments"
assert hook({"hook_event_name": "UserPromptSubmit", "session_id": "laneA-2", "prompt": r.gitid.prompt_prefix() + cp})[0] == 0
def run(c, tool="Bash", session="laneA-2"): return pre(session, tool, {"command": c})
def passes(cmds):
    bad = [(c, err) for c in cmds for rc, err in [run(c)] if rc != 0]; assert not bad, ("lane A must allow", bad)
def refused(cmds, tool="Bash", session="laneA-2"):
    bad = [c for c in cmds if run(c, tool, session)[0] != 2]; assert not bad, ("lane A must refuse", bad)
passes([f"gh api {API} -f body='findings: fine'", f"gh api /{API} --raw-field body='RESULT: DONE'", f'gh api -X POST {API} -f body="done"',
        f"gh api --method=POST {API} -f body='x' --silent", f"gh api {API} \\\n  -f body='x' --jq .html_url", f"gh api {API} -f body='two\nlines'"])
# the quoted text of a report may hold what a shell would act on outside quotes
TEXT = "`node` x; a | b > c $HOME $(rm f) and install"
for head in (f"gh api {API} -f body=", f"gh issue comment 1860 --repo {OWN} --body "):
    passes([head + "'" + TEXT + "'", head + "'it'\\''s `node`'", head + '"a \\`node\\` \\$x; b | c > d, costs 5$ node"'])
    # a second command, or a substitution the shell would run
    refused([head + "'x'; rm f", head + "'x' && rm f", head + "'x' | sh", head + "'x' > f", head + "'x'\nrm f", head + "x #'\nrm f", head + '"`rm f`"', head + '"$(rm f)"',
             head + '"$HOME"', head + '"${x}"', head + "$(rm f)", head + "`rm f`", head + "$'x'", head + "'x' <(ls)", head + "*", head + "'x", head + "'x' <<E\ny\nE"])
    refused([head + "'a; b'"], tool="PowerShell")
# another issue, repo, endpoint or method, --input, a body from a file
refused([f"gh api repos/{OWN}/issues/1861/comments -f body='x'", "gh api repos/a/b/issues/1860/comments -f body='x'", f"gh api repos/{OWN}/issues/1860 -f body='x'",
         f"gh api repos/{OWN}/issues -f title='x'", f"gh api repos/{OWN}/issues/comments/5 -f body='x'", f"gh api repos/{OWN}/pulls/1860/comments -f body='x'",
         f"gh api {API}/../../1861/comments -f body='x'", "gh api graphql -f query='mutation{x}'", f"gh api -X PATCH {API} -f body='x'", f"gh api -X DELETE {API}",
         f"gh api -X PUT {API} -f body='x'", f"gh api -X GET {API} -f body='x'", f"gh api -X POST -X DELETE {API} -f body='x'", f"gh api {API} --input f.json",
         f"gh api {API} -F body=@f", f"gh api {API} -F body='x'", f"gh api {API} --field body=@f", f"gh api {API} -f body=@f", f"gh api {API} -f body='x' --input f",
         f"gh api {API} -f body='x' -f title='y'", f"gh api {API} -f body='x' -H 'X: y'", f"gh api {API} -f body='x' --hostname other.example",
         f"GH_HOST=other.example gh api {API} -f body='x'", "gh issue comment 1860 --body-file f", "gh issue comment 1860 -F f", "gh issue comment 1860 --delete-last"])
# a plain GET of an issue or its comments in this repo
passes([f"gh api repos/{OWN}/issues/5", f"gh api repos/{OWN}/issues/5/comments", f"gh api '{API}?per_page=100&page=2'", f"gh api {API} --paginate --jq '.[] | .body'",
        f"gh api -X GET repos/{OWN}/issues/5"])
refused(["gh api repos/a/b/issues/5", f"gh api repos/{OWN}/pulls/5", f"gh api repos/{OWN}/issues/5/labels", f"gh api repos/{OWN}/contents/x", f"gh api repos/{OWN}/issues/5 > f",
         f"gh api repos/{OWN}/issues/5 | sh", f"gh api repos/{OWN}/issues/5; rm f", f"gh api -X DELETE repos/{OWN}/issues/5"])
# the lists above (#1860, #4493) stay refused in a session that knows its own issue
for tool, inp in WRITES: assert pre("laneA-2", tool, inp)[0] == 2, (tool, inp)
refused(MORE_WRITES)
# #5889: the token count the stop hook asks for: exactly the plain call, nothing joined or added
RT = "python3 tools/runner/run_tokens.py"
passes([RT, RT + "\n"])
refused([RT + " x.jsonl", RT + " --codex f", RT + "; rm f", RT + " && ls", RT + " | sh", RT + " > f", RT + " 2>&1", RT + "\nrm f", "cd . && " + RT, "X=1 " + RT,
         RT + " $(rm f)", "timeout 5 " + RT, "python3 -c 1 tools/runner/run_tokens.py", "python3 ./tools/runner/run_tokens.py", "python3 tools/runner/run_tokens.py.bak"])
assert f"Bash({RT})" in O.LANE_A_TOOLS, "the local lane A allow list has the same plain call"
# #5889: joined reads are refused, so both review orders say: each prescribed read as its own command
for t in (wp, cp): assert "each prescribed read as its own command, one per call" in t, t[-600:]
# #5290: a command on a new line does not ride on the view.py read
refused(["python3 tools/runner/view.py issue 5\nrm f", "python3 tools/runner/view.py issue 5\r\nrm f", "python3 tools/runner/view.py issue 5 \nls"])
passes(["python3 tools/runner/view.py issue 5", "python3 tools/runner/view.py issue 5\n"])
# a session whose task names no issue (groom) has no REST write and no REST read
assert hook({"hook_event_name": "UserPromptSubmit", "session_id": "laneA-3", "prompt": O.LANE_A_MARK + "\ngroom the backlog"})[0] == 0
refused([f"gh api {API} -f body='x'", f"gh api repos/{OWN}/issues/5"], session="laneA-3")
# the guard message names the REST command of this order
rc, err = run("rm f"); assert rc == 2 and f"gh api {API} -f body='<text>'" in err, err
# the cloud lane A start does not ask for git config; every other cloud start still does
seen = []
def fake(cmd, *a, **k): seen.append(cmd); return 0, ""
_take, r.remote.starts.take = r.remote.starts.take, lambda *a, **k: None
for task in (cp, "You are a worker."): assert r.remote.launch(1860, task, ".", run=fake)["ok"]
r.remote.starts.take = _take
tasks = [c[-1] for c in seen if "--bg" in c]
assert "git config" not in tasks[0] and O.is_lane_a_task(tasks[0]) and "git config user.email" in tasks[1], tasks
# #5369: an open PR with a merge-OK card asked for its current head is a normal wait; a new head with no card alarms as before
def _cache(head): return {"open": [{"number": 5316, "labels": [OO], "createdAt": "2026-12-23T00:00:00Z", "body": ""}],
                          "prs": [{"number": 5337, "state": "OPEN", "headRefName": "lane/5316", "headRefOid": head, "updatedAt": "2026-12-23T00:00:00Z", "body": ""}]}
NOW = O._iso("2026-12-23T12:00:00Z")
asked = lambda pr, head: (pr, head) == (5337, "a" * 40)
assert O.reportable(_cache("a" * 40), NOW, asked=asked) == {}, "waits on the asked card"
assert O.reportable(_cache("b" * 40), NOW, asked=asked) == {5316: "in review"}
# the watchdog tick passes the card record
import watchdog as W, ghcache, merge_ok
sent5369, W._send_to = [], lambda w, t: sent5369.append(t)
_view = ghcache.view; _load, _rec, _al = ghcache.load, merge_ok.recorded, W._allowed_or_none
ghcache.load = ghcache.view = lambda *a, **k: _cache("a" * 40); merge_ok.recorded = lambda pr, head, cs=None: asked(pr, head); W._allowed_or_none = lambda: 2
W.owner_order_tick(); assert sent5369 == [], sent5369
ghcache.load = ghcache.view = lambda *a, **k: _cache("b" * 40); W.owner_order_tick(); assert len(sent5369) == 1 and "#5316 in review" in sent5369[0], sent5369
ghcache.load, merge_ok.recorded, W._allowed_or_none = _load, _rec, _al; ghcache.view = _view
print("test_owner_order: OK")
