"""board.py unit tests: synthetic fixtures, no network (#1119). Run: python3 tools/herdr/factory-board/test_board.py"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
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

@unittest.skipUnless(shutil.which("sh"), "needs sh")
class Install(unittest.TestCase):
    """#1328: install.sh must not trust a python3 that is on PATH but does not run (Git Bash Store alias)."""
    HERE = Path(__file__).resolve().parent

    def env(self, broken_first=True, **extra):
        home, bindir = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (home / "layouts").mkdir()
        (home / "layouts" / "main.json").write_text(json.dumps({"id": "main", "children": [{"id": "work-body", "type": "row", "children": []}]}))
        if broken_first:
            for n in ("python3", "python"):
                f = bindir / n; f.write_text("#!/bin/sh\necho 'cannot execute: required file not found' >&2\nexit 126\n"); f.chmod(0o755)
        e = dict(os.environ, HERDR_APP_HOME=str(home), HERDR_OLD_MODS=str(home / "old"), BOARD_PATH_FORM="/x/runs",
                 HERDR_APP_BIN="false", PATH=str(bindir) + os.pathsep + os.environ["PATH"], **extra)
        return home, e

    def run_sh(self, env, *a):
        return subprocess.run([shutil.which("sh"), str(self.HERE / "install.sh"), *a], env=env, capture_output=True, text=True)

    def test_broken_python_first_on_path_still_installs_with_override(self):
        home, e = self.env(BOARD_PYTHON=sys.executable)
        r = self.run_sh(e); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("factory-board", (home / "layouts" / "factory.json").read_text())
        r = self.run_sh(e, "remove"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("factory-board", (home / "layouts" / "factory.json").read_text())
        self.assertFalse((home / "mods" / "factory-board").exists())

    def test_no_working_python_changes_nothing(self):
        home, e = self.env(BOARD_PYTHON="")
        tools = Path(tempfile.mkdtemp())   # only the plain utilities install.sh needs: no real python anywhere on PATH
        for n in ("dirname", "rm", "mkdir", "cp", "sed", "printf", "cat"):
            if shutil.which(n): (tools / n).symlink_to(shutil.which(n))
        e["PATH"] = e["PATH"].split(os.pathsep)[0] + os.pathsep + str(tools)
        r = self.run_sh(e)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("BOARD_PYTHON", r.stderr)
        self.assertFalse((home / "mods").exists()); self.assertFalse((home / "layouts" / "factory.json").exists())

    def test_bad_override_stops_before_changing(self):
        home, e = self.env(BOARD_PYTHON="/nonexistent/python")
        r = self.run_sh(e)
        self.assertNotEqual(r.returncode, 0); self.assertFalse((home / "mods").exists())

    def test_falls_back_past_broken_python3(self):
        home, e = self.env(broken_first=True)
        # broken python3/python first; a working one must be found further on (py -3 or none): either installs or stops untouched
        r = self.run_sh(e)
        if r.returncode == 0: self.assertIn("factory-board", (home / "layouts" / "factory.json").read_text())
        else: self.assertFalse((home / "mods").exists())

if __name__ == "__main__": unittest.main()
