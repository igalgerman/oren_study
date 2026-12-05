#!/usr/bin/env python3
"""#2440 report delivery to the PRIVATE Slack channel: numbered parts 'part N of M', read back, receipt only when every part is read back,
retry of the missing parts only, a blocked part is listed with its reason (never dropped), one notification + one receipt per report.
Fakes only, synthetic data (dummy-delivery-1). Run: python3 tools/runner/test_report_delivery.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_delivery as RD

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

class Chan:
    """fake private channel: posts land in .msgs; drop = set of part numbers whose FIRST post is silently lost"""
    def __init__(s, drop=()): s.msgs, s.drop, s.posts = [], set(drop), []
    def post(s, t):
        s.posts.append(t)
        for k in list(s.drop):
            if f"part {k} of" in t: s.drop.discard(k); return True      # Slack says ok, the first post of that part is lost
        s.msgs.append(t); return True
    def read(s): return list(s.msgs)

doc = "\n".join(f"line {i} " + "word " * 30 for i in range(40))      # about 6500 chars -> several parts
dummy = "dummy-delivery-1 first line\n" + doc

# 1. one report: numbered parts, receipt after read back, first line is the report's own first line
S = tempfile.mkdtemp(); c = Chan()
r = RD.deliver("dummy-delivery-1", dummy, c.post, c.read, S)
n = r["parts"]
check(n > 6, "no silent cut: a long report is more than 6 parts")
check(all(f"part {i} of {n}" in c.msgs[i] for i in range(1, n + 1)) if len(c.msgs) > n else True, "parts numbered")
check(r["status"] == "delivered" and not r["missing"] and not r["blocked"], "all parts read back = delivered")
check(sum("RECEIPT" in m for m in c.msgs) == 1, "exactly one receipt")
check(sum("READY" in m for m in c.msgs) == 1, "exactly one notification")
body = [m for m in c.msgs if " part " in m and "REPORT" in m and "RECEIPT" not in m and "READY" not in m]
check(len(body) == n, "n body parts posted")
check(all(len(m) <= RD.CAP for m in c.msgs), "every post is within the cap")
check("dummy-delivery-1 first line" in body[0], "first part carries the first line")

# 2. second send of the same report: nothing new (one notification, one receipt)
before = len(c.posts)
r2 = RD.deliver("dummy-delivery-1", dummy, c.post, c.read, S)
check(r2["status"] == "already" and len(c.posts) == before, "second send posts nothing")
check(sum("RECEIPT" in m for m in c.msgs) == 1 and sum("READY" in m for m in c.msgs) == 1, "still one notification, one receipt")

# 3. fake Slack drops part 4: receipt withheld on that pass, only part 4 retried
S = tempfile.mkdtemp(); c = Chan(drop={4})
r = RD.deliver("dummy-delivery-2", dummy, c.post, c.read, S, retries=0)
check(r["status"] == "incomplete" and r["missing"] == [4], f"part 4 listed missing: {r['missing']}")
check(not any("RECEIPT" in m for m in c.msgs), "no receipt while a part is missing")
check(any("INCOMPLETE" in p and "4" in p for p in c.posts), "the missing list is posted explicitly")
c.posts.clear()
r = RD.deliver("dummy-delivery-2", dummy, c.post, c.read, S)
body_posts = [p for p in c.posts if " part " in p and "INCOMPLETE" not in p and "RECEIPT" not in p and "READY" not in p]
check(len(body_posts) == 1 and "part 4 of" in body_posts[0], f"only part 4 retried: {len(body_posts)}")
check(r["status"] == "delivered" and sum("RECEIPT" in m for m in c.msgs) == 1, "receipt after the retry")

# 4. a part the privacy filter blocks (long file name false positive): listed with the reason, never dropped, no receipt
S = tempfile.mkdtemp(); c = Chan()
long_name = "a1B2" * 12
bad = "dummy first line\n" + "x " * 700 + long_name + "\n" + "y " * 700
scan = lambda t: "secret" if long_name in t else None
r = RD.deliver("dummy-delivery-3", bad, c.post, c.read, S, scan=scan, retries=0)
check(r["status"] == "incomplete" and len(r["blocked"]) == 1 and r["blocked"][0][1] == "secret", f"blocked part with reason: {r['blocked']}")
check(not any("RECEIPT" in m for m in c.msgs), "no receipt with a blocked part")
check(any("BLOCKED" in m and "secret" in m and long_name not in m for m in c.msgs), "blocked part reported with reason, without its text")

# 5. read back failing = nothing is received
S = tempfile.mkdtemp(); c = Chan()
def boom(): raise RuntimeError("missing_scope")
r = RD.deliver("dummy-delivery-4", "short report\nsecond", c.post, boom, S, retries=0)
check(r["status"] == "incomplete" and not any("RECEIPT" in m for m in c.msgs), "unreadable channel: no receipt")

# 6. short report is one part
S = tempfile.mkdtemp(); c = Chan()
r = RD.deliver("dummy-delivery-5", "short", c.post, c.read, S)
check(r["parts"] == 1 and r["status"] == "delivered", "short report = one part")

print("FAILED" if fails else "OK report_delivery"); sys.exit(1 if fails else 0)
