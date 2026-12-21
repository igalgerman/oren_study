#!/usr/bin/env python3
"""#3370 unused Slack parts are gone: only the `inspector` topic is allowed (the Dot and owner channels are mapped by id), no digest, no pinned questions view,
no question threads, no slack_e2e (slack_accept stays), ONE short doc, no caller of a removed topic, and the ask escalation goes to the owner channel.
Fakes only. Run: python3 tools/runner/test_slack_cleanup_3370.py"""
import os, re, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-clean-")
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_threads as T, slack_fakes as E, ask_registry as AR

REMOVED = ("orchestrator", "merges", "alarms", "reports", "todo", "questions", "3repos", "slack-io", "game", "usage-governor", "infra")      # news is the owner channel, not a topic channel

# 1 the allow-list keeps only a topic with a caller
assert B.ALLOWED_TOPICS == ("inspector",), B.ALLOWED_TOPICS
for gone in ("Digest", "PinnedView", "Gone", "DIGEST_TOPICS", "DIGEST_GAP_S", "DAILY_CAP"): assert not hasattr(B, gone), f"{gone} is removed"
for gone in ("update_view",): assert not hasattr(B.Bridge, gone), f"Bridge.{gone} is removed"
assert not hasattr(T, "QuestionThreads"), "the question threads are removed"
for t in REMOVED:
    try: B.Topics(type("A", (), {"list": lambda s: [], "create": lambda s, n: "C1"})()).ensure(t); raise SystemExit(f"{t} must not be a topic")
    except ValueError: pass
a = T.allow(); assert set(a["post"]) == {"factory-to-dot", "factory-from-dot", "factory-inspector"} and set(a["read"]) == {"factory-to-dot", "factory-from-dot"}, "slack_allow.json lists only used channels"

# 2 the files are gone, slack_accept stays
for f in ("tools/runner/slack_e2e.py", "tools/runner/test_slack_e2e.py", "docs/agents/slack-map.md", "reports/slack-e2e.md", "tools/runner/slack_private_notice.py"):
    assert not (ROOT / f).exists(), f"{f} is removed"
assert (HERE / "slack_accept.py").is_file() and (HERE / "test_slack_accept.py").is_file(), "slack_accept.py stays"
assert not any(re.search(r"^\s*(?:import|from)\b.*slack_e2e", p.read_text(encoding="utf-8"), re.M) for p in HERE.glob("*.py")), "nothing imports slack_e2e (the shared fakes are slack_fakes.py)"

# 3 code search: no caller of a removed topic (CLI text, queue items, ensure/send of its name)
rx = [re.compile(r"--topic[ =]" + t + r"\b") for t in REMOVED] + [re.compile(r"[\"']topic[\"']\s*:\s*[\"']" + t + r"[\"']") for t in REMOVED] + [re.compile(r"ensure\(\s*[\"']" + t + r"[\"']") for t in REMOVED] + [re.compile(r"\.send\(\s*[\"']questions[\"']")]      # (send("orchestrator", ...) is an hc role message, not a Slack topic)
bad = []
for p in sorted((ROOT / "tools").rglob("*.py")):
    if p.name.startswith("test_") or "node_modules" in p.parts or ".runs" in p.parts: continue
    for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if any(r.search(l) for r in rx): bad.append(f"{p.relative_to(ROOT)}:{i}")
assert not bad, f"callers of a removed topic: {bad}"

# 4 the ask escalation goes to the owner channel, never to a `questions` channel
clk = E.Clk(); br, hc, slack, flags = E.wired(clk); br.owner_channel = "COWN"
t0 = clk.t; aid = AR.new(home=br.home, now=t0, aid="dq-aaaaaa"); d = AR.load(br.home); d["asks"][aid]["sent"] = AR.MAX_REMINDERS; AR.save(d, br.home)
clk.t = t0 + 4 * AR.DEFAULT_TIMEOUT_S; br.flush()
own = [p for p in slack.posts if p[0] == "COWN"]
assert len(own) == 1 and f"<@{E.OWNER}> " in own[0][1] and "dq-aaaaaa" in own[0][1] and "no content" in own[0][1], f"the escalation note is in the owner channel: {slack.posts}"
assert not [p for p in slack.posts if "questions" in str(p[0]).lower()], "nothing goes to a questions channel"
assert AR.load(br.home)["asks"][aid]["state"] == "escalated", "the ask is escalated once"
br.flush(); assert len([p for p in slack.posts if p[0] == "COWN"]) == 1, "once"
# without an owner channel the note is not posted anywhere else (flag + one line to the inspector)
clk2 = E.Clk(); br2, hc2, slack2, flags2 = E.wired(clk2); br2.owner_channel = ""
t1 = clk2.t; AR.new(home=br2.home, now=t1, aid="dq-bbbbbb"); d = AR.load(br2.home); d["asks"]["dq-bbbbbb"]["sent"] = AR.MAX_REMINDERS; AR.save(d, br2.home)
clk2.t = t1 + 4 * AR.DEFAULT_TIMEOUT_S; br2.flush()
assert not [p for p in slack2.posts if "dq-bbbbbb" in p[1]] and "out:owner-channel-missing" in flags2, "no owner channel: flagged, not posted elsewhere"

# 5 ONE current-state doc of at most 80 lines
doc = (ROOT / "docs/agents/slack-bridge.md").read_text(encoding="utf-8")
assert len(doc.splitlines()) <= 80, f"the Slack doc has {len(doc.splitlines())} lines"
for w in ("## Channels", "## Formats in use", "## Alarms", "## Owner-only rules", "factory-owner", "factory-to-dot", "factory-from-dot", "factory-inspector", "dot-protocol.md"): assert w in doc, f"the doc covers {w}"
assert "FACTORY SYNC" not in doc.replace("the 30-minute FACTORY SYNC post", "").replace("FACTORY SYNC post", ""), "the doc does not describe a sync"
print("ok test_slack_cleanup_3370")
