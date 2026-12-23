"""#5270 (owner order 22 Dec): no report, digest or alarm goes to Slack; Slack is only for talking with the Dot (its questions and our answers, the approval requests; no task thread and no FACTORY TASK).
Fails when a Slack send is added. Fakes only. Run: python3 tools/runner/test_no_slack_reports.py"""
import os, re, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5270-")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO, slack_fakes as E

# ---- 1 every place that sends to Slack is listed here with its count. A new one fails: Slack is only for talking with the Dot (#5270). ----
SEND = re.compile(r"\bqueue_as\(|\bqueue_wait\(|chat\.postMessage|\bmsgs\.post\(|\bslack_post\b|\b(?:br|self|self\.br|slack)\.(?:post|reply)\(|\b_realtime\(|\b(?:br|self|self\.br)\.owner_route\(|slack_io\.py[\"')]*,\s*[\"'](?:post|dm|reply|answer|dot|report)\b")
ALLOWED = {      # file under tools/ -> send sites. Raise a number only for a send that answers or asks the Dot, or asks for an approval.
    "runner/slack_bridge.py": 11,      # replies to the Dot and the owner, the queue of posts, t2 approval, the owner route (#3767: dm, owner-ask, "what is open")
    "runner/slack_io.py": 21,          # the CLI and outbox: reply, answer, the dot request, owner question
    "runner/slack_threads.py": 1,      # the inspector's request to the Dot
    "runner/dot_approve.py": 5,        # approval requests and their outcome (the outcome goes the owner route, #3767)
    "runner/dot_factory.py": 1,        # Dot task threads (ack repost)
    "runner/dot_inbox.py": 1,          # the reply in the channel an idea came in
    "runner/dot_do.py": 1,             # the reply to a Dot DO
    "runner/dot_protocol.py": 1,       # ETA / nudge on a Dot request
    "runner/dot_request.py": 1,        # approval registration
    "runner/roy_push.py": 5,           # owner approval cards (#5270: not reports, unchanged until the owner confirms)
    "runner/console_mirror.py": 1,     # the owner's console tap on an approval card
    "runner/slack_cutover.py": 1,      # the owner-run channel switch check
}
found = {}
for f in sorted((ROOT / "tools").rglob("*.py")):
    if f.name.startswith("test_") or f.name in ("slack_fakes.py", "slack_accept.py") or ".runs" in f.parts: continue
    n = len(SEND.findall(f.read_text(encoding="utf-8")))
    if n: found[f.relative_to(ROOT / "tools").as_posix()] = n
assert found == ALLOWED, "Slack send sites changed (#5270: no report, digest or alarm to Slack): " + str({k: (ALLOWED.get(k, 0), found.get(k, 0)) for k in set(found) | set(ALLOWED) if found.get(k) != ALLOWED.get(k)})

# ---- 2 the bridge refuses a report or news item, whoever queued it, and posts nothing ----
slack, hc = E.FakeSlack(), []
conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, "CTODOT01", "CFROMDOT1", "COWNER01")
br = IO.make_bridge(conf, send=lambda r, t: hc.append((r, t)) or 0, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="home-5270-"))
for item in ({"op": "report", "id": "r1", "text": "done"}, {"op": "status", "topic": "news", "text": "PR merged"}, {"op": "status", "topic": "news", "text": "SOS", "urgent": True},
             {"op": "post", "topic": "news", "text": "daily digest"}):
    assert br.outbox({**item, "by": "inspector"}) == "refused", item
br.flush()
assert slack.posts == [], slack.posts
for argv in (["report", "--id", "r1", "--text", "x", "--as", "inspector"], ["post", "--topic", "news", "--text", "x", "--as", "inspector"]):
    try: rc = IO.main(argv)
    except SystemExit as e: rc = e.code
    assert rc == 2, (argv, rc)
assert IO._outbox() == [], "nothing was queued"

# ---- 3 nothing is started toward the Dot: no task thread, no FACTORY TASK / CONFIRM / ACTION ----
assert br.factory is not None and br.tasks is not None and br.dot is not None
for item in ({"op": "dot_task", "number": 7, "labels": ["for-dot"], "title": "research X"}, {"op": "factory_task", "kind": "check", "text": "is the page up", "requester": "inspector"},
             {"op": "instant", "topic": "dot", "text": "FACTORY TASK dt-abc123 check x"}, {"op": "post", "topic": "dot", "text": "(1/2) FACTORY CONFIRM oq-1 ok?"}, {"op": "dot", "text": "FACTORY ACTION act-1 re-run"}):
    assert br.outbox({**item, "by": "inspector"}) == "refused", item
br.flush()
assert slack.posts == [] and not br.factory.t, slack.posts
for argv in (["task", "--number", "7", "--title", "x", "--as", "inspector"], ["factory", "check", "--text", "x", "--as", "inspector"]):
    try: rc = IO.main(argv)
    except SystemExit as e: rc = e.code
    assert rc == 2, (argv, rc)
assert IO._outbox() == [] and not hasattr(br.factory, "create") and not hasattr(br.tasks, "open_task") and not hasattr(br.dot, "alarm_dot")

# ---- 4 no role rule or task text asks for a report through Slack ----
BAD = re.compile(r"(?i)via the Dot route|by the Dot route|slack_io\.py report|slack_io\.py post --topic news|Slack ?\+ ?Dot|Slack/Dot|morning digest")
texts = [ROOT / "FLOW.md", ROOT / "CLAUDE.md", *sorted((ROOT / "docs" / "roles").glob("*.md")), *sorted((ROOT / "docs" / "agents").glob("*.md")), *sorted(HERE.glob("*.py")), *sorted((ROOT / ".claude").rglob("*.md"))]
hits = [f"{f.relative_to(ROOT)}: {m.group(0)}" for f in texts if not f.name.startswith("test_") for m in [BAD.search(f.read_text(encoding="utf-8"))] if m]
assert not hits, "a role rule or code still says a report goes to Slack: " + "; ".join(hits)
print("ok no_slack_reports")
