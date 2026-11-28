"""board.py unit tests: synthetic fixtures, no network (#1119). Run: python3 tools/herdr/sw-factory-board/test_board.py"""
import json, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import board as B

NOW = 1_800_000_000
def iso(s): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))

def mk(files):
    d = Path(tempfile.mkdtemp())
    for k, v in files.items(): (d / k).write_text(json.dumps(v), encoding="utf-8")
    return d

class T(unittest.TestCase):
    def test_missing_everything_is_unknown(self):
        b = B.build(mk({}), NOW)
        for k in ("lanes", "prs", "merged", "moving", "queue", "owner_q", "gh_pct", "main_ci", "usage"): self.assertIsNone(b[k], k)
    def test_stale_source_is_unknown(self):
        b = B.build(mk({"gh_cache.json": {"ts": NOW - 601, "prs": [], "rate": {"graphql": [1, 2]}}}), NOW)
        self.assertIsNone(b["prs"]); self.assertIsNone(b["gh_pct"]); self.assertIsNone(b["moving"])
    def test_moving_red_over_20_min_with_prs_waiting(self):
        gh = lambda age, st="OPEN": {"ts": NOW, "prs": [{"number": 1, "state": st, "labels": []}, {"number": 2, "state": "MERGED", "mergedAt": iso(age), "labels": []}]}
        self.assertEqual(B.build(mk({"gh_cache.json": gh(1300)}), NOW)["moving"], "red")
        self.assertEqual(B.build(mk({"gh_cache.json": gh(600)}), NOW)["moving"], "ok")
        self.assertEqual(B.build(mk({"gh_cache.json": gh(1300, "MERGED")}), NOW)["moving"], "ok")   # nothing waiting
    def test_moving_ok_when_only_owner_pr_waits(self):
        old = {"number": 2, "state": "MERGED", "mergedAt": iso(5000), "labels": []}
        gh = lambda *prs: {"ts": NOW, "prs": [*prs, old]}
        owner = {"number": 1, "state": "OPEN", "labels": [{"name": "owner-merge"}]}
        self.assertEqual(B.build(mk({"gh_cache.json": gh(owner)}), NOW)["moving"], "ok")
        for extra in ({"isDraft": True}, {"labels": [{"name": "blocked"}]}, {"mergeable": "CONFLICTING"}, {"statusCheckRollup": [{"state": "FAILURE"}]}):
            self.assertEqual(B.build(mk({"gh_cache.json": gh({"number": 1, "state": "OPEN", "labels": [], **extra})}), NOW)["moving"], "ok")
        for extra in ({}, {"statusCheckRollup": [{"state": "PENDING"}]}, {"autoMergeRequest": {"enabledAt": "x"}}):
            self.assertEqual(B.build(mk({"gh_cache.json": gh({"number": 1, "state": "OPEN", "labels": [], **extra})}), NOW)["moving"], "red")
        self.assertEqual(B.build(mk({"gh_cache.json": gh(owner)}), NOW)["prs"], [{"n": 1, "why": "owner"}])   # still listed
    def test_write_makes_board_json(self):
        d = mk({}); B.write(d, d / "board.json", NOW)
        self.assertEqual(json.loads((d / "board.json").read_text())["at"], NOW)
    def test_why_words(self):
        ci = lambda s: [{"state": s}]
        cases = [({"isDraft": True}, "draft"), ({"labels": [{"name": "blocked"}]}, "blocked"), ({"mergeable": "CONFLICTING"}, "conflict"),
                 ({"statusCheckRollup": ci("FAILURE")}, "ci-red"), ({"labels": [{"name": "owner-merge"}]}, "owner"),
                 ({"statusCheckRollup": ci("PENDING")}, "ci"), ({"autoMergeRequest": {"enabledAt": "x"}}, "merging"), ({}, "review")]
        for p, w in cases: self.assertEqual(B.pr_why(p), w)
    def test_merge_counts_and_gh_pct(self):
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "rate": {"graphql": [50, 200]}, "prs": [
            {"number": i, "state": "MERGED", "mergedAt": iso(s), "labels": []} for i, s in enumerate((100, 3600, 90000, 100000, 200000))]}}), NOW)
        self.assertEqual((b["merged"]["last24"], b["merged"]["prev24"]), (2, 2)); self.assertEqual(b["gh_pct"], 25)
    def test_main_ci_only_pass_or_fail(self):
        self.assertEqual(B.build(mk({"main_ci.json": {"at": NOW, "state": "fail"}}), NOW)["main_ci"], "fail")
        self.assertIsNone(B.build(mk({"main_ci.json": {"at": NOW, "state": "weird"}}), NOW)["main_ci"])
    def test_no_network_imports(self):
        src = (Path(B.__file__)).read_text()
        for w in ("urllib", "requests", "socket", "subprocess", "http"): self.assertNotIn("import " + w, src)

if __name__ == "__main__": unittest.main()
