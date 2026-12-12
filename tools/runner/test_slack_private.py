"""#2425 name and play data pass on a verified private channel on the allow-list; secrets never; public/unlisted/not-really-private channels drop them with a flag.
Synthetic text, dummy kid name only. Run: python3 tools/runner/test_slack_private.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B

KID = "דמיון"; NAMES = [KID]; TO, FROM, OWN, PUB = "G0TODOT01", "C0FROMDOT1", "G0OWNER001", "C0PUBLIC01"
PRIV = {TO, OWN}      # what Slack says is private (conversations.info)

class Rec:
    def __init__(s): s.sent, s.posted, s.flags = [], [], []
    def send(s, r, t): s.sent.append((r, t)); return 0
    def post(s, ch, t): s.posted.append((ch, t)); return "1.1"
    def flag(s, w): s.flags.append(w)

def mk(listed=("factory-to-dot",), priv=PRIV):
    r = Rec(); br = B.Bridge("U0OWNER01", send=r.send, flag=r.flag, names=NAMES, post=r.post, clock=lambda: 1000.0)
    br.dot_channel, br.dot_from_channel, br.owner_channel = TO, FROM, OWN
    br.chan_names = {"factory-to-dot": TO, "factory-from-dot": FROM, "factory-owner": OWN}
    br.private_channels = tuple(listed); br.is_private = lambda ch: ch in priv
    return br, r

DATA = f"report: {KID} played ~/.oren/play/log.jsonl today"
SECRET = "token: abcdef1234567890xyz"

# scan: private only relaxes name/play data, never a secret
assert B.scan(DATA, NAMES) and B.scan(DATA, NAMES, private=True) is None
assert B.scan(SECRET, NAMES, private=True) == "secret"

# allow-listed + really private: data passes, secret dropped
br, r = mk(); assert br._realtime("dot", DATA) in ("posted", "queued") and r.posted and not r.flags, "name/play data on the private allow-listed channel"
br, r = mk(); assert br._realtime("dot", SECRET) == "dropped" and r.flags == ["out:secret"] and not r.posted, "secret dropped on a private channel"

# default (no list) = fail closed
br, r = mk(listed=()); assert br._realtime("dot", DATA) == "dropped" and r.flags == ["out:name"] and not r.posted

# allow-listed but the channel is public in Slack: dropped with a flag, alarm once
br, r = mk(priv=set()); assert br._realtime("dot", DATA) == "dropped" and "out:name" in r.flags and not r.posted
assert br._realtime("dot", DATA + " again") == "dropped"
assert len([s for s in r.sent if "NOT private" in s[1]]) == 1, "one alarm per channel"

# one config line adds another private channel (by name or id); an unlisted channel drops data
br, r = mk(listed=("factory-to-dot",)); assert br._realtime("dot", DATA) != "dropped", "listed by name"
br, r = mk(listed=(TO,)); assert br._realtime("dot", DATA) != "dropped", "listed by id"
br, r = mk(listed=("factory-owner",)); assert br._realtime("dot", DATA) == "dropped", "#3767 only the dot channel carries owner messages: listing the owner channel does not make the dot channel private"
br, r = mk(listed=("factory-owner",)); assert br._dest("owner-ask") == "" and br._dest("news", "<@U0OWNER01> ") == "", "#3767 owner-ask and news have no channel of their own any more"

# the public topic channels never get data
br, r = mk(listed=("factory-to-dot", "factory-from-dot", "factory-owner")); assert br._realtime("inspector", DATA) == "dropped", "a topic (public) channel"

# config file: no file = owner-confirmed default; a file is the whole list
# #2440 outbox op `report`: private dot channel only, numbered parts read back, one notice + one receipt per report, a secret part blocked
def mkr(priv=PRIV):
    br, r = mk(priv=priv); br.history = lambda ch, limit=200: [{"text": t} for c, t in r.posted if c == ch]; br.api_topics = object(); return br, r
doc = f"dummy-delivery-1 first line {KID}\n" + "\n".join(f"line {i} " + "word " * 30 for i in range(30))
br, r = mkr()
assert br.outbox({"op": "report", "id": "dummy-delivery-1", "text": doc, "by": "inspector"}) == "delivered", "report delivered on the private channel"
assert all(c == TO for c, _ in r.posted) and sum("RECEIPT" in t for _, t in r.posted) == 1 and sum("READY" in t for _, t in r.posted) == 1 and any("part 1 of" in t and KID in t for _, t in r.posted), "private channel only; kid data passes there"
n = len(r.posted); assert br.outbox({"op": "report", "id": "dummy-delivery-1", "text": doc, "by": "inspector"}) == "already" and len(r.posted) == n, "second send posts nothing"
br, r = mkr(priv=set())      # the channel is not private right now
assert br.outbox({"op": "report", "id": "dummy-delivery-2", "text": doc, "by": "inspector"}) == "refused" and not [x for x in r.posted if "REPORT" in x[1]], "not private: refused, nothing posted"
br, r = mkr()
assert br.outbox({"op": "report", "id": "dummy-delivery-3", "text": "first\n" + SECRET, "by": "inspector"}) == "incomplete" and any("BLOCKED: secret" in t for _, t in r.posted) and not any("RECEIPT" in t for _, t in r.posted) and not any("abcdef1234567890xyz" in t for _, t in r.posted), "secret part blocked, listed, no receipt"

d = Path(tempfile.mkdtemp())
assert B.read_private_channels(d) == ("factory-to-dot",)
(d / "private_channels").write_text("# private\nfactory-owner\nG0X  # note\n"); assert B.read_private_channels(d) == ("factory-owner", "G0X")
(d / "private_channels").write_text(""); assert B.read_private_channels(d) == ()
print("ok test_slack_private")
