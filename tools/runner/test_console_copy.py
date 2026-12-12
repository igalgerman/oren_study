"""#3730 the one-time copy to the console's own site (console_copy.py) and the watchdog's push address.
Fake old site, fake new site (INSERT OR IGNORE like POST /api/console/import), fake clock. Run: python3 tools/runner/test_console_copy.py"""
import os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import console_copy as CC, console_mirror as CM

OLD, NEW = "https://old.test", "https://new.test"
C = {"url": NEW, "push_key": "PUSH-SECRET", "read_key": "NEWREAD", "old_url": OLD, "old_read_key": "OLDREAD"}
Q = [{"repo": "o/r", "key": f"q{i}", "text_he": "ש", "asked_at": 1000 + i, "gates": [], "options": [], "merge": {"pr": 1, "head": "a" * 40}} for i in range(3)]
N = [{"repo": "o/r", "at": 2000 + i, "text_he": "ע"} for i in range(2)]
T = [{"key": f"t{i}", "project": "infra", "repo": "o/r", "kind": "step", "title_he": "צ", "steps_he": [], "status": "open", "created_at": 3000 + i} for i in range(250)]

class Net:
    def __init__(self): self.old = {"questions": Q, "notices": N, "todos": T}; self.have = {"questions": set(), "notices": set(), "todos": set()}; self.calls = []; self.old_ok = True; self.old_code = 410; self.import_code = 200
    def __call__(self, method, url, key, body=None):
        self.calls.append((method, url, key, body))
        if url.startswith(OLD):
            if not self.old_ok: return 500, {}
            if "questions" in url: return 200, {"questions": self.old["questions"]}
            if "notices" in url: return 200, {"notices": self.old["notices"]}
            if "todos" in url: return 200, {"todos": self.old["todos"]}
            if "cmds" in url: return self.old_code, {}
        if url == NEW + "/api/console/import":
            if key != "PUSH-SECRET": return 403, {}
            if self.import_code != 200: return self.import_code, {}
            out = {"ok": True}
            for k, rows in body.items():
                ids = {(r.get("repo"), r.get("key") or r.get("at")) for r in rows}; fresh = ids - self.have[k]; self.have[k] |= ids; out[k] = len(fresh)
            return 200, out
        if url == NEW + "/api/console/now": return 200, {"at": self.now_at} if getattr(self, "now_at", None) else {"at": None}
        return 404, {}

net = Net()
rc, r = CC.copy(C, net); assert rc == 0 and r == {"questions": 3, "notices": 2, "todos": 250}, r
assert all(c[3] is None or len(next(iter(c[3].values()))) <= CC.BATCH for c in net.calls), "batches of at most 100"
assert not any("merge" in q for c in net.calls if c[3] and "questions" in c[3] for q in c[3]["questions"]), "a merge card is not copied"
assert all(c[2] == "OLDREAD" for c in net.calls if c[1].startswith(OLD)) and all(c[2] == "PUSH-SECRET" for c in net.calls if c[1].startswith(NEW)), "the old site is read with the read key, the new one written with the push key"
rc, r = CC.copy(C, net); assert rc == 0 and r == {"questions": 0, "notices": 0, "todos": 0}, "a second run copies nothing twice: " + str(r)
Q.append({**Q[0], "key": "q-new"}); rc, r = CC.copy(C, net); assert rc == 0 and r["questions"] == 1 and r["todos"] == 0, "only the new row is copied: " + str(r)

n2 = Net(); n2.old_ok = False; rc, r = CC.copy(C, n2); assert rc == 1 and not any(c[1].endswith("/import") for c in n2.calls), "old site unreadable: nothing is written"
n3 = Net(); n3.import_code = 500; rc, r = CC.copy(C, n3); assert rc == 1 and "run again" in r
assert CC.copy({**C, "old_url": NEW}, Net())[0] == 1 and CC.copy({"url": NEW, "push_key": "x"}, Net())[0] == 1, "same address or no old keys: nothing to copy"

# the live check: the new address answers /api/console/now with fresh data, and the old one has moved (410, #3733)
n4 = Net(); n4.now_at = 1_800_000_000_000
ok, line = CC.live(C, n4, now=1_800_000_000 + 60); assert ok and "answers 410" in line, line
ok, line = CC.live(C, n4, now=1_800_000_000 + 7200); assert not ok and "min old" in line, line
n4.now_at = None; ok, line = CC.live(C, n4); assert not ok and "no data yet" in line
n4.now_at = 1_800_000_000_000; n4.old_code = 200; ok, line = CC.live(C, n4, now=1_800_000_000 + 5); assert not ok and "old one answers" in line
assert "SECRET" not in line and "READ" not in line

# the watchdog pushes to the url of console.json: after the switch every push goes to the NEW address, none to the old one
import json, pathlib
pushed = []
def http(method, url, key, body=None): pushed.append((url, key)); return 200, {}
CM.CONF = pathlib.Path(tempfile.mkdtemp()) / "console.json"; CM.CONF.write_text(json.dumps(C))
c = CM.conf(); assert c["url"] == NEW
st = {}; q = {"key": "qk", "text": "שאלה", "gates": [], "at": "2026-12-12T10:00:00Z"}
CM.http = http
try: CM.push([q], c, st, "infra", 1_800_000_000, repo="o/r")
except Exception as e: print("push raised", repr(e)); raise
assert pushed and all(u.startswith(NEW + "/api/console/") for u, _ in pushed) and not any(OLD in u for u, _ in pushed), pushed
assert all(k == "PUSH-SECRET" for _, k in pushed)
print("OK console_copy")
