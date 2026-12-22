# #5038 Slack-bridge alarms with no inspector step now go into the 3 h dot alarm digest (#2885), not a wake. python tools/runner/test_wake_5038.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import dot_noise as N, slack_bridge as B

def bridge():
    out, clk = [], [100000.0]
    br = B.Bridge("UOWNER", lambda role, t: (out.append((role, t)), 0)[1], lambda x: None, clock=lambda: clk[0])
    br.outlog = lambda l: None
    return br, out, clk

HELD = ("SLACK DROP: an instant post to dot was dropped by the outgoing filter (rule: name); the text is not shown.",
        "SLACK TOPIC POST FAILED (#2445): topic news: not_in_channel. Check the bot sees the channel (groups:read).",
        "SLACK QUEUE ALARM (#2641): send queue is full (50); a post was refused and is retried by its sender.",
        "SLACK instant post to the dot REFUSED (instant-not-configured); nothing was posted, see .runs/slack_flags.log",
        "DOT APPROVAL DOES NOT COUNT for question q-1: the answer came too late (expired after 30 min). The owner is asked again.",
        "DOT APPROVAL DOES NOT COUNT for question q-2: the answer is not a plain yes (a condition, a question or other words). The owner is asked again.",
        "DOT APPROVAL DOES NOT COUNT for question q-3: the owner's console answer is not a plain yes. The approval is closed.")
br, out, clk = bridge()
for t in HELD: assert br.send("inspector", t) == 0
assert out == [], f"no immediate inspector wake: {out}"
clk[0] += 60; assert br.noise.alarm_digest_due(stale=br.alarm_stale) == ""
clk[0] += N.BATCH_S; d = br.noise.alarm_digest_due(stale=br.alarm_stale)
assert d.startswith(f"DOT ALARM DIGEST ({len(HELD)},") and all(t[:60] in d for t in HELD), d
assert br.noise.alarm_digest_due() == "", "one digest only"
# the real flush path sends that one digest as one inspector line
br, out, clk = bridge()
for t in HELD: br.send("inspector", t)
clk[0] += N.BATCH_S; br.flush()
assert len(out) == 1 and out[0][0] == "inspector" and out[0][1].startswith("DOT ALARM DIGEST"), out
print("ok #5038.1 the five bridge alarms are held for the digest, one digest line after the batch time")

URGENT = ("SLACK: an allow-listed private channel is NOT private in Slack; name and play data stay blocked there. Make it private (owner to-do).",
          "SOS: lane stuck",
          "SLACK-OWNER-TEXT: yes merge it",
          "QUESTION: merge PR 12?",
          "DOT APPROVAL COUNTS for question q-9")
br, out, clk = bridge()
for t in URGENT: br.send("inspector", t)
assert [t for _, t in out] == list(URGENT) or all(any(u in t for _, t in out) for u in URGENT), out
assert not (br.noise.st.get("alarm_hold") or {}).get("items"), "nothing urgent is held"
print("ok #5038.2 privacy, SOS, owner answers and questions still wake at once")
