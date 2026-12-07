"""#2755: a task keeps what was requested; a blocked model/effort/urgency is reported, never substituted without consent; requested vs actual is logged and shown."""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import task_request as T

r = T.make("dot", "opus", "high", "express", "postmortem")
assert (r["source"], r["model"], r["effort"], r["urgency"], r["scope"]) == ("dot", "opus", "high", "express", "postmortem"), "exact request kept"

# everything available and verified: actual == requested
ok = T.resolve(T.make("owner", "opus", "high", "express", "x"), models={"opus", "sonnet"}, urgencies={"express", "normal"})
assert ok["actual"] == {"model": "opus", "effort": "high", "urgency": "express"} and not ok["blocked"], ok

# Opus from a non-owner source: blocked, NOTHING started instead (the 2741 case)
b = T.resolve(r, models={"opus", "sonnet"}, urgencies={"express", "normal"})
assert b["blocked"] and b["actual"] is None and "model" in b["blocked"][0] and "owner" in b["blocked"][0], b

# express not available: blocked too, no silent normal
b = T.resolve(T.make("owner", "sonnet", "high", "express", "x"), models={"sonnet"}, urgencies={"normal"})
assert b["actual"] is None and any("urgency" in x for x in b["blocked"]), b

# a refused model does not start another one: the substitute must carry consent
sub = {"model": "sonnet"}
assert T.resolve(r, models={"opus", "sonnet"}, urgencies={"express"}, substitute=sub)["actual"] is None, "no consent = no substitute"
assert T.resolve(r, models={"sonnet"}, urgencies={"express"}, substitute=sub, consent={"by": "inspector"})["actual"] is None, "not allowed to consent"
c = T.resolve(r, models={"opus", "sonnet"}, urgencies={"express"}, substitute=sub, consent={"by": "owner"})
assert c["actual"]["model"] == "sonnet" and c["actual"]["effort"] == "high" and c["actual"]["urgency"] == "express" and c["consent"] == "owner", c
# only the owner may consent to Opus as a substitute
assert T.resolve(T.make("owner", "sonnet", "high", "normal", "x"), models={"opus"}, urgencies={"normal"}, substitute={"model": "opus"}, consent={"by": "dot"})["actual"] is None
# the requester may consent to a lower choice
d = T.resolve(T.make("dot", "sonnet", "high", "normal", "x"), models={"haiku"}, urgencies={"normal"}, substitute={"model": "haiku"}, consent={"by": "dot"})
assert d["actual"]["model"] == "haiku"

# log + shown in the result
home = Path(tempfile.mkdtemp())
T.log(r, b := T.resolve(r, models={"opus"}, urgencies={"express"}), home=home, now=5)
row = json.loads((home / "audit" / "task_requests.jsonl").read_text().splitlines()[0])
assert row["requested"]["model"] == "opus" and row["actual"] is None and row["blocked"] and row["at"] == 5
line = T.result_line(r, b)
assert "REQUESTED model=opus effort=high urgency=express" in line and "ACTUAL none" in line and "BLOCKED" in line, line
line = T.result_line(c["requested"], c)
assert "ACTUAL model=sonnet effort=high urgency=express" in line and "consent=owner" in line, line
print("ok task_request")
