"""board.py unit tests: synthetic fixtures, no network (#1119). Run: python3 tools/herdr/factory-board/test_board.py"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
os.environ.setdefault("OREN_TEST", "1")
import board as B
from ghcache import main_ci_of   # #1327: the tests build main_ci.json with the writer's own function

NOW = 1_800_000_000
def iso(s): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))

def mk(files):
    d = Path(tempfile.mkdtemp())
    for k, v in files.items(): (d / k).write_text(json.dumps(v), encoding="utf-8")
    return d

class T(unittest.TestCase):
    def test_missing_everything_is_unknown(self):
        b = B.build(mk({}), NOW)
        for k in ("prs", "merged", "moving", "queue", "owner_q", "owner_qs", "alarms", "main_ci", "usage", "today"): self.assertIsNone(b[k], k)
        self.assertEqual(b["lanes"], {"issues": []})   # #1233: no lanes file = nothing runs = a real 0, not unknown
        self.assertEqual(b["at_local"], time.strftime("%H:%M", time.localtime(NOW)))
        self.assertNotIn("governor", json.dumps(b))
    def test_watchdog_board_tick_reloads_board_py(self):
        """#1233 fix round: a watchdog started before a board.py update must run the NEW writer (the live board had old data)."""
        runs = tempfile.mkdtemp(prefix="runs-test-")
        code = (
            "import os, sys, time\n"
            f"os.environ['RUNNER_RUNS'] = {runs!r}; os.environ['OREN_TEST'] = '1'; sys.argv.append('--dry-run')\n"
            f"sys.path.insert(0, {str(Path(__file__).resolve().parents[2] / 'runner')!r}); sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})\n"
            "import board, watchdog as W\n"
            "board.write = lambda *a, **k: (_ for _ in ()).throw(AssertionError('stale board.write ran'))\n"
            "W._bd['last'] = 0.0\n"
            "W.board_tick()\n"
            "import json; print(json.load(open(os.path.join(os.environ['RUNNER_RUNS'], 'board.json')))['at'] > 0)\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.assertIn("True", r.stdout)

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
        self.assertEqual([(p["n"], p["why"]) for p in B.build(mk({"gh_cache.json": gh(owner)}), NOW)["prs"]], [(1, "owner")])   # still listed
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
    def test_main_ci_maps_the_writers_states(self):
        """#1327: .runs/main_ci.json is written by ghcache.main_ci_of: SUCCESS -> pass, FAILURE / ERROR -> fail, everything else unknown."""
        def ci(state, at=NOW, drop=False):
            d = main_ci_of({"main": {"target": {"oid": "abc", "statusCheckRollup": None if state is None else {"state": state}, "committedDate": "x"}}}, at)
            return B.build(mk({} if drop else {"main_ci.json": d}), NOW)["main_ci"]
        self.assertEqual(ci("SUCCESS"), "pass"); self.assertEqual(ci("FAILURE"), "fail"); self.assertEqual(ci("ERROR"), "fail")
        for st in ("PENDING", "EXPECTED", None, "weird"): self.assertIsNone(ci(st), st)
        self.assertEqual(main_ci_of({"main": {"target": {"oid": "a"}}}, NOW)["state"], "")   # no checks yet = empty state = unknown
        self.assertIsNone(ci("SUCCESS", at=NOW - 601)); self.assertIsNone(ci("SUCCESS", drop=True))
    def test_lanes_file_rules(self):
        """#1233: missing = 0 running (the poller deletes its file on exit); fresh = its issues; stale or bad JSON = unknown."""
        lanes = lambda files: B.build(mk(files), NOW)["lanes"]
        self.assertEqual(lanes({}), {"issues": []})
        self.assertEqual(lanes({"lanes.json": {"at": NOW - 5, "issues": [3, 4]}}), {"issues": [3, 4]})
        self.assertIsNone(lanes({"lanes.json": {"at": NOW - 601, "issues": [3]}}))
        d = mk({}); (d / "lanes.json").write_text("{not json", encoding="utf-8"); self.assertIsNone(B.build(d, NOW)["lanes"])
        d = mk({}); (d / "lanes.json").write_text("[1]", encoding="utf-8"); self.assertIsNone(B.build(d, NOW)["lanes"])
        d = mk({"lanes.json": {"pid": 1, "issues": [9]}}); os.utime(d / "lanes.json", (NOW - 700, NOW - 700)); self.assertIsNone(B.build(d, NOW)["lanes"])   # no `at`: file time
    def test_pr_titles(self):
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "prs": [{"number": 7, "state": "OPEN", "title": "Make the board calm", "labels": []}]}}), NOW)
        self.assertEqual(b["prs"], [{"n": 7, "why": "review", "title": "Make the board calm"}])
    def test_queue_from_queue_json_and_cache(self):
        issue = lambda n, t, *labels: {"number": n, "title": t, "labels": [{"name": l} for l in labels]}
        gh = {"ts": NOW, "open_complete": True, "open": [issue(1, "One", "P2", "bug"), issue(2, "Two", "P1"), issue(3, "Three"), issue(4, "Four", "P3"), issue(5, "Five", "P1"), issue(6, "Six")]}
        b = B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW - 30, "order": [2, 1, 3, 4, 5]}, "governor.json": {"at": NOW, "ready": 99}}), NOW)
        self.assertEqual(b["queue"], {"ready": 5, "next": [{"n": 2, "title": "Two", "p": "P1"}, {"n": 1, "title": "One", "p": "P2"}, {"n": 3, "title": "Three", "p": None}, {"n": 4, "title": "Four", "p": "P3"}], "open": 6})
        gh["open_complete"] = False
        self.assertIsNone(B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW, "order": [2]}}), NOW)["queue"]["open"])
        self.assertIsNone(B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW - 601, "order": [2]}}), NOW)["queue"])
        self.assertEqual(B.build(mk({"queue.json": {"at": NOW, "order": [2]}}), NOW)["queue"], {"ready": 1, "next": [{"n": 2, "title": "", "p": None}], "open": None})   # cache stale: counts stay, no titles
        self.assertEqual(B.build(mk({"queue.json": {"at": NOW, "order": []}}), NOW)["queue"]["ready"], 0)
    def test_owner_questions_need_the_qs_key(self):
        q = [{"text": f"q{i}", "en": f"question {i}?", "window": "#1", "url": f"https://github.com/x/y/issues/1#c{i}"} for i in range(7)]
        b = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 7, "prs_waiting": 0, "qs": q}}), NOW)
        self.assertEqual(b["owner_q"], 7); self.assertEqual(b["owner_qs"], q[:5])   # #1233 review: the English original (en) rides along
        no_en = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "qs": [{"text": "q", "window": "#1", "url": ""}]}}), NOW)["owner_qs"]
        self.assertEqual(no_en, [{"text": "q", "en": "", "window": "#1", "url": ""}])   # an old file without en: '' (the board then uses text)
        old = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "prs_waiting": 0}}), NOW)   # an old file without `qs`
        self.assertEqual(old["owner_q"], 1); self.assertIsNone(old["owner_qs"])
        self.assertIsNone(B.build(mk({"inspector_mod.json": {"at": NOW - 601, "owner_q": 1, "qs": q}}), NOW)["owner_qs"])
        junk = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "qs": [{"text": 5}, "x", {"text": "ok", "window": "w", "url": 3}]}}), NOW)["owner_qs"]
        self.assertEqual(junk, [{"text": "ok", "en": "", "window": "w", "url": ""}])   # only well-formed entries, url always a string
    def test_alarms_from_usage_alarms_json(self):
        sent = NOW - 3600
        b = B.build(mk({"usage_alarms.json": {"at": NOW - 20, "active": ["UNDERUSE", "IDLE"], "sent": {"UNDERUSE": sent, "IDLE": NOW - 60, "OLD": 1}}}), NOW)
        self.assertEqual(b["alarms"], [{"name": "UNDERUSE", "since": time.strftime("%H:%M", time.localtime(sent))}, {"name": "IDLE", "since": time.strftime("%H:%M", time.localtime(NOW - 60))}])
        self.assertEqual(B.build(mk({"usage_alarms.json": {"at": NOW, "active": [], "sent": {}}}), NOW)["alarms"], [])
        self.assertIsNone(B.build(mk({"usage_alarms.json": {"at": NOW - 601, "active": ["IDLE"], "sent": {}}}), NOW)["alarms"])
        self.assertEqual(B.build(mk({"usage_alarms.json": {"at": NOW, "active": ["IDLE"], "sent": {}}}), NOW)["alarms"], [{"name": "IDLE", "since": None}])   # no send time: no guess
    def test_usage_resets_in_local_time(self):
        os.environ["TZ"] = "Asia/Jerusalem"; time.tzset()
        try:
            u = {"at": NOW, "five_h_pct": 12, "week_pct": 34, "five_h_reset": "2027-01-15T10:05:00Z", "week_reset": "2027-01-18T07:30:00+00:00"}
            self.assertEqual(B.build(mk({"usage.json": u}), NOW)["usage"], {"five_h": 12, "week": 34, "five_h_reset": "12:05", "week_reset": "Mon 09:30"})
            nul = B.build(mk({"usage.json": {"at": NOW, "five_h_pct": 1, "week_pct": 2, "five_h_reset": None, "week_reset": "garbage"}}), NOW)["usage"]
            self.assertEqual((nul["five_h_reset"], nul["week_reset"]), (None, None))
            bk = {"at": NOW, "buckets": [{"kind": "five_hour", "pct": 5, "reset": "2027-01-15T10:05:00Z"}, {"kind": "seven_day", "pct": 6, "reset": "2027-01-17T22:30:00Z"}]}
            self.assertEqual(B.build(mk({"usage.json": bk}), NOW)["usage"], {"five_h": 5, "week": 6, "five_h_reset": "12:05", "week_reset": "Mon 00:30"})
        finally: os.environ.pop("TZ", None); time.tzset()
    def test_today_counts_by_local_calendar_day(self):
        os.environ["TZ"] = "Asia/Jerusalem"; time.tzset()
        try:
            now = time.mktime((2027, 1, 15, 10, 0, 0, 0, 0, -1)); at = lambda d, h: int(time.mktime((2027, 1, d, h, 0, 0, 0, 0, -1)))
            utc = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
            ev = lambda e, t: json.dumps({"ts": t, "issue": 1, "lane": "a", "event": e})
            d = mk({"gh_cache.json": {"ts": now, "prs": [{"number": i, "state": "MERGED", "mergedAt": utc(t), "labels": []} for i, t in enumerate(
                (at(15, 0) + 60, at(15, 9), at(14, 23), at(14, 0), at(13, 23), at(15, 11)))]}})   # 00:01 and 09:00 today, 23:00 and 00:00 yesterday; two outside
            (d / "stats.jsonl").write_text("\n".join([ev("start", at(15, 1)), ev("start", at(15, 2)), ev("start", at(14, 12)), ev("blocked", at(14, 5)), ev("test_fail", at(15, 3)),
                                                    ev("test_fail", at(14, 1)), ev("test_fail", at(13, 23)), ev("merged", at(15, 4)), "not json"]), encoding="utf-8")
            t = B.build(d, now)["today"]
            self.assertEqual(t, {"merged": [2, 2], "started": [2, 1], "blocked": [0, 1], "tests_failed": [1, 1]})
            self.assertEqual(B.build(mk({"gh_cache.json": {"ts": now, "prs": []}}), now)["today"], {"merged": [0, 0], "started": None, "blocked": None, "tests_failed": None})   # no stats file: those rows unknown
            self.assertEqual(B.build(d, now)["at_local"], "10:00")
        finally: os.environ.pop("TZ", None); time.tzset()
    def test_projects_from_registry_and_cache(self):
        reg = Path(tempfile.mkdtemp()) / "projects.toml"
        reg.write_text('default = "main"\n[project.main]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n[project.toy]\nrepo = "a/c"\nkind = "game"\npaths = ["toy/"]\n[project.third]\nrepo = "a/d"\nkind = "app"\npaths = ["x/"]\n', encoding="utf-8")
        os.environ["PROJECTS_TOML"] = str(reg)
        try:
            gh = {"ts": NOW, "open_prs": 3, "open": [{"number": i, "labels": []} for i in range(5)], "prs": [], "game": {"open_prs": 2, "prs": []}}
            b = B.build(mk({"gh_cache.json": gh}), NOW)
            self.assertEqual(b["projects"], [{"name": "main", "kind": "infra", "issues": 5, "prs": 3}, {"name": "toy", "kind": "game", "issues": None, "prs": 2}])   # third repo: no source, no row
            nogame = B.build(mk({"gh_cache.json": {k: v for k, v in gh.items() if k != "game"}}), NOW)["projects"]
            self.assertEqual(nogame, [{"name": "main", "kind": "infra", "issues": 5, "prs": 3}])
            stale = B.build(mk({}), NOW)["projects"]
            self.assertEqual(stale, [{"name": "main", "kind": "infra", "issues": None, "prs": None}, {"name": "toy", "kind": "game", "issues": None, "prs": None}])
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_projects_unreadable_registry_is_unknown(self):
        os.environ["PROJECTS_TOML"] = "/nonexistent/projects.toml"
        try: self.assertIsNone(B.build(mk({}), NOW)["projects"])
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_real_registry_gives_the_default_project_first(self):
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "open_prs": 1, "open": [], "prs": []}}), NOW)
        self.assertEqual(b["projects"][0]["name"], "infra"); self.assertEqual(b["projects"][0]["issues"], 0)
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
