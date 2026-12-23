"""#4074 one command records a decision notice (Hebrew one line + issue) that the next weekly owner round lists with its change option.
With the console (the PC): posted at once. Without it (a cloud session): queued in owner_notice_seed.json, which the PR commits and the
watchdog tick posts once. Run: python3 tools/runner/test_owner_notice.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import owner_todo as T, console_mirror as CM

sun = datetime(2026, 11, 29, 20, 5, tzinfo=ZoneInfo("Asia/Jerusalem")).timestamp()    # a Sunday, after 20:00 Israel

class Console:      # the console API as console_part.js answers it: POST /notice stores a row with `at`, GET /notices lists them
    def __init__(s, now): s.notices, s.now = [], now
    def http(s, method, url, key, body=None):
        p = url.split("/api/console")[1].split("?")[0]
        if p == "/notice" and method == "POST":
            if not body.get("repo") or not body.get("text_he"): return 400, {}
            s.notices.append(dict(body, at=s.now * 1000)); return 200, {"ok": True}
        if p == "/notices": return 200, {"notices": list(s.notices)}
        if p == "/todos": return 200, {"todos": []}
        return 404, {}

C = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
TEXT = "מסך הבית נשאר כמו שהוא (פשטות קודם)"
seed = Path(tempfile.mkdtemp(prefix="nseed-")) / "s.json"; seed.write_text("[]", encoding="utf-8"); T.NOTICE_SEED = seed
T.SEED = Path(tempfile.mkdtemp(prefix="seed-")) / "s.json"; T.SEED.write_text("[]", encoding="utf-8")

def weekly(con):
    CM.http = con.http; sent = []; st = T._st(); st.update(seen=[], daily=sun); st.pop("weekly", None); st.pop("poll_at", None); T._save(st)
    T.tick(now=sun, send=sent.append, ctx=T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=sun, cfg={}), c=C)
    return [s for s in sent if "סיכום" in s]

# ---- with the console: the command posts the notice; the weekly round lists it with the issue number and 'לשנות' ----
con = Console(sun - 3600); CM.http = con.http
assert T.main(["notice", "--issue", "4073", "--text", TEXT, "--project", "infra", "--repo", "o/i"], conf=C) == 0
assert len(con.notices) == 1 and con.notices[0]["issue"] == 4073 and con.notices[0]["repo"] == "o/i", con.notices
w = weekly(con); assert len(w) == 1 and TEXT in w[0] and "#4073" in w[0] and "לשנות" in w[0], w
print("ok a recorded notice is in the weekly round")

# ---- refused: no Hebrew, more than one line, no issue ----
for bad in (["--issue", "1", "--text", "home stays"], ["--issue", "1", "--text", "שורה\nשנייה"], ["--text", TEXT]):
    try: rc = T.main(["notice", *bad, "--project", "infra", "--repo", "o/i"], conf=C)
    except SystemExit as e: rc = e.code
    assert rc == 2, (bad, rc)
assert len(con.notices) == 1
print("ok a bad notice is refused")

# ---- no console (a cloud session): queued in the seed file; the tick posts it once; then the weekly round lists it ----
assert T.main(["notice", "--issue", "4073", "--text", TEXT, "--project", "infra", "--repo", "o/i"], conf={}) == 0
q = json.loads(seed.read_text(encoding="utf-8")); assert len(q) == 1 and q[0]["issue"] == 4073 and q[0]["text_he"] == TEXT and q[0]["date"], q
assert T.main(["notice", "--issue", "4073", "--text", TEXT, "--project", "infra", "--repo", "o/i"], conf={}) == 0
assert len(json.loads(seed.read_text(encoding="utf-8"))) == 1, "the same notice is queued once"
q[0]["date"] = "2026-11-29"; seed.write_text(json.dumps(q), encoding="utf-8")
con2 = Console(sun - 3600); CM.http = con2.http; T._save({})
st = {}; assert T.post_notice_seed(C, st, sun - 3600) is False and len(con2.notices) == 1, con2.notices
T.post_notice_seed(C, st, sun - 3000); assert len(con2.notices) == 1, "posted once"
T._save(st); w = weekly(con2); assert len(w) == 1 and TEXT in w[0] and "#4073" in w[0], w
old = Console(sun); q[0]["date"] = "2026-10-01"; seed.write_text(json.dumps(q), encoding="utf-8")
CM.http = old.http; T.post_notice_seed(C, {}, sun); assert not old.notices, "an entry older than 14 days is not posted (a wiped PC state never re-posts old ones)"
print("ok a queued notice is posted once by the tick")

# ---- the real seed file: valid entries, and the 4073 notice is recorded ----
real = json.loads((Path(T.__file__).parent / "owner_notice_seed.json").read_text(encoding="utf-8"))
for e in real: T.notice_payload(e["project"], "o/i", e["issue"], e["text_he"])     # raises on a bad entry
assert any(e["issue"] == 4073 for e in real), "the notice on 4073 is recorded"
print("ok the real seed holds the 4073 notice")
