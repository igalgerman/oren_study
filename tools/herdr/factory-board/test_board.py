"""board.py unit tests: synthetic fixtures, no network (#1119). Run: python3 tools/herdr/factory-board/test_board.py"""
import re, atexit, json, os, shutil, subprocess, sys, tempfile, time, unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
os.environ.setdefault("OREN_TEST", "1")
import board as B
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner")); import console_mirror as CM
from ghcache import main_ci_of   # #1327: the tests build main_ci.json with the writer's own function

_TMPS = []
_mkdtemp = tempfile.mkdtemp
def _tracked_mkdtemp(*a, **k): d = _mkdtemp(*a, **k); _TMPS.append(d); return d
tempfile.mkdtemp = _tracked_mkdtemp   # #2891: every temp folder of these tests is removed at exit
atexit.register(lambda: [shutil.rmtree(d, True) for d in _TMPS])

NOW = 1_800_000_000
os.environ["OREN_API_CREDIT_FILE"] = os.path.join(tempfile.gettempdir(), "no-such-api-credit.json")   # #1464: tests never read the real ~/.oren
os.environ["OREN_API_KEY_FILE"] = os.path.join(tempfile.gettempdir(), "no-such-key")
os.environ["OREN_BOARD_TOPICS_LOCAL"] = os.path.join(tempfile.gettempdir(), "no-such-board-topics.json")   # #1362: tests never read the real ~/.oren
os.environ["OREN_CREDIT_CONFIG"] = os.path.join(tempfile.gettempdir(), "no-such-config.toml")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import projects as P
U = "https://github.com/" + P.repo_for("infra")   # the registry's default project repo (the one place that names a repo, #956)
def iso(s): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))

def mk(files):
    d = Path(tempfile.mkdtemp())
    files = {"health/card.json": {"at": NOW - 60, "reds": []}, **files}; (d / "health").mkdir()      # #6734: the factory's own health check, all fine unless a test says else
    for k, v in files.items(): (d / k).write_text(json.dumps(v), encoding="utf-8")
    return d

SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
def put_deploy(d, ago, state="success", sha=SHA, run=111, conclusion=None, older=()):
    """#3725: the deploy facts as the watchdog's one GitHub read caches them: gh_cache.json `deploys` (the `deploy` commit status of the newest main commits, with its own
    time and the deploy.yml run in its url) and `deploy_runs` (the deploy.yml runs with their conclusion). `older` = more (ago, state, sha, run, conclusion) rows, older ones."""
    rows = [(ago, state, sha, run, conclusion or ("success" if state == "success" else "failure"))] + list(older)
    p = d / "gh_cache.json"; c = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"ts": NOW}
    c["deploys"] = {"o/r": [{"oid": o, "title": "t", "ctx": {"deploy": {"state": st.upper(), "description": "deployed", "url": f"https://github.com/o/r/actions/runs/{r}", "at": iso(a)}}} for a, st, o, r, _ in rows]}
    c["deploy_runs"] = {"o/r": [{"id": r, "status": "completed", "conclusion": cc} for *_, r, cc in rows]}
    p.write_text(json.dumps(c), encoding="utf-8")

class T(unittest.TestCase):
    def test_missing_everything_is_unknown(self):
        b = B.build(mk({}), NOW)
        for k in ("prs", "merged", "moving", "queue", "owner_q", "owner_qs", "agent_alarms", "main_ci", "usage", "today"): self.assertIsNone(b[k], k)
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
        b = B.build(mk({"gh_cache.json": {"ts": NOW - 1201, "prs": [], "rate": {"graphql": [1, 2]}}}), NOW)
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
    def test_vs_yesterday_is_unknown_when_the_history_is_missing(self):
        """#2967: a list that does not reach back 48 h cannot say how many were merged / closed yesterday: prev24 is None, never 0."""
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "prs": [{"number": 1, "state": "MERGED", "mergedAt": iso(100), "labels": []}], "closed": [{"number": 2, "closedAt": iso(100)}]}}), NOW)
        self.assertEqual((b["merged"]["last24"], b["merged"]["prev24"]), (1, None))
        self.assertEqual(b["issues_closed"], {"last24": 1, "prev24": None})
    def test_owner_q_counts_all_open_questions_not_only_the_five_listed(self):
        """#2967: the Needs-you tile = the open owner cards (modcache owner_q); #3277: the file lists every open card, so 7 open -> 7, 7 listed."""
        from modcache import write
        p = Path(mk({})) / "inspector_mod.json"
        from modcache import qs_of
        cards = [{"text": f"q{i}", "url": "https://x/%d" % i} for i in range(7)]
        write(p, NOW, 7, [], cards, todos=[], console_qs=qs_of(cards))
        d = json.loads(p.read_text()); self.assertEqual((d["owner_q"], len(d["qs"]), len(d["console_qs"])), (7, 7, 7), "the real writer's shape")
        b = B.build(p.parent, NOW)
        self.assertEqual((b["owner_q"], len(b["owner_qs"])), (7, 7))
    def test_issues_closed_counts_24h_and_the_day_before(self):
        """#2862: the Issues tile: closed in 24 h and in the 24 h before, from the cache's closed list; no cache = None."""
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "rate": {"graphql": [50, 200]}, "prs": [], "closed": [{"number": i, "closedAt": iso(s)} for i, s in enumerate((100, 3600, 90000, 200000))]}}), NOW)
        self.assertEqual(b["issues_closed"], {"last24": 2, "prev24": 1})
        self.assertIsNone(B.build(mk({}), NOW)["issues_closed"])
    def test_main_ci_maps_the_writers_states(self):
        """#1327: .runs/main_ci.json is written by ghcache.main_ci_of: SUCCESS -> pass, FAILURE / ERROR -> fail, everything else unknown."""
        def ci(state, at=NOW, drop=False):
            d = main_ci_of({"main": {"target": {"oid": "abc", "statusCheckRollup": None if state is None else {"state": state}, "committedDate": "x"}}}, at)
            return B.build(mk({} if drop else {"main_ci.json": d}), NOW)["main_ci"]
        self.assertEqual(ci("SUCCESS"), "pass"); self.assertEqual(ci("FAILURE"), "fail"); self.assertEqual(ci("ERROR"), "fail")
        for st in ("PENDING", "EXPECTED"): self.assertEqual(ci(st), "running", st)   # #2967
        for st in (None, "weird"): self.assertIsNone(ci(st), st)
        self.assertEqual(main_ci_of({"main": {"target": {"oid": "a"}}}, NOW)["state"], "")   # no checks yet = empty state = unknown
        self.assertIsNone(ci("SUCCESS", at=NOW - 1201)); self.assertIsNone(ci("SUCCESS", drop=True))
    def test_lanes_file_rules(self):
        """#1233: missing = 0 running (the poller deletes its file on exit); fresh = its issues; stale or bad JSON = unknown."""
        lanes = lambda files: B.build(mk(files), NOW)["lanes"]
        self.assertEqual(lanes({}), {"issues": []})
        self.assertEqual(lanes({"lanes.json": {"at": NOW - 5, "issues": [3, 4]}}), {"issues": [3, 4]})
        self.assertIsNone(lanes({"lanes.json": {"at": NOW - 601, "issues": [3]}}))
        d = mk({}); (d / "lanes.json").write_text("{not json", encoding="utf-8"); self.assertIsNone(B.build(d, NOW)["lanes"])
        d = mk({}); (d / "lanes.json").write_text("[1]", encoding="utf-8"); self.assertIsNone(B.build(d, NOW)["lanes"])
        d = mk({"lanes.json": {"pid": 1, "issues": [9]}}); os.utime(d / "lanes.json", (NOW - 700, NOW - 700)); self.assertIsNone(B.build(d, NOW)["lanes"])   # no `at`: file time
    def test_run_window_without_lock_counts_as_running(self):
        """#1802: a live run-<n> window (launcher, cloud worker before its lock) counts as running; no lock and no lanes.json needed; a dead window or other name does not."""
        win = lambda *ts: B.build(mk({}), NOW, None, list(ts))["lanes"]
        self.assertEqual(win({"name": "run-7", "state": "live"}), {"issues": [7]})
        self.assertEqual(win({"name": "run-7", "state": "exited"}, {"name": "review-8", "state": "live"}), {"issues": []})
        d = mk({"lanes.json": {"at": NOW - 5, "issues": [3]}})
        self.assertEqual(B.build(d, NOW, None, [{"name": "run-3", "state": "live"}, {"name": "run-9", "state": "live"}])["lanes"], {"issues": [3, 9]})
        d = mk({}); (d / "lanes.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(B.build(d, NOW, None, [{"name": "run-4", "state": "live"}])["lanes"], {"issues": [4]})
    def test_pr_titles(self):
        b = B.build(mk({"gh_cache.json": {"ts": NOW, "prs": [{"number": 7, "state": "OPEN", "title": "Make the board calm", "labels": []}]}}), NOW)
        self.assertEqual(b["prs"], [{"n": 7, "why": "review", "title": "Make the board calm", "url": U + "/pull/7", "project": "infra"}])   # #1233: a link for every PR (the registry's repo when the cache has no url)
    def test_queue_from_queue_json_and_cache(self):
        issue = lambda n, t, *labels: {"number": n, "title": t, "labels": [{"name": l} for l in labels]}
        gh = {"ts": NOW, "open_complete": True, "open": [issue(1, "One", "P2", "bug"), issue(2, "Two", "P1"), issue(3, "Three"), issue(4, "Four", "P3"), issue(5, "Five", "P1"), issue(6, "Six")]}
        b = B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW - 30, "order": [2, 1, 3, 4, 5]}, "governor.json": {"at": NOW, "ready": 99}}), NOW)
        self.assertEqual(b["queue"], {"ready": 5, "held": 0, "next": [{"n": 2, "title": "Two", "p": "P1", "rung": "חשוב", "url": U + "/issues/2"}, {"n": 1, "title": "One", "p": "P2", "rung": "חשוב", "url": U + "/issues/1"}, {"n": 3, "title": "Three", "p": None, "rung": "חשוב", "url": U + "/issues/3"}, {"n": 4, "title": "Four", "p": "P3", "rung": "חשוב", "url": U + "/issues/4"}], "open": 6})
        gh["open_complete"] = False
        self.assertIsNone(B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW, "order": [2]}}), NOW)["queue"]["open"])
        self.assertIsNone(B.build(mk({"gh_cache.json": gh, "queue.json": {"at": NOW - 601, "order": [2]}}), NOW)["queue"])
        self.assertEqual(B.build(mk({"queue.json": {"at": NOW, "order": [2]}}), NOW)["queue"], {"ready": 1, "held": None, "next": [{"n": 2, "title": "", "p": None, "rung": "חשוב", "url": U + "/issues/2"}], "open": None})   # cache stale: counts stay, no titles
        self.assertEqual(B.build(mk({"queue.json": {"at": NOW, "order": []}}), NOW)["queue"]["ready"], 0)
    def test_6749_an_owner_task_row_shows_the_issues_hebrew_title(self):
        row = lambda n: {"kind": "owner-worker", "issue": n, "where": "local", "state": "running", "title": f"English {n}"}
        d = mk({"owner_task.json": {"at": NOW, "panel_rows": [row(9001), row(9002)]},
                "gh_cache.json": {"ts": NOW, "prs": [], "open": [{"number": 9001, "title": "English 9001", "body": "x\n\nשם בעברית: לתקן את הדלת", "labels": []},
                                                              {"number": 9002, "title": "Renamed since", "body": "", "labels": []}]}})
        b = B.build(d, NOW)
        want = {9001: "לתקן את הדלת", 9002: "English 9002"}      # no Hebrew line: the row keeps its own title
        self.assertEqual({r["n"]: r["title"] for r in b["running"] if r.get("own")}, want)
        self.assertEqual({r["issue"]: r["title"] for r in b["owner_workers"]["rows"]}, want)
    def test_owner_workers_are_own_rows_and_one_warning(self):   # #2654
        d = mk({"owner_task.json": {"at": NOW, "panel_rows": [{"kind": "owner-worker", "name": "owner-task-9001", "issue": 9001, "where": "local", "pr": "#7", "state": "running"}],
                                    "warn": "WARNING owner workers: projected week use 120 %"}})
        b = B.build(d, NOW)
        self.assertEqual([r["issue"] for r in b["owner_workers"]["rows"]], [9001])
        self.assertNotIn("alarms", b)   # #3401: no per-alarm list any more; the owner-workers warning stays in owner_workers.warn
        self.assertIn("projected week use", b["owner_workers"]["warn"])
        self.assertIsNone(B.build(mk({}), NOW)["owner_workers"])

    def test_owner_questions_need_the_qs_key(self):
        q = [{"text": f"q{i}", "en": f"question {i}?", "window": "#1", "url": f"https://github.com/x/y/issues/1#c{i}"} for i in range(7)]
        b = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 7, "prs_waiting": 0, "todos": [], "console_qs": q}}), NOW)
        self.assertEqual(b["owner_q"], 7); self.assertEqual([{k: x[k] for k in ("text", "en", "window", "url")} for x in b["owner_qs"]], q)   # #1233 review: the English original (en) rides along
        no_en = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "todos": [], "console_qs": [{"text": "q", "window": "#1", "url": ""}]}}), NOW)["owner_qs"]
        self.assertEqual(no_en, [{"text": "q", "en": "", "window": "#1", "url": "", "title": "", "merge": False, "since": None}])   # an old file without en: '' (the board then uses text); no time = unknown
        old = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "prs_waiting": 0}}), NOW)   # an old file without `qs`
        self.assertIsNone(old["owner_q"]); self.assertIsNone(old["owner_qs"])   # #3726: no list = unknown, never the bare number
        self.assertIsNone(B.build(mk({"inspector_mod.json": {"at": NOW - 1201, "owner_q": 1, "todos": [], "console_qs": q}}), NOW)["owner_qs"])
        junk = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 1, "todos": [], "console_qs": [{"text": 5}, "x", {"text": "ok", "window": "w", "url": 3}]}}), NOW)["owner_qs"]
        self.assertEqual(junk, [{"text": "ok", "en": "", "window": "w", "url": "", "title": "", "merge": False, "since": None}])   # only well-formed entries, url always a string
    def test_3401_agent_alarms_are_the_journals_open_incidents_in_one_folded_line(self):
        """#3401: count + list (name, since = when it OPENED, who handles it) from the journal's open ALARM incidents; no repeat for 60 min = quiet; unknown without a journal state."""
        inc = {"USAGE-IDLE": {"cid": "c1", "kind": "alarm", "source": "usage", "owner": "orchestrator", "opened": NOW - 7200, "last": NOW - 30, "repeats": 5},
               "STUCK|run-7": {"cid": "c2", "kind": "alarm", "source": "watchdog", "owner": "inspector", "opened": NOW - 5000, "last": NOW - 3600, "repeats": 0},
               "SOS-1": {"cid": "c3", "kind": "sos", "source": "x", "owner": "owner", "opened": NOW - 10, "last": NOW - 10, "repeats": 0}}
        a = B.build(mk({"journal_state.json": {"incidents": inc}}), NOW)["agent_alarms"]
        self.assertEqual(a["count"], 2)   # an SOS is not an agent alarm
        by = {x["name"]: x for x in a["items"]}
        self.assertEqual(sorted(by), sorted(["שימוש נמוך", "חלון תקוע"]))   # #4081: the owner reads Hebrew names, never the incident key
        by = {"USAGE-IDLE": by["שימוש נמוך"], "STUCK|run-7": by["חלון תקוע"]}
        self.assertEqual((by["USAGE-IDLE"]["since"], by["USAGE-IDLE"]["who"], by["USAGE-IDLE"]["quiet"]), (NOW - 7200, "orchestrator", False))   # since = OPENED, not the last send
        self.assertEqual((by["STUCK|run-7"]["who"], by["STUCK|run-7"]["quiet"]), ("inspector", True))   # 60 min with no repeat
        self.assertEqual(B.build(mk({"journal_state.json": {"incidents": {}}}), NOW)["agent_alarms"], {"count": 0, "items": []})
        self.assertIsNone(B.build(mk({}), NOW)["agent_alarms"])
    def test_usage_resets_in_local_time(self):
        os.environ["TZ"] = "Asia/Jerusalem"; time.tzset()
        try:
            u = {"at": NOW, "five_h_pct": 12, "week_pct": 34, "five_h_reset": "2027-01-15T10:05:00Z", "week_reset": "2027-01-18T07:30:00+00:00"}
            self.assertEqual(B.build(mk({"usage.json": u}), NOW)["usage"], {"five_h": 12, "week": 34, "five_h_reset": "12:05", "week_reset": "Mon 09:30", "read_at_local": None, "read_age_min": None})
            nul = B.build(mk({"usage.json": {"at": NOW, "five_h_pct": 1, "week_pct": 2, "five_h_reset": None, "week_reset": "garbage"}}), NOW)["usage"]
            self.assertEqual((nul["five_h_reset"], nul["week_reset"]), (None, None))
            bk = {"at": NOW, "buckets": [{"kind": "five_hour", "pct": 5, "reset": "2027-01-15T10:05:00Z"}, {"kind": "seven_day", "pct": 6, "reset": "2027-01-17T22:30:00Z"}]}
            self.assertEqual(B.build(mk({"usage.json": bk}), NOW)["usage"], {"five_h": 5, "week": 6, "five_h_reset": "12:05", "week_reset": "Mon 00:30", "read_at_local": None, "read_age_min": None})
        finally: os.environ.pop("TZ", None); time.tzset()
    def test_6455_limits_from_the_governor(self):
        lim = {"week": {"pct": 8, "even": 5, "reset": NOW + 3600}, "five": None, "binding": "week", "estimate": True}
        got = B.build(mk({"governor.json": {"at": NOW, "lanes": 1, "limits": lim}}), NOW)["limits"]
        self.assertEqual((got["binding"], got["five"], got["week"]["pct"]), ("week", None, 8))
        self.assertRegex(got["week"]["reset"], r"^\w{3} \d\d:\d\d$")
        self.assertIsNone(B.build(mk({}), NOW)["limits"])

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
            gh = {"ts": NOW, "open_prs": 3, "open": [{"number": i, "labels": []} for i in range(5)], "prs": [{"number": i, "state": "OPEN", "labels": []} for i in range(3)], "game": {"open_prs": 2, "prs": []}}
            b = B.build(mk({"gh_cache.json": gh}), NOW)
            self.assertEqual(b["projects"], [{"name": "main", "kind": "infra", "issues": 5, "prs": 3}, {"name": "toy", "kind": "game", "issues": 0, "prs": 2}])   # third repo: no source, no row
            nogame = B.build(mk({"gh_cache.json": {k: v for k, v in gh.items() if k != "game"}}), NOW)["projects"]
            self.assertEqual([r["name"] for r in nogame], ["main", "toy"])
            stale = B.build(mk({}), NOW)["projects"]
            self.assertEqual(stale, [{"name": "main", "kind": "infra", "issues": None, "prs": None}, {"name": "toy", "kind": "game", "issues": None, "prs": None}])
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_2416_split_counts_and_mismatch_check(self):
        """#2416: 3 game (label core/game) + 5 infra synthetic issues show 3 and 5; open issues whose text names oren2/ but carry no game label are listed."""
        reg = Path(tempfile.mkdtemp()) / "projects.toml"
        reg.write_text('default = "main"\n[project.main]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n[project.toy]\nrepo = "a/c"\nkind = "game"\npaths = ["oren2/"]\n', encoding="utf-8")
        os.environ["PROJECTS_TOML"] = str(reg)
        try:
            op = [{"number": 1, "labels": [{"name": "core"}]}, {"number": 2, "labels": [{"name": "game"}]}, {"number": 3, "labels": ["game", "pack"]}]
            op += [{"number": 10 + i, "labels": ["pack"], "title": "tools thing"} for i in range(4)]
            op += [{"number": 20, "labels": ["pack"], "title": "Fix oren2/talents.js rewards", "body": ""}]   # game text, no game label
            b = B.build(mk({"gh_cache.json": {"ts": NOW, "open": op, "prs": []}}), NOW)
            self.assertEqual([(p["name"], p["issues"]) for p in b["projects"]], [("main", 5), ("toy", 3)])
            self.assertEqual(b["split_check"]["mismatch"], [20])
            self.assertEqual(b["split_check"]["game_labelled"], 3)
            self.assertTrue(b["split_check"]["alarm"])   # the mismatch is the real wrong-side case
            self.assertIn("#20", B.split_alarm(b))
            got = []; runs = mk({"gh_cache.json": {"ts": NOW, "open": op, "prs": []}}); B.write(runs, runs / "board.json", NOW, None, None, None, got.append)
            self.assertEqual(len(got), 1); self.assertIn("SPLIT MISMATCH", got[0])   # sent through the alarm hook (Slack/Dot like names_alarm)
            clean = B.build(mk({"gh_cache.json": {"ts": NOW, "open": op[:-1], "prs": []}}), NOW)
            self.assertFalse(clean["split_check"]["alarm"]); self.assertEqual(B.split_alarm(clean), "")
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_6610_game_path_mismatch_depends_on_area_label(self):
        rule = "PRs that touch `tools/runner/` or `oren2/` still wait for a green main."
        cases = [
            (["area:factory"], "Factory merge rules", rule, False),
            (["area:factory"], "Fix oren2/talents.js", "", True),
            (["area:factory"], "Factory merge rules", rule + " See `oren2/cf/tools/deploy.sh`.", True),
            ([], "Factory merge rules", rule, True),
            (["area:game"], "Factory merge rules", rule, True),
        ]
        for labels, title, body, mismatch in cases:
            with self.subTest(labels=labels, title=title, body=body):
                issue = {"number": 6540, "title": title, "labels": labels, "body": body}
                board = B.build(mk({"gh_cache.json": {"ts": NOW, "open": [issue], "prs": []}}), NOW)
                self.assertEqual(board["split_check"]["mismatch"], [6540] if mismatch else [])
                self.assertEqual(board["split_check"]["alarm"], mismatch)
                if mismatch:
                    self.assertIn("SPLIT MISMATCH", B.split_alarm(board))
                    self.assertIn("#6540", B.split_alarm(board))
                else:
                    self.assertEqual(B.split_alarm(board), "")

    def test_2857_polish_backlog_list_is_not_a_mismatch(self):
        """#2857: a rolling 'Polish backlog (...)' list naming the game folder is skipped; other such issues still count; project counts unchanged."""
        reg = Path(tempfile.mkdtemp()) / "projects.toml"
        reg.write_text('default = "main"\n[project.main]\nrepo = "a/b"\nkind = "infra"\npaths = ["tools/"]\n[project.toy]\nrepo = "a/c"\nkind = "game"\npaths = ["oren2/"]\n', encoding="utf-8")
        os.environ["PROJECTS_TOML"] = str(reg)
        try:
            base = [{"number": 1, "labels": ["game"]}, {"number": 10, "labels": ["pack"], "title": "tools thing"}]
            pol = {"number": 30, "labels": ["pack"], "title": "Polish backlog (pack)", "body": "- review note: oren2/talents.js label too long"}
            b = B.build(mk({"gh_cache.json": {"ts": NOW, "open": base + [pol], "prs": []}}), NOW)
            self.assertEqual(b["split_check"]["mismatch"], []); self.assertFalse(b["split_check"]["alarm"])
            ref = B.build(mk({"gh_cache.json": {"ts": NOW, "open": base, "prs": []}}), NOW)
            self.assertEqual([p["issues"] for p in b["projects"]][0], [p["issues"] for p in ref["projects"]][0])   # #5344: a list is no task, so it is not counted
            self.assertEqual([p["issues"] for p in b["projects"]][1], [p["issues"] for p in ref["projects"]][1])
            other = {"number": 31, "labels": ["pack"], "title": "Fix it", "body": "oren2/talents.js"}
            b2 = B.build(mk({"gh_cache.json": {"ts": NOW, "open": base + [pol, other], "prs": []}}), NOW)
            self.assertEqual(b2["split_check"]["mismatch"], [31])
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_2857_renamed_rolling_list_and_health_issue_are_not_a_mismatch(self):
        """#2857 (reopened): a 'Follow-up (...)' rolling list and a 'Health regression:' issue naming the game folder are skipped; any other such issue still counts."""
        body = "- note: oren2/talents.js"
        for title in ("Follow-up (tools): rolling list of leftover findings", "Health regression: C3 pass.lock held (min) (drift)"):
            got = B._split_check({"open": [{"number": 40, "labels": ["pack"], "title": title, "body": body}]}, [])
            self.assertEqual((got["mismatch"], got["alarm"]), ([], False), title)
        other = {"number": 41, "labels": ["pack"], "title": "Fix the health follow-up", "body": body}
        self.assertEqual(B._split_check({"open": [other]}, [])["mismatch"], [41])
    def test_2416_alarm_when_game_row_below_labelled(self):
        """#2416: the game row shows fewer issues than the open game-labelled ones -> alarm."""
        self.assertTrue(B._split_check({"open": [{"number": 1, "labels": ["game"]}, {"number": 2, "labels": ["core"]}]}, [{"name": "m", "issues": 5}, {"name": "g", "kind": "game", "issues": 1}])["alarm"])
        self.assertIsNone(B._split_check(None, []))
    def test_projects_split_one_repo_by_label(self):
        """#1233 owner round: game and infra share ONE repo today, so the counts are split by label like the #1228 split and repos.route: game only with
        `core` or `game`, everything else infra. `pack` is a lane label (on tools-only issues too), so it never counts as game, even though the registry
        lists it as the game project's `labels`. A PR goes by its own side label (core / game / infra), else by its issue's (lane/<n>, `Fixes #n`);
        the separate game repo's PRs are all game. Nothing is lost or counted twice."""
        reg = Path(tempfile.mkdtemp()) / "projects.toml"
        reg.write_text('default = "infra"\n[project.game]\nrepo = "o/r"\nkind = "game"\nlabels = ["pack"]\n[project.infra]\nrepo = "o/r"\nkind = "infra"\nlabels = []\n', encoding="utf-8")
        os.environ["PROJECTS_TOML"] = str(reg)
        try:
            lab = lambda *n: [{"name": x} for x in n]
            gh = {"ts": NOW, "open_complete": True,
                  "open": [{"number": 1, "labels": lab("pack")},                       # a tools-only lane issue -> infra
                           {"number": 2, "labels": lab("core", "P1")},                 # core -> game
                           {"number": 3, "labels": lab("bug")}, {"number": 4, "labels": []},   # no side label -> infra
                           {"number": 5, "labels": lab("pack", "game")},               # game -> game
                           {"number": 6, "labels": lab("pack", "infra")}],             # infra -> infra
                  "closed": [{"number": 9, "labels": lab("core")}], "open_prs": 99,
                  "prs": [{"number": 10, "state": "OPEN", "labels": lab("pack"), "headRefName": "lane/1"},   # pack is no side label; issue 1 is infra -> infra
                          {"number": 11, "state": "OPEN", "labels": [], "headRefName": "lane/2"},            # issue 2 is core -> game
                          {"number": 12, "state": "OPEN", "labels": [], "headRefName": "foo", "body": "Fixes o/r#3"},   # issue 3 -> infra
                          {"number": 13, "state": "OPEN", "labels": [], "headRefName": "zzz"},               # unknown issue -> infra (default)
                          {"number": 14, "state": "OPEN", "labels": [], "headRefName": "lane/9"},            # a closed core issue -> game
                          {"number": 15, "state": "MERGED", "labels": lab("core"), "headRefName": "y"},      # not open: never counted
                          {"number": 16, "state": "OPEN", "labels": lab("game"), "headRefName": "x"},        # own label game -> game
                          {"number": 17, "state": "OPEN", "labels": lab("infra"), "headRefName": "lane/2"},  # own side label beats its core issue -> infra
                          {"number": 18, "state": "OPEN", "labels": lab("pack"), "headRefName": "y"}],       # pack alone, no issue -> infra
                  "game": {"open_prs": 2, "prs": []}}
            rows = {r["name"]: r for r in B.build(mk({"gh_cache.json": gh}), NOW)["projects"]}
            self.assertEqual((rows["infra"]["issues"], rows["infra"]["prs"]), (4, 5))      # issues 1, 3, 4, 6; PRs 10, 12, 13, 17, 18
            self.assertEqual((rows["game"]["issues"], rows["game"]["prs"]), (2, 3 + 2))    # issues 2, 5; PRs 11, 14, 16 + the two in the game repo
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_real_registry_pack_is_infra_core_is_game(self):
        """#1233 review RED 1: with the real projects.toml (game `labels` = pack) and real-shaped labels, a pack-only tools issue and its lane PR count as
        infra, a core issue and its lane PR as game. The old rule put nearly every issue into game (127 of 131 open issues carry pack/core/game)."""
        lab = lambda *n: [{"name": x} for x in n]
        gh = {"ts": NOW, "open_complete": True, "open": [{"number": 1, "labels": lab("pack", "P2", "ready-for-agent")}, {"number": 2, "labels": lab("core", "P1")}, {"number": 3, "labels": lab("pack")}],
              "prs": [{"number": 7, "state": "OPEN", "labels": lab("pack"), "headRefName": "lane/1"}, {"number": 8, "state": "OPEN", "labels": [], "headRefName": "lane/2"},
                      {"number": 9, "state": "OPEN", "labels": lab("pack"), "headRefName": "lane/3"}], "open_prs": 3}
        rows = {r["name"]: r for r in B.build(mk({"gh_cache.json": gh}), NOW)["projects"]}
        self.assertEqual({k: (rows[k]["issues"], rows[k]["prs"]) for k in ("game", "infra")}, {"game": (1, 1), "infra": (2, 2)})
        self.assertEqual((sum(r["issues"] for r in rows.values()), sum(r["prs"] for r in rows.values())), (3, 3))   # every open item counted once
    def test_1777_pr_in_ci_counts_in_the_project_card_of_its_running_row(self):
        """#1777 (#1776): a PR shown under Running now is counted in the card of that row's project, even when its own label names the other side;
        the card is never 0 while its running list shows a PR."""
        reg = Path(tempfile.mkdtemp()) / "projects.toml"
        reg.write_text('default = "infra"\n[project.game]\nrepo = "o/r"\nkind = "game"\nlabels = ["pack"]\n[project.infra]\nrepo = "o/r"\nkind = "infra"\nlabels = []\n', encoding="utf-8")
        os.environ["PROJECTS_TOML"] = str(reg)
        try:
            lab = lambda *n: [{"name": x} for x in n]
            gh = {"ts": NOW, "open_complete": True, "open": [{"number": 2, "title": "t", "labels": lab("core")}, {"number": 3, "title": "u", "labels": lab("pack")}],
                  "prs": [{"number": 70, "state": "OPEN", "labels": lab("infra"), "headRefName": "lane/2", "statusCheckRollup": [{"state": "PENDING"}]},
                          {"number": 71, "state": "OPEN", "labels": [], "headRefName": "lane/3", "statusCheckRollup": [{"state": "PENDING"}]}]}
            b = B.build(mk({"gh_cache.json": gh, "lanes.json": {"at": NOW - 5, "issues": [2, 3]}}), NOW)
            rows = {r["name"]: r for r in b["projects"]}
            for name in ("game", "infra"):
                shown = [r for r in b["running"] if r["project"] == name and r["pr"]]
                self.assertEqual(rows[name]["prs"], len(shown), name)
            self.assertEqual((rows["game"]["prs"], rows["infra"]["prs"]), (1, 1))
        finally: os.environ.pop("PROJECTS_TOML", None)
    def test_merge_ok_prefix_matches_the_runner(self):
        import merge_ok   # #1233 review: board.py keeps its own copy (no runner import in the board writer); it must stay equal to merge_ok.PREFIX
        self.assertEqual(B.MERGE_OK, merge_ok.PREFIX)
    def test_running_tasks_have_number_title_state_and_link(self):
        """#1233 owner round: the cloud lanes as rows: issue number, title, a state word, a link (the issue, or its PR once there is one)."""
        gh = {"ts": NOW, "open": [{"number": 5, "title": "Make it calm", "url": U + "/issues/5", "labels": [{"name": "pack"}, {"name": "P2"}]}], "closed": [{"number": 8, "title": "Closed one", "labels": []}],
              "prs": [{"number": 70, "state": "OPEN", "title": "pr", "url": U + "/pull/70", "labels": [], "headRefName": "lane/6", "statusCheckRollup": [{"state": "PENDING"}]}]}
        b = B.build(mk({"gh_cache.json": gh, "lanes.json": {"at": NOW - 5, "issues": [5, 6, 7, 8]}}), NOW)
        self.assertEqual([r["since"] for r in b["running"]], [None, None, None])   # #3404: a cloud lane has no lock: no start time, said as unknown
        b["running"] = [{k: v for k, v in r.items() if k not in ("project", "since", "waits")} for r in b["running"]]   # the project and waits fields have their own tests
        self.assertEqual(b["running"], [
            {"n": 5, "title": "Make it calm", "url": U + "/issues/5", "state": "running", "pr": None, "lane": "pack"},   # #3445 the lane label
            {"n": 6, "title": "", "url": U + "/issues/6", "state": "ci", "pr": {"n": 70, "url": U + "/pull/70"}, "lane": None},
            {"n": 7, "title": "", "url": U + "/issues/7", "state": "running", "pr": None, "lane": None}])
        self.assertEqual(B.build(mk({}), NOW)["running"], [])                                                   # no lane process: a real nothing
        d = mk({}); (d / "lanes.json").write_text("{bad", encoding="utf-8"); self.assertIsNone(B.build(d, NOW)["running"])   # unreadable: unknown
        self.assertEqual(b["repo_url"], U)
    def test_held_issue_locks_count_as_running_tasks(self):
        """#1233 PC check of #1361: cloud work leaves no lanes.json, but a held issue-<n>.lock (the watchdog's locked_issues rule) is a running task."""
        gh = {"ts": NOW, "open": [{"number": 8, "title": "Locked one", "url": U + "/issues/8", "labels": []}], "closed": [], "prs": []}
        d = mk({"gh_cache.json": gh})
        (d / "issue-8.lock").write_text("111\nremote\n1", encoding="utf-8"); (d / "issue-9.lock").write_text("222\n", encoding="utf-8"); (d / "issue-x.lock").write_text("111", encoding="utf-8")
        alive = lambda pid: int(pid) == 111                                   # 222 = a dead pid: a stale lock is not running
        b = B.build(d, NOW, alive)
        self.assertEqual(b["lanes"], {"issues": [8]})
        self.assertEqual(b["running"][0]["since"], 1.0)   # #3404: the lock's start time: the panel row says how long it has run
        b["running"] = [{k: v for k, v in r.items() if k not in ("project", "since")} for r in b["running"]]
        self.assertEqual(b["running"], [{"n": 8, "title": "Locked one", "url": U + "/issues/8", "state": "running", "pr": None, "lane": None, "waits": False}])
        (d / "lanes.json").write_text(json.dumps({"at": NOW - 5, "issues": [3, 8]}), encoding="utf-8")   # lanes + locks: each issue once, sorted
        self.assertEqual(B.build(d, NOW, alive)["lanes"], {"issues": [3, 8]})
        self.assertEqual(B.build(d, NOW)["lanes"], {"issues": [3, 8]})        # no liveness check given: locks are not counted (nothing guessed)
        self.assertEqual(B.build(mk({}), NOW, alive)["lanes"], {"issues": []})   # no lock, no lanes file: a real 0
        d2 = mk({"lanes.json": {"at": NOW - 601, "issues": [3]}}); (d2 / "issue-8.lock").write_text("111", encoding="utf-8")
        self.assertEqual(B.build(d2, NOW, alive)["lanes"], {"issues": [8]})   # stale lanes.json: the live lock still shows
        d3 = mk({"lanes.json": {"at": NOW - 601, "issues": [3]}}); self.assertIsNone(B.build(d3, NOW, alive)["lanes"])   # stale and no lock: unknown
        out = d / "board.json"; B.write(d, out, NOW, alive); self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["lanes"], {"issues": [3, 8]})
    def test_questions_carry_title_merge_flag_and_link(self):
        gh = {"ts": NOW, "open": [{"number": 1351, "title": "Calm board", "labels": []}], "closed": [{"number": 31, "title": "Toy colour", "labels": []}]}
        qs = [{"text": "אישור מיזוג: PR #1351", "en": "", "window": "#1351", "url": "https://x/1"}, {"text": "שאלה", "en": "Which?", "window": "remote-31", "url": "https://x/2"}, {"text": "שאלה", "en": "", "window": "", "url": ""}]
        out = B.build(mk({"gh_cache.json": gh, "inspector_mod.json": {"at": NOW, "owner_q": 3, "todos": [], "console_qs": qs}}), NOW)["owner_qs"]
        self.assertEqual([(q["title"], q["merge"]) for q in out], [("Calm board", True), ("Toy colour", False), ("", False)])
    def test_3409_a_question_carries_its_key_and_the_console_card_link_from_the_local_config(self):
        qs = [{"text": "שאלה", "en": "", "window": "#1", "url": "https://x/1", "key": "ab cd"}, {"text": "שאלה", "en": "", "window": "#2", "url": "https://x/2"}]
        d = mk({"inspector_mod.json": {"at": NOW, "owner_q": 2, "todos": [], "console_qs": qs}})
        conf = Path(tempfile.mkdtemp()) / "console.json"; conf.write_text(json.dumps({"url": "https://console.test/", "push_key": "SECRET-PUSH", "read_key": "SECRET-READ"}), encoding="utf-8")
        with mock.patch.object(CM, "CONF", conf): out = B.build(d, NOW)["owner_qs"]
        self.assertEqual([(q.get("key"), q.get("console")) for q in out], [("ab cd", "https://console.test/console#ab%20cd"), (None, None)])   # no key = neither field
        self.assertNotIn("SECRET", json.dumps(out))   # only the address is read, never a key
        with mock.patch.object(CM, "CONF", conf.parent / "none.json"): out = B.build(d, NOW)["owner_qs"]
        self.assertEqual([q.get("console") for q in out], [None, None])   # no local config: no link, the dialog says so in words
        conf.write_text(json.dumps({"url": "http://plain.test"}), encoding="utf-8")
        with mock.patch.object(CM, "CONF", conf): self.assertEqual([q.get("console") for q in B.build(d, NOW)["owner_qs"]], [None, None])   # not https
    def test_3404_a_question_says_when_it_was_asked(self):
        qs = [{"text": "שאלה", "en": "", "window": "#1", "url": "", "at": "2027-01-15T07:20:00Z"}, {"text": "שאלה", "en": "", "window": "#2", "url": ""}]
        out = B.build(mk({"inspector_mod.json": {"at": NOW, "owner_q": 2, "todos": [], "console_qs": qs}}), NOW)["owner_qs"]
        self.assertEqual([q["since"] for q in out], [1799997600, None])   # the row's hover says how long it waits; no time = unknown, never made up
    def test_3404_why_no_more_is_the_one_sentence_under_working_now(self):
        d = mk({"lanes.json": {"at": NOW - 5, "issues": [5]}, "governor.json": {"at": NOW - 5, "lanes": 1, "reason": "1 lanes | rule: week pace"}})
        b = B.build(d, NOW)
        self.assertEqual(b["why_no_more"], "אין עוד: כל המקומות לעובדים תפוסים.")
        self.assertIsNone(B.build(mk({}), NOW)["why_no_more"], "no lane count or no limit: unknown, no sentence")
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

    def test_needs_you_counts_only_what_he_can_act_on_now(self):   # #3954 (owner 13 Dec)
        insp = {"ts": NOW, "at": NOW, "data": {"owner_q": 3, "console_qs": [{"text": "a question?", "key": "q1", "window": "", "url": "https://github.com/x/y/issues/1#c1", "at": iso(60)}],
                "todos": [{"key": "free", "kind": "step", "title": "do it", "at": NOW - 60}, {"key": "held", "kind": "step", "title": "later", "at": NOW - 60}]}}
        later = {"later_at": NOW, "later": [{"key": "held", "title": "later", "on": "the move (#5)", "when": "tomorrow"}, {"key": "q1", "title": "a question?", "on": "a fix", "when": "unknown: why"}]}
        d = mk({"inspector_mod.json": insp, "owner_todo.json": later, "owner_waiting.json": {"ts": NOW, "rows": {"held": {"on": "the move (#5)", "when": "tomorrow"}, "q1": {"on": "a fix", "when": "unknown: why"}}}})
        b = B.build(d, NOW)
        self.assertEqual(b["owner_q"], 1)
        self.assertEqual([q["text"] for q in b["owner_qs"]], ["do it"])
        self.assertNotIn("owner_waiting", b, "one Later list: owner_later (owner_todo's tick)")
        self.assertEqual(sorted((w["text"], w["on"], w["when"], w["url"].startswith("https://")) for w in b["owner_later"]), [("a question?", "a fix", "unknown: why", True), ("later", "the move (#5)", "tomorrow", False)],
                         "what each waits for and when (owner_todo's list); a waiting card keeps its link (its console card, or the issue), a step has none")
        self.assertIsNone(B.build(mk({"inspector_mod.json": insp, "owner_waiting.json": {"rows": {"held": {"on": "x", "when": "y"}}}}), NOW)["owner_later"], "no fresh owner_todo list = unknown, not invented from the other file")
        t = next(t for t in b["tiles"] if t["key"] == "needs_you")
        self.assertEqual(t["value"], 1); self.assertIn("ועוד 2 מחכים", t["why"])
        self.assertTrue(t["why"].startswith(f"{t['value']} פתוחים"), "review note of PR 3984: the tile's words and its number say the same count")
        self.assertEqual((t["value"], b["owner_q"], len(b["owner_qs"])), (1, 1, 1), "the tile, the panel's number and its rows are one list: nothing is taken off the number later")

    def test_a_waiting_row_that_is_not_an_object_never_breaks_the_board(self):   # review note of PR 3984
        insp = {"ts": NOW, "at": NOW, "data": {"owner_q": 2, "console_qs": [{"text": "a?", "key": "q1", "window": "", "at": iso(60)}], "todos": [{"key": "free", "kind": "step", "title": "do it", "at": NOW - 60}]}}
        d = mk({"inspector_mod.json": insp, "owner_waiting.json": {"ts": NOW, "rows": {"q1": "a text", "free": None, "x": 5, "held": ["l"]}}})
        b = B.build(d, NOW)
        self.assertEqual((b["owner_q"], len(b["owner_qs"])), (2, 2), "a row that is not an object waits for nothing: both stay counted")
        d2 = mk({"inspector_mod.json": insp, "owner_waiting.json": {"ts": NOW, "rows": ["a", "b"]}}); self.assertEqual(B.build(d2, NOW)["owner_q"], 2)
        self.assertIsNotNone(B.build(mk({"inspector_mod.json": insp, "owner_waiting.json": {"rows": {"free": 7}}}), NOW)["redesign"], "the redesign data survives it too")

        b3 = B.build(mk({"inspector_mod.json": insp, "owner_waiting.json": {"ts": NOW, "rows": {"free": 7}}}), NOW)["redesign"]["steps"]["do"]
        self.assertEqual([x["title"] for x in b3], ["do it"], "a bad row hides no step from the do-now rows (same rule as waiting_of)")

    def test_a_step_of_another_repo_is_never_matched_to_this_repos_issues(self):   # review note of PR 3984
        import board_day as BD
        gh = {"open": [{"number": 5, "title": "local five", "body": "Blocked by: #1"}]}
        mine = BD.steps([{"title": "s", "issue": 1, "repo": "o/r"}], gh, "https://github.com/o/r", NOW)["do"][0]["waits"]
        other = BD.steps([{"title": "s", "issue": 1, "repo": "other/repo"}], gh, "https://github.com/o/r", NOW)["do"][0]["waits"]
        self.assertTrue(mine.startswith("local five"), mine); self.assertEqual(other, "", "other/repo#1 is not local #1")

    def test_waiting_for_you_is_the_same_rule_as_the_top_number(self):   # #3954: two different numbers were a complaint
        iss = lambda n, *l: {"number": n, "title": f"t{n}", "labels": list(l), "body": ""}
        gh = {"ts": NOW, "open_prs": 0, "open_complete": True, "prs": [], "open": [iss(1, "ready-for-human"), iss(2, "ready-for-human"), iss(3)]}
        cq = lambda n: {"text": f"q{n}?", "key": f"c{n}", "window": f"#{n}", "at": iso(60)}   # #3727: an issue labelled as his counts as waiting for him only with an open card; both cards wait for something else
        insp = {"ts": NOW, "at": NOW, "data": {"owner_q": 2, "console_qs": [cq(1), cq(2)], "todos": [{"key": "free", "kind": "step", "title": "do", "issue": 3, "at": NOW}, {"key": "held", "kind": "step", "title": "later", "issue": 2, "at": NOW}]}}
        b = B.build(mk({"gh_cache.json": gh, "inspector_mod.json": insp, "owner_waiting.json": {"rows": {"held": {"on": "x", "when": "y"}, "c1": {"on": "x", "when": "y"}, "c2": {"on": "x", "when": "y"}}}}), NOW)
        mine = b["work"]["parts"]["waits_for_you"]
        self.assertEqual(mine["n"], 2); self.assertNotIn("waits_for_you", b["work"]["split"]["todo"], "labelled as his, but nothing asks him now")
        self.assertEqual({k: v["n"] for k, v in b["work"]["split"]["todo"].items()}, {"parked": 2, "unsorted": 1})
        self.assertEqual(B.yours_now({1: "waits_for_you", 2: "waits_for_you", 3: "parked"}, {2}), {1: "parked", 2: "waits_for_you", 3: "parked"})
        self.assertEqual(b["owner_q"], 1)

    def test_the_factorys_own_red_checks_are_in_the_health_number(self):   # #6734, the owner: what is written there must be true
        fixed = lambda *bad: [{"key": k, "label": k, "text": "t", "state": "failing" if k in bad else "ok"} for k in B.HEALTH_SHOWN]
        card = lambda *ids, at=NOW - 60: mk({"health/card.json": {"at": at, "reds": [{"id": i, "label": "x", "v": 1, "state": "נפתחה משימה"} for i in ids]}})
        self.assertEqual([x["id"] for x in B._health_check(card("Q3", "S2"), NOW, fixed("main_tests"))["reds"]], ["S2"], "a red main branch is the fixed row's fault: counted once")
        self.assertEqual([x["id"] for x in B._health_check(card("Q3", "S2"), NOW, fixed())["reds"]], ["Q3", "S2"])
        self.assertIsNone(B._health_check(card("S2", at=NOW - 7200), NOW, fixed()), "an old check is not read")
        named = mk({"health/card.json": {"at": NOW - 60, "reds": [{"id": "S2", "state": "מתקן", "task": 800}, {"id": "C5", "state": "צריך אותך", "task": None}, {"id": "F3", "state": "x"}]}})
        got = {x["id"]: x.get("task", "absent") for x in B._health_check(named, NOW, fixed())["reds"]}
        self.assertEqual(got, {"S2": 800, "C5": None, "F3": "absent"}, "#6750: the handling task reaches the board")
        import health as H
        self.assertEqual(sorted(k for k in H.SPECS if k not in B.CHECK_HE), ["Q1"], "every check that can be red has a Hebrew name (Q1 is shown only)")
        tile = lambda d: next(x for x in B.build(d, NOW)["tiles"] if x["key"] == "health")
        n = tile(card("S2", "F3")); self.assertGreaterEqual(n["value"], 2); self.assertIn(B.CHECK_HE["S2"], n["why"])
    def test_open_tasks_split_built_is_never_to_do(self):   # #6728, the owner: "what is already built must not be part of it"
        iss = lambda n, *l, body="": {"number": n, "title": f"t{n}", "labels": list(l), "body": body}
        pr = lambda n, of, state: {"number": n, "title": "p", "state": state, "headRefName": f"lane/{of}", "body": "", "labels": [], "mergedAt": iso(3600) if state == "MERGED" else None}
        gh = {"ts": NOW, "open_complete": True, "prs": [pr(91, 2, "MERGED"), pr(92, 3, "OPEN"), pr(93, 4, "MERGED")],
              "open": [iss(1, "area:factory"), iss(2, "needs-orchestrator"), iss(3), iss(4, "ready-for-agent", "game", "area:game"), iss(5, body="Blocked by: #1"), iss(6, "in-progress"), iss(7, "in-progress")]}
        reg = ({"default": "infra"}, {"infra": {}, "game": {"kind": "game"}})
        wk, part = B._work(gh, {6, 7}, {4}, {}, reg, None, [{"n": 6}, {"n": 7, "waits": True}], None, NOW)
        st = wk["stage"]; s = B._split(st, part, B._by_number(gh), "game")
        self.assertEqual({n: x[0] for n, x in st.items()}, {1: "todo", 2: "built", 3: "built", 4: "todo", 5: "todo", 6: "now", 7: "built"}, "4 was opened again: ready, so to do; 7 only waits for its check")
        self.assertEqual(sum(v["n"] for v in s["todo"].values()) + s["now"] + sum(s["built"].values()), wk["total"], "the three lines add up")
        self.assertEqual((s["game"], s["built"]), (1, {"stuck": 1, "merging": 2}))
        wk, part = B._work({**gh, "open": [iss(8, "in-progress")]}, set(), set(), {}, reg, None, [], None, NOW)
        self.assertEqual(B._split(wk["stage"], part, {}, "game")["todo"]["unsorted"]["n"], 1, "#6734: a run that ended with no PR is not built")
        b = B.build(mk({"gh_cache.json": gh}), NOW)
        self.assertNotIn("stage", b["work"], "the helper map is not written to board.json")
        todo = sum(v["n"] for v in b["work"]["split"]["todo"].values())
        if b["areas"]: self.assertEqual(sum(r["todo"] for r in b["areas"]["rows"]), todo, "the topics add up to the to-do line")

    def test_hebrew_title_line_replaces_the_title(self):   # #3954
        gh = {"open": [{"title": "Fix the door", "body": "intro\n\n**שם בעברית:**  לתקן את הדלת \r\nmore"},
                       {"title": "No line", "body": "שם בעברית בתוך משפט"}, {"title": "Empty", "body": "שם בעברית: **"}],
              "prs": [{"title": "PR", "body": "> שם בעברית: בקשת מיזוג"}, {"title": "None", "body": None}]}
        out = B._hebrew_titles(gh)
        self.assertEqual([i["title"] for i in out["open"]], ["לתקן את הדלת", "No line", "Empty"])
        self.assertEqual([i["title"] for i in out["prs"]], ["בקשת מיזוג", "None"])
        self.assertEqual(B._hebrew_titles({"open": [{"title": "Health: F3 PR to merge, median 24 h (min)", "body": "x"}]})["open"][0]["title"], "בדיקה אדומה: " + B.CHECK_HE["F3"])
        self.assertIsNone(B._hebrew_titles(None))

    def test_a_new_preview_writer_replaces_the_old_one(self):   # #3954: 25 writers once ran side by side
        import preview as V
        runs = Path(tempfile.mkdtemp()); out = runs / "panel-preview"; out.mkdir(parents=True)
        calls = []
        def one_write(*a, **k):
            calls.append(1); (out / "writer.pid").write_text("1", encoding="utf-8")   # a newer loop started
            self.assertLess(len(calls), 3, "the old writer kept running")
        with mock.patch.object(V.subprocess, "run", one_write), mock.patch.object(V, "installed_board", return_value="x/panel-preview/panel/board.json"), \
             mock.patch.object(V.time, "sleep", lambda s: None):
            V.loop(runs)
        self.assertEqual(len(calls), 1)

    def test_off_never_races_with_a_writer_round(self):   # review note of PR 3984: `off` put the old panel back while a round could still write the preview files over it
        import preview as V
        base = Path(tempfile.mkdtemp()); runs = base / "runs"; out = runs / "panel-preview"; (out / "backup").mkdir(parents=True); mod = base / "mod"; mod.mkdir()
        for n in V.FILES: (out / "backup" / n).write_text("OLD " + n, encoding="utf-8"); (mod / n).write_text("PREVIEW " + n, encoding="utf-8")
        (out / "once.lock").write_text("1", encoding="utf-8")      # a round is writing right now
        seen = []
        def sleep(s):
            seen.append((out / "stop").exists() and (mod / "main.js").read_text(encoding="utf-8"))
            if len(seen) == 3: (out / "once.lock").unlink()         # the round ends
        with mock.patch.object(V, "app_mod", return_value=mod), mock.patch.object(V.time, "sleep", sleep):
            self.assertEqual(V.off(runs), 0)
        self.assertEqual(seen, ["PREVIEW main.js"] * 3, "the old files wait until the round has ended")
        self.assertEqual([(mod / n).read_text(encoding="utf-8") for n in V.FILES], ["OLD " + n for n in V.FILES])
        # a round that starts after `off` wrote stop never writes the view files again; a dead round's old lock does not hold `off`
        (out / "once.lock").write_text("1", encoding="utf-8"); os.utime(out / "once.lock", (time.time() - 9999, time.time() - 9999)); self.assertFalse(V.locked(out))
        (out / "once.lock").unlink()

    def test_the_preview_writer_survives_an_unreadable_panel_file(self):   # #4055: the PC restart rewrote the mod folder; one failed read ended the loop for good (no log: stderr was DEVNULL)
        import preview as V
        runs = Path(tempfile.mkdtemp()); out = runs / "panel-preview"; out.mkdir(parents=True)
        calls, reads = [], []
        def one_write(*a, **k):
            calls.append(1)
            if len(calls) >= 3: (out / "stop").write_text("stop", encoding="utf-8")
        def board(mod):
            reads.append(1)
            if len(reads) == 1: raise FileNotFoundError("main.js is being rewritten")
            return "x/panel-preview/panel/board.json"
        with mock.patch.object(V.subprocess, "run", one_write), mock.patch.object(V, "installed_board", board), mock.patch.object(V.time, "sleep", lambda s: None):
            V.loop(runs)
        self.assertGreaterEqual(len(calls), 3, "the writer ended after one unreadable read")

    def test_the_preview_writer_survives_a_failed_write_round(self):   # #4055: a locked writer.log (or any error in one round) must not end the loop, and says so in loop.log
        import preview as V
        runs = Path(tempfile.mkdtemp()); out = runs / "panel-preview"; out.mkdir(parents=True)
        calls = []
        def one_write(*a, **k):
            calls.append(1)
            if len(calls) == 1: raise PermissionError("locked")
            if len(calls) >= 3: (out / "stop").write_text("stop", encoding="utf-8")
        with mock.patch.object(V.subprocess, "run", one_write), mock.patch.object(V, "installed_board", return_value="x/panel-preview/panel/board.json"), mock.patch.object(V.time, "sleep", lambda s: None):
            V.loop(runs)
        self.assertGreaterEqual(len(calls), 3)
        self.assertIn("PermissionError", (out / "loop.log").read_text(encoding="utf-8"))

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

    # ---- #1413: sync, lanes plan, project of running rows, alarm facts, history
    def test_1413_usage_read_time_is_the_panels_not_the_files(self):
        # the real shape lanes.ts usageJson writes: read_at and at are ISO strings from Date.toISOString() (with milliseconds)
        ms = lambda s: iso(s)[:-1] + ".000Z"
        real = {"five_h_pct": 3, "five_h_reset": None, "week_pct": 29, "week_reset": None,
                "buckets": [{"kind": "five_hour", "pct": 3, "reset": None}, {"kind": "seven_day", "pct": 29, "reset": None}],
                "read_at": ms(5400), "at": ms(0)}
        def read(v):   # an ISO `at` is not a number, so freshness comes from the file's mtime: set it to the test clock
            d = mk({"usage.json": v}); os.utime(d / "usage.json", (NOW, NOW))
            return B.build(d, NOW)["usage"]
        u = read(real)
        self.assertEqual(u["read_age_min"], 90); self.assertEqual(u["read_at_local"], time.strftime("%H:%M", time.localtime(NOW - 5400)))
        self.assertEqual(read({**real, "read_at": iso(600)})["read_age_min"], 10)   # ISO without ms
        self.assertEqual(read({**real, "read_at": NOW - 5400})["read_age_min"], 90)   # a number still works
        for bad in (None, "", "not a time", True, [1]):   # junk = no claim, never a crash
            self.assertIsNone(read({**real, "read_at": bad})["read_age_min"], bad)
        self.assertIsNone(B.build(mk({"usage.json": {"at": NOW, "week_pct": 29}}), NOW)["usage"]["read_age_min"])   # no read_at = no claim
    def test_3464_usage_age_counts_from_the_last_good_read_not_the_last_change(self):
        """#3464: read_at moves only when a number changes; checked_at moves on every successful read. Unchanged numbers over 30 min with a fresh checked_at = age fresh, health row ok, tile not stale."""
        ms = lambda s: iso(s)[:-1] + ".000Z"
        u = {"buckets": [{"kind": "five_hour", "pct": 3, "reset": None}, {"kind": "seven_day", "pct": 24, "reset": None}],
             "read_at": ms(5400), "checked_at": ms(60), "at": ms(60)}      # numbers unchanged for 90 min, read again 1 min ago
        def build(v):
            d = mk({"usage.json": v, "lanes.json": {"at": NOW - 10, "issues": []}}); os.utime(d / "usage.json", (NOW, NOW)); return B.build(d, NOW)
        b = build(u)
        self.assertEqual(b["usage"]["read_age_min"], 1)                                   # the second read counts, not the old change
        self.assertEqual(b["input_at"]["usage"], NOW - 60)                                  # the panel's usage age
        self.assertEqual({x["key"]: x for x in b["tiles"]}["week"]["at"], NOW - 60)
        self.assertFalse({x["key"]: x for x in b["tiles"]}["week"].get("stale"))
        row = lambda bb: next(r for r in bb["health"] if r["key"] == "usage")
        self.assertEqual(row(b)["state"], "ok")                                            # was a false 'failing'
        # no checked_at (an older file): read_at is the fallback, so an old reading is still old
        old = build({k: v for k, v in u.items() if k != "checked_at"})
        self.assertEqual(old["usage"]["read_age_min"], 90); self.assertEqual(row(old)["state"], "failing")
        # a junk checked_at falls back to read_at, never crashes
        self.assertEqual(build({**u, "checked_at": "junk"})["usage"]["read_age_min"], 90)
        # a checked_at that is old too (the reader is really stuck) is old
        self.assertEqual(build({**u, "checked_at": ms(7200)})["usage"]["read_age_min"], 120)

    def test_1413_plan_is_lanes_allowed_busy_and_the_governor_line(self):
        d = mk({"governor.json": {"at": NOW - 30, "lanes": 2, "stop": False, "line": "2 lanes | rule: behind pace | week 29%", "week_projected": 66.4}, "lanes.json": {"at": NOW, "issues": [5]}})
        p = B.build(d, NOW)["plan"]
        self.assertEqual((p["allowed"], p["busy"], p["stop"], p["reason"], p["projected"]), (2, 1, False, "2 lanes | rule: behind pace | week 29%", 66))
        self.assertIsNone(B.build(mk({}), NOW)["plan"])
        self.assertIsNone(B.build(mk({"governor.json": {"at": NOW - 5000, "lanes": 2}}), NOW)["plan"], "an old governor file is unknown")
    def test_1413_running_rows_name_their_project(self):
        gh = {"ts": NOW, "open": [{"number": 7, "title": "g", "labels": [{"name": "core"}]}, {"number": 8, "title": "i", "labels": [{"name": "infra"}]}], "prs": []}
        b = B.build(mk({"gh_cache.json": gh, "lanes.json": {"at": NOW, "issues": [7, 8]}}), NOW)
        by = {r["n"]: r["project"] for r in b["running"]}
        game = next((p["name"] for p in b["projects"] if p["kind"] == "game"), None)
        if game: self.assertEqual(by[7], game)
        self.assertEqual(by[8], b["projects"][0]["name"])
    # ---- #2645: one lane count everywhere, express lanes named, over-cap alarm with the reason
    def _lanes3(self, n_express, working=(2619, 2626, 2642), local=()):
        op = [{"number": n, "title": f"t{n}", "labels": [{"name": "in-progress"}] + ([{"name": "express"}] if i < n_express else [])} for i, n in enumerate(working)]
        files = {"gh_cache.json": {"ts": NOW, "open": op, "prs": []}, "governor.json": {"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes"}}
        if local: files["lanes.json"] = {"at": NOW, "issues": list(local)}
        return mk(files)
    def test_2645_three_working_lanes_show_three_rows_and_one_count(self):
        orig = B._config_table; B._config_table = lambda: {"express_lanes": 4}
        try: b = B.build(self._lanes3(2, local=(2619,)), NOW)
        finally: B._config_table = orig
        self.assertEqual([r["n"] for r in b["running"]], [2619, 2626, 2642])
        self.assertEqual(b["lanes"]["issues"], [2619, 2626, 2642])
        p = b["plan"]; self.assertEqual((p["busy"], p["allowed"], p["express"], p["warn"]), (3, 2, 1, False))   # 3 working = allowed 2 + express 1
        self.assertNotIn("alarms", b)
    def test_2645_over_the_cap_is_said_in_the_plan_not_as_an_alarm(self):
        orig = B._config_table; B._config_table = lambda: {"express_lanes": 4}
        try: b = B.build(self._lanes3(0), NOW)
        finally: B._config_table = orig
        self.assertTrue(b["plan"]["warn"])
        self.assertEqual((b["plan"]["kinds"]["new"], b["plan"]["allowed"]), (3, 2)); self.assertNotIn("alarms", b)   # #3401: the over-the-cap alarm row is gone; the plan says it
    # ---- #2866: the cap covers only new work; waiting (PR waits), testing (review stage), other (fix stage) are counted apart
    def test_2866_lane_kinds_new_waiting_testing_other(self):
        d = mk({"gh_cache.json": {"ts": NOW, "open": [{"number": n, "title": f"t{n}", "labels": [{"name": "in-progress"}]} for n in (1, 2, 3, 4, 5)],
                                  "prs": [{"number": 90, "state": "OPEN", "body": "Fixes #2", "labels": [{"name": "owner-merge"}]}]},
                "governor.json": {"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes"}})
        (d / "stage-3").write_text("review"); (d / "stage-4").write_text("fix")
        b = B.build(d, NOW); p = b["plan"]
        self.assertEqual(p["kinds"], {"new": 2, "waiting": 1, "testing": 1, "other": 1})   # 1,5 new; 2 PR waits; 3 review; 4 fix
        self.assertEqual(p["busy"], 5)
        self.assertFalse(b["plan"]["warn"], "waiting / testing / other lanes are no 'over the cap'")
    def test_2866_over_the_cap_counts_only_new_work(self):
        d = mk({"gh_cache.json": {"ts": NOW, "open": [{"number": n, "title": "t", "labels": [{"name": "in-progress"}]} for n in (1, 2, 3)], "prs": []},
                "governor.json": {"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes"}})
        self.assertEqual(B.build(d, NOW)["plan"]["kinds"]["new"], 3)
    def test_2866_express_label_on_a_waiting_lane_does_not_hide_over_the_cap(self):
        op = [{"number": n, "title": "t", "labels": [{"name": "in-progress"}] + ([{"name": "express"}] if n == 4 else [])} for n in (1, 2, 3, 4)]
        d = mk({"gh_cache.json": {"ts": NOW, "open": op, "prs": [{"number": 90, "state": "OPEN", "body": "Fixes #4", "labels": [{"name": "owner-merge"}]}]},
                "governor.json": {"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes"}})
        orig = B._config_table; B._config_table = lambda: {"express_lanes": 4}
        try: b = B.build(d, NOW)
        finally: B._config_table = orig
        self.assertEqual((b["plan"]["kinds"]["new"], b["plan"]["kinds"]["waiting"], b["plan"]["express"]), (3, 1, 0))   # 4 waits: its express label counts for nothing
        self.assertTrue(b["plan"]["warn"])
    def test_2866_plan_carries_the_real_governor_floor(self):
        d = mk({"governor.json": {"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes"}, "lanes.json": {"at": NOW, "issues": []}})
        orig = B._config_table; B._config_table = lambda: {"governor_floor": 1}
        try: self.assertEqual(B.build(d, NOW)["plan"]["floor"], 1)
        finally: B._config_table = orig
    def test_2867_owner_worker_rows_get_their_issues_project(self):
        gh = {"ts": NOW, "open": [{"number": 9001, "title": "g", "labels": [{"name": "core"}]}, {"number": 9002, "title": "i", "labels": [{"name": "infra"}]}], "prs": []}
        row = lambda n: {"kind": "owner-worker", "name": f"owner-task-{n}", "issue": n, "where": "local", "pr": None, "state": "running"}
        b = B.build(mk({"gh_cache.json": gh, "owner_task.json": {"at": NOW, "panel_rows": [row(9001), row(9002)]}}), NOW)
        by = {r["issue"]: r["project"] for r in b["owner_workers"]["rows"]}
        by_run = {r["n"]: r["project"] for r in B.build(mk({"gh_cache.json": gh, "lanes.json": {"at": NOW, "issues": [9001, 9002]}}), NOW)["running"]}
        self.assertEqual(by, by_run)   # the same rule as the running rows
        self.assertNotEqual(by[9001], by[9002])
    def test_2645_a_pr_waiting_on_ci_row_is_marked_ci(self):
        gh = {"ts": NOW, "open": [{"number": 5, "title": "x", "labels": [{"name": "in-progress"}]}], "prs": [{"number": 50, "state": "OPEN", "headRefName": "lane/5", "statusCheckRollup": [{"state": "PENDING"}], "labels": []}]}
        b = B.build(mk({"gh_cache.json": gh}), NOW)
        self.assertEqual(b["running"][0]["state"], "ci")
    def test_5219_a_pr_on_a_suffixed_lane_branch_belongs_to_its_issue(self):
        gh = {"ts": NOW, "open": [{"number": 5, "title": "x", "labels": [{"name": "in-progress"}]}],
              "prs": [{"number": 50, "state": "OPEN", "url": U + "/pull/50", "headRefName": "lane/5-part", "body": "Part of #5", "statusCheckRollup": [{"state": "PENDING"}], "labels": []}]}
        row = B.build(mk({"gh_cache.json": gh, "lanes.json": {"at": NOW, "issues": [5]}}), NOW)["running"][0]
        self.assertEqual((row["state"], row["pr"]), ("ci", {"n": 50, "url": U + "/pull/50"}))
    def test_3402_the_24h_strip_is_drawn_from_the_journal_samples(self):
        import journal_events as JE
        d = mk({"lanes.json": {"at": NOW + 10**7, "issues": [1]}})
        JE.record_sample(d, NOW - 300, why="governor", workers=2, allowed=4, can_start=1, waits_you=0, open_blocked=1, prs=3, merged=1, problems=0)
        JE.record_sample(d, NOW - 3600, why="governor", workers=3, allowed=4, can_start=0, waits_you=0, open_blocked=2, prs=3, merged="unknown", problems=1)
        B.write(d, d / "board.json", NOW)
        h = json.loads((d / "board.json").read_text())["history"]
        self.assertEqual(len(h), 96); self.assertLess(h[0]["at"], h[-1]["at"])
        hn = next(x for x in h if x["at"] <= NOW - 300 < x["at"] + B.STRIP_STEP_S)
        self.assertEqual((hn["running"], hn["allowed"], hn["can_start"], hn["blocked"], hn["merges"], hn["unknown"]), (2, 4, 1, 1, 1, 0))
        hr = next(x for x in h if x["at"] <= NOW - 3600 < x["at"] + B.STRIP_STEP_S)
        self.assertEqual((hr["running"], hr["problem"], hr["unknown"]), (3, 1, 1), "an unknown count in the bucket sets the unknown flag")
        gap = h[40]
        self.assertEqual([gap[k] for k in ("running", "allowed", "can_start", "blocked", "merges", "problem")], [None] * 6)
        self.assertEqual(gap["unknown"], 1, "no samples = no data, never the last value")
    def test_3402_the_board_keeps_no_history_points_of_its_own(self):
        d = mk({"lanes.json": {"at": NOW + 10**7, "issues": [1]}})
        B.write(d, d / "board.json", NOW)
        self.assertTrue(all(x["running"] is None and x["unknown"] == 1 for x in json.loads((d / "board.json").read_text())["history"]), "no samples: every point is no data")
        self.assertFalse(hasattr(B, "_history") or hasattr(B, "HIST_MAX"), "the old history code is gone")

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
        # broken python3 first, a working python further on, no override: must install with the working one
        home, e = self.env(broken_first=False)
        bindir = Path(tempfile.mkdtemp())
        (bindir / "python3").write_text("#!/bin/sh\nexit 126\n"); (bindir / "python3").chmod(0o755)
        (bindir / "python").symlink_to(sys.executable)
        e["PATH"] = str(bindir) + os.pathsep + e["PATH"]; e.pop("BOARD_PYTHON", None)
        r = self.run_sh(e); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("factory-board", (home / "layouts" / "factory.json").read_text())

    def test_space_in_board_python_hints_at_py3(self):
        home, e = self.env(BOARD_PYTHON="/no such dir/python")
        r = self.run_sh(e)
        self.assertNotEqual(r.returncode, 0); self.assertIn("py -3", r.stderr); self.assertIn("space", r.stderr)
        self.assertFalse((home / "mods").exists())

class Credit(unittest.TestCase):
    """#1464: the API credit block of board.json."""
    DAY = 86400
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.env = dict(os.environ)
        self.grants = self.d / "grants.json"; self.key = self.d / "key"; os.environ["OREN_API_CREDIT_FILE"] = str(self.grants); os.environ["OREN_API_KEY_FILE"] = str(self.key)
        self.bf = self.d / "budget.json"; os.environ["OREN_CREDIT_BUDGET_FILE"] = str(self.bf)   # #1777: dummy numbers in a temp file
        self.runs = self.d / "runs"; self.runs.mkdir()
    def tearDown(self): os.environ.clear(); os.environ.update(self.env)
    def day(self, n): return time.strftime("%Y-%m-%d", time.gmtime(NOW + n * self.DAY))
    def put(self, f): self.grants.write_text(json.dumps(f), encoding="utf-8")
    def test_owner_local_config_wins(self):
        """#1837: the owner's switches live in config.local.toml next to config.toml; the board reads them like the runner does."""
        cf = self.d / "config.toml"; cf.write_text("[credit_review]\nenabled = false\nautoreload_off_confirmed = false\nmax_turns = 60\n", encoding="utf-8")
        os.environ["OREN_CREDIT_CONFIG"] = str(cf)
        self.assertEqual(B._lane_state(self.runs, B._config_table(), None, NOW)[0], "off")
        (self.d / "config.local.toml").write_text("[credit_review]\nenabled = true\nautoreload_off_confirmed = true\n", encoding="utf-8")
        self.assertEqual(B._config_table()["credit_review"], {"enabled": True, "autoreload_off_confirmed": True, "max_turns": 60})
        self.assertNotEqual(B._lane_state(self.runs, B._config_table(), None, NOW)[0], "off")
    def ledger(self, rows): (self.runs / "credit_review_ledger.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    def credit(self, cfg=None): return B._credit(self.runs, NOW, cfg if cfg is not None else {})
    def test_no_file_is_unknown_not_zero(self):
        c = self.credit(); self.assertIsNone(c["grants"]); self.assertIsNone(c["next_grant"]); self.assertEqual(c["lane"], "not built")
    def test_estimate_per_grant_israel_time_and_days_left(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(5), "from": self.day(-25)}, {"usd": 20, "expires": self.day(36), "from": self.day(6)}], "next_grant": self.day(6)})
        self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 1.5}, {"ts": NOW - 7200, "status": "ok", "cost_usd": 2.0}, {"ts": NOW - 60, "status": "credit", "cost_usd": 0.5, "compare": True}])
        c = self.credit()
        self.assertEqual((c["reviews"], c["spent"]), (2, 4.0))
        g = c["grants"]; self.assertEqual([x["left"] for x in g], [16.0, 20.0]); self.assertEqual([x["days_left"] for x in g], [6, 37])
        self.assertRegex(g[0]["expires"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(c["next_in_days"], 6)
    def test_1772_credit_x_of_y_today_last_review(self):
        t0 = B._midnight(NOW)
        self.put({"grants": [{"usd": 20, "expires": self.day(5), "from": self.day(-25)}, {"usd": 20, "expires": self.day(36), "from": self.day(6)}]})
        self.ledger([{"ts": t0 - 100, "status": "ok", "cost_usd": 9.0}, {"ts": NOW - 7200, "status": "ok", "cost_usd": 1.5}, {"ts": NOW - 3600, "status": "unread", "cost_usd": 0.5},
                     {"ts": NOW - 60, "status": "credit", "cost_usd": 0.25, "compare": True}])
        c = self.credit()
        self.assertEqual((c["cap"], c["spent_of_cap"]), (40.0, 11.25))
        self.assertEqual(c["today_usd"], 2.25)
        self.assertEqual((c["today_ok"], c["today_unread"]), (1, 1))
        self.assertEqual(c["last"]["status"], "unread"); self.assertRegex(c["last"]["at_local"], r"^\d\d:\d\d$")
        self.assertIsNone(c["balance"])   # #1777: the balance comes only from the budget file, never from the grants
    def test_1870_job_rows_are_spend_not_reviews(self):
        """#1870: a credit-lane job (a `job` field in the ledger) adds to the spend but is never a review: not in the review count, today ok / unread or the last review."""
        t0 = B._midnight(NOW)
        self.put({"grants": [{"usd": 20, "expires": self.day(5), "from": self.day(-25)}]})
        self.ledger([{"ts": NOW - 7200, "status": "ok", "cost_usd": 1.5}, {"ts": NOW - 3600, "status": "unread", "cost_usd": 0.5},
                     {"ts": NOW - 60, "status": "incomplete", "cost_usd": 2.0, "job": "kid_text", "issue": 0}, {"ts": NOW - 30, "status": "ok", "cost_usd": 1.0, "job": "docs_drift", "issue": 0}])
        c = self.credit()
        self.assertEqual((c["reviews"], c["spent"], c["today_usd"]), (1, 5.0, 5.0))
        self.assertEqual((c["today_ok"], c["today_unread"]), (1, 1)); self.assertEqual(c["last"]["status"], "unread")
    def budget(self, f): self.bf.write_text(json.dumps(f), encoding="utf-8")
    def iso(self, t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    def test_1777_balance_is_snapshot_minus_spend_since_snapshot(self):
        self.budget({"monthly_credit_usd": 50, "next_refill": self.day(10), "balance_snapshot_usd": 30, "snapshot_time": self.iso(NOW - 7200)})
        self.ledger([{"ts": NOW - 9000, "status": "ok", "cost_usd": 4.0},               # before the snapshot: already inside it
                     {"ts": NOW - 3600, "status": "ok", "cost_usd": 1.5}, {"ts": NOW - 60, "status": "ok", "cost_usd": 0.25}])
        self.assertEqual(self.credit()["balance"], 28.25)
    def test_1951_job_spend_moves_the_balance_and_snapshot_age_is_reported(self):
        """#1951: credit-lane job rows (a `job` field) are subtracted from the snapshot, and the credit block says how old the snapshot is (hours)."""
        self.budget({"monthly_credit_usd": 50, "next_refill": self.day(10), "balance_snapshot_usd": 30, "snapshot_time": self.iso(NOW - 30 * 3600)})
        self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 1.0, "job": "kid_text", "issue": 0}])
        c = self.credit(); self.assertEqual(c["balance"], 29.0); self.assertEqual(c["snapshot_age_h"], 30)
        self.budget({"monthly_credit_usd": 50}); self.assertIsNone(self.credit()["snapshot_age_h"])
    def test_2226_days_left_at_pace(self):
        """#2226: balance / spend of the last 24 h = days until empty; no burn or no balance or no ledger = None (never infinity)."""
        self.budget({"monthly_credit_usd": 50, "next_refill": self.day(10), "balance_snapshot_usd": 30, "snapshot_time": self.iso(NOW - 7200)})
        self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 2.0}, {"ts": NOW - 30 * 3600, "status": "ok", "cost_usd": 9.0}])
        c = self.credit(); self.assertEqual(c["balance"], 28.0); self.assertEqual(c["spent_24h"], 2.0); self.assertEqual(c["days_left_at_pace"], 14.0)
        self.ledger([{"ts": NOW - 30 * 3600, "status": "ok", "cost_usd": 9.0}])          # zero burn in 24 h
        c = self.credit(); self.assertEqual(c["spent_24h"], 0.0); self.assertIsNone(c["days_left_at_pace"])
        self.ledger([]); self.assertIsNone(self.credit()["days_left_at_pace"])             # missing ledger
        self.bf.unlink(); self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 2.0}]); self.assertIsNone(self.credit()["days_left_at_pace"])   # no balance
    def test_1777_balance_resets_on_the_refill_date_and_the_next_one_moves_a_month(self):
        self.budget({"monthly_credit_usd": 50, "next_refill": self.day(-1), "balance_snapshot_usd": 3, "snapshot_time": self.iso(NOW - 5 * self.DAY)})
        self.ledger([{"ts": NOW - 4 * self.DAY, "status": "ok", "cost_usd": 1.0},      # before the refill: gone with the old balance
                     {"ts": NOW - 3600, "status": "ok", "cost_usd": 2.0}])             # after it: comes off the new 50
        c = self.credit(); self.assertEqual(c["balance"], 48.0)
        self.assertGreater(c["next_refill_days"], 25)
    def test_1801_snapshot_taken_after_the_refill_date_is_not_reset(self):
        """#1801: next_refill is already past but the snapshot was taken AFTER it (it already holds the refill): left = snapshot - spend since it, not the monthly credit."""
        self.budget({"monthly_credit_usd": 5, "next_refill": self.day(-1), "balance_snapshot_usd": 40, "snapshot_time": self.iso(NOW - 7200)})
        self.ledger([{"ts": NOW - 3 * 3600, "status": "ok", "cost_usd": 9.0}, {"ts": NOW - 3600, "status": "ok", "cost_usd": 1.5}])
        c = self.credit(); self.assertEqual(c["balance"], 38.5)
        self.assertGreater(c["next_refill_days"], 25)   # the refill still moves one month on
    def test_1801_snapshot_time_without_offset_or_with_fraction_is_read(self):
        for st in (time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - 7200)), time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(NOW - 7200)),
                   time.strftime("%Y-%m-%dT%H:%M:%S.123Z", time.gmtime(NOW - 7200))):
            self.budget({"monthly_credit_usd": 50, "next_refill": self.day(10), "balance_snapshot_usd": "30.5", "snapshot_time": st})
            self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 1.5}])
            b = self.credit()["balance"]; self.assertIsNotNone(b, st); self.assertLess(b, 30.5)
    def test_1801_unreadable_budget_file_is_unknown_not_zero(self):
        self.bf.write_text("[1, 2]", encoding="utf-8"); self.assertIsNone(self.credit()["balance"])
        self.budget({"monthly_credit_usd": 50, "balance_snapshot_usd": 30, "snapshot_time": "garbage"}); self.assertIsNone(self.credit()["balance"])
    def test_1777_balance_unknown_without_the_file_or_with_a_broken_one(self):
        self.assertIsNone(self.credit()["balance"])
        self.bf.write_text("{bad", encoding="utf-8"); self.assertIsNone(self.credit()["balance"])
        self.budget({"monthly_credit_usd": 50}); self.assertIsNone(self.credit()["balance"])   # no snapshot and no refill date: nothing to compute from
    def test_1772_credit_no_grant_file_cap_and_balance_unknown(self):
        self.ledger([{"ts": NOW - 60, "status": "ok", "cost_usd": 1.0}])
        c = self.credit()
        self.assertIsNone(c["cap"]); self.assertIsNone(c["balance"]); self.assertEqual(c["today_usd"], 1.0)
        self.ledger([]); self.assertIsNone(self.credit()["last"])
    def test_1772_frozen_flag(self):
        d = mk({}); self.assertFalse(B.build(d, NOW)["frozen"])
        (Path(d) / "frozen").write_text("1"); self.assertTrue(B.build(d, NOW)["frozen"])
    def test_israel_offset_for_a_date(self):
        self.put({"grants": [{"usd": 5, "expires": "2027-01-15"}]})
        self.assertEqual(B._credit(self.runs, B._day_epoch("2027-01-10"), {})["grants"][0]["expires"], "2027-01-15 23:59")   # winter = UTC+2; end of that Israel day
    def test_console_correction_replaces_the_estimate(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(5), "left_usd": 10, "left_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 7200))}]})
        self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 1.5}, {"ts": NOW - 9000, "status": "ok", "cost_usd": 3.0}])
        self.assertEqual(self.credit()["grants"][0]["left"], 8.5)   # only spend after left_at comes off
        B.credit_set(7, NOW); self.assertEqual(json.loads(self.grants.read_text())["grants"][0]["left_usd"], 7.0)
        self.assertEqual(self.credit()["grants"][0]["left"], 7.0)   # the new Console figure; older spend is already inside it
    def test_new_cycle_starts_by_itself_and_leftover_drops(self):
        self.put({"monthly_usd": 20, "next_grant": self.day(-1), "grants": [{"usd": 20, "expires": self.day(-2)}]})
        c = self.credit(); self.assertEqual(len(c["grants"]), 1); self.assertEqual(c["grants"][0]["usd"], 20.0)   # the expired one is gone, the new one is there
        self.assertGreater(c["grants"][0]["days_left"], 25); self.assertGreater(c["next_in_days"], 25)
    def test_credit_set_after_the_first_automatic_cycle(self):
        """#1464 review: an expired grant + a past next_grant (the board shows the automatic one): credit-set must roll the file forward, not stop."""
        self.put({"monthly_usd": 20, "next_grant": self.day(-1), "grants": [{"usd": 20, "expires": self.day(-2)}]})
        self.assertEqual(self.credit()["grants"][0]["left"], 20.0)
        B.credit_set(12, NOW)
        f = json.loads(self.grants.read_text()); self.assertEqual(len(f["grants"]), 2); self.assertGreater(B._day_epoch(f["next_grant"]), NOW)
        c = self.credit(); self.assertEqual(len(c["grants"]), 1); self.assertEqual(c["grants"][0]["left"], 12.0)   # the Console figure
        self.assertGreater(c["next_in_days"], 25)
        B.credit_set(9, NOW); self.assertEqual(len(json.loads(self.grants.read_text())["grants"]), 2)             # a second run does not add another
        self.assertEqual(self.credit()["grants"][0]["left"], 9.0)
    def test_credit_set_with_no_grant_at_all_still_stops(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(-2)}]})
        with self.assertRaises(SystemExit): B.credit_set(5, NOW)
    def test_automatic_grant_ends_at_2359_like_a_hand_entered_one(self):
        self.put({"monthly_usd": 20, "next_grant": "2026-12-15"})
        c = B._credit(self.runs, B._day_epoch("2026-12-20"), {}); self.assertEqual(c["grants"][0]["expires"], "2027-01-14 23:59")
    def test_each_spend_counts_once_against_the_grant_that_expires_first(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(5), "from": self.day(-25)}, {"usd": 20, "expires": self.day(36), "from": self.day(-2)}]})
        self.ledger([{"ts": NOW - 3600, "status": "ok", "cost_usd": 4.0}])
        self.assertEqual([x["left"] for x in self.credit()["grants"]], [16.0, 20.0])
    def test_unused_warning(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(4), "from": self.day(-26)}]})
        self.assertIn("יפוגו בלי שימוש", self.credit()["warn"])
        self.put({"grants": [{"usd": 40, "expires": self.day(4), "from": self.day(-26)}]})
        self.ledger([{"ts": NOW - self.DAY, "status": "ok", "cost_usd": 28.0}])   # left 12, pace 4 a day -> 16 over 4 days: it will be used
        self.assertIsNone(self.credit()["warn"])
    def test_no_warning_far_from_expiry(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(25)}]}); self.assertIsNone(self.credit()["warn"])
    def test_lane_states(self):
        self.put({"grants": [{"usd": 20, "expires": self.day(25)}]})
        on = {"credit_review": {"enabled": True, "autoreload_off_confirmed": True}}
        self.assertEqual(self.credit({})["lane"], "not built")
        self.assertEqual(self.credit({"credit_review": {"enabled": False}})["lane"], "off")
        self.assertEqual(self.credit({"credit_review": {"enabled": True, "autoreload_off_confirmed": False}})["lane"], "off")
        self.assertEqual(self.credit(on)["lane"], "key problem")                      # no key file
        self.key.write_text("SECRET-KEY-TEXT", encoding="utf-8"); self.assertEqual(self.credit(on)["lane"], "on")
        (self.runs / "credit_review.json").write_text(json.dumps({"key_bad": "1:2"}), encoding="utf-8"); self.assertEqual(self.credit(on)["lane"], "key problem")
        (self.runs / "credit_review.json").write_text(json.dumps({"used_up_at": NOW - 5}), encoding="utf-8"); self.assertEqual(self.credit(on)["lane"], "credit used up")
        (self.runs / "credit_review.json").unlink()
        self.assertEqual(self.credit({"credit_review": {**on["credit_review"], "key_expires": self.day(-1)}})["lane"], "key problem")
        self.ledger([{"ts": NOW - 60, "status": "ok", "cost_usd": 25.0}]); self.assertEqual(self.credit(on)["lane"], "credit used up")   # estimated left is 0
    def test_key_is_never_read_or_exposed(self):
        self.key.write_text("SECRET-KEY-TEXT", encoding="utf-8"); self.put({"grants": [{"usd": 20, "expires": self.day(25)}]})
        reads = []; orig = Path.read_text
        def spy(p, *a, **k):
            reads.append(str(p)); return orig(p, *a, **k)
        Path.read_text = spy
        try: out = json.dumps(B.build(self.runs, NOW))
        finally: Path.read_text = orig
        self.assertNotIn(str(self.key), reads); self.assertNotIn("SECRET-KEY-TEXT", out)
    def test_build_carries_credit(self):
        self.assertIn("credit", B.build(self.runs, NOW))

# ---- #1362 board topics: one small config, fed by push or a watcher, stale feeds say so. Synthetic names only.
import board_topics as TP

class TopicsT(unittest.TestCase):
    def setUp(self):
        self.runs = Path(tempfile.mkdtemp()); self.cfgdir = Path(tempfile.mkdtemp())
        self.cfg = self.cfgdir / "topics.json"; self.local = self.cfgdir / "local.json"
    def conf(self, topics, local=None, stale=15):
        self.cfg.write_text(json.dumps({"stale_min": stale, "topics": topics}), encoding="utf-8")
        if local is not None: self.local.write_text(json.dumps({"topics": local}), encoding="utf-8")
        return TP.load_config(self.cfg, self.local)
    def rows(self, topics, now=NOW, projects=None, moving="ok", **kw):
        return {r["id"]: r for r in TP.build(self.runs, now, topics, projects or [], moving, "https://example.test/r", **kw)}

    def test_shipped_config_has_game_factory_console_and_no_private_names(self):
        t = TP.load_config(Path(__file__).with_name("topics.json"), self.local)
        self.assertEqual([x["id"] for x in t], ["game", "factory", "console"])
        self.assertTrue(all(x.get("title") for x in t))
    def test_local_config_adds_and_replaces_topics(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}, {"id": "b", "title": "B", "source": "push"}],
                      local=[{"id": "b", "title": "B2", "source": "push"}, {"id": "c", "title": "C", "source": "push"}])
        self.assertEqual([(x["id"], x["title"]) for x in t], [("a", "A"), ("b", "B2"), ("c", "C")])
        self.local.write_text(json.dumps({"topics": [{"id": "a", "remove": True}]}), encoding="utf-8")
        self.assertEqual([x["id"] for x in TP.load_config(self.cfg, self.local)], ["b"])
    def test_bad_entries_are_skipped_and_a_broken_local_file_is_ignored(self):
        t = self.conf([{"id": "ok", "title": "Ok", "source": "push"}, {"id": "Bad Id", "title": "x", "source": "push"}, {"id": "n", "source": "push"},
                       {"id": "w", "title": "W", "source": "nonsense"}])
        self.assertEqual([x["id"] for x in t], ["ok"])
        self.local.write_text("{not json", encoding="utf-8"); self.assertEqual([x["id"] for x in TP.load_config(self.cfg, self.local)], ["ok"])
    def test_push_then_row_shows_status_in_words_and_link(self):
        t = self.conf([{"id": "console", "title": "Console", "source": "push", "url": "https://example.test/console"}])
        TP.push(self.runs, "console", "mirror ok", tone="ok", now=NOW - 60)
        r = self.rows(t)["console"]
        self.assertEqual((r["status"], r["tone"], r["url"], r["stale"]), ("mirror ok", "done", "https://example.test/console", False))
    def test_push_can_set_its_own_link_and_rejects_non_https(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}])
        TP.push(self.runs, "a", "fine", url="http://x.test", now=NOW); self.assertEqual(self.rows(t)["a"]["url"], "")
        TP.push(self.runs, "a", "fine", url="https://x.test/y", now=NOW); self.assertEqual(self.rows(t)["a"]["url"], "https://x.test/y")
    def test_topic_with_no_data_says_why_never_a_question_mark(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}])
        r = self.rows(t)["a"]
        self.assertEqual((r["status"], r["tone"]), ("no status pushed yet", "unknown")); self.assertNotIn("?", r["status"])
    def test_stale_feed_says_so_and_keeps_last_words(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}], stale=15)
        TP.push(self.runs, "a", "all quiet", tone="ok", now=NOW - 20 * 60)
        r = self.rows(t)["a"]
        self.assertTrue(r["stale"]); self.assertEqual(r["tone"], "unknown")
        self.assertEqual(r["status"], "stale: no update for 20 min (last: all quiet)")
        TP.push(self.runs, "a", "all quiet", tone="ok", now=NOW - 14 * 60); self.assertFalse(self.rows(t)["a"]["stale"])
    def test_per_topic_stale_limit(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push", "stale_min": 120}], stale=15)
        TP.push(self.runs, "a", "slow feed", now=NOW - 60 * 60); self.assertFalse(self.rows(t)["a"]["stale"])
    def test_unreadable_feed_file_is_unknown_not_a_crash(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}])
        (self.runs / "topics").mkdir(); (self.runs / "topics" / "a.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.rows(t)["a"]["status"], "status file unreadable")
    def test_project_topic_from_board_counts_link_and_stuck_colour_never_pushes_the_owner(self):
        t = self.conf([{"id": "game", "title": "Game", "source": "project:toy"}])
        proj = [{"name": "toy", "kind": "game", "issues": 4, "prs": 2}]
        r = self.rows(t, projects=proj)["game"]
        self.assertEqual((r["status"], r["tone"], r["url"], r["needs_owner"]), ("2 PRs and 4 issues open", "plain", "https://example.test/r", False))
        r = self.rows(t, projects=proj, moving="red")["game"]
        self.assertEqual((r["tone"], r["needs_owner"]), ("stuck", False)); self.assertIn("stuck", r["status"])   # #891 progress alarm tells the owner, not the board
        sent = []
        self.assertEqual(TP.notify_changes(self.runs, [r], lambda m: sent.append(m) or 1), 0); self.assertEqual(sent, [])
    def test_project_topic_without_data_or_registry_row_says_why(self):
        t = self.conf([{"id": "game", "title": "Game", "source": "project:toy"}])
        self.assertEqual(self.rows(t, projects=[{"name": "toy", "kind": "game", "issues": None, "prs": None}])["game"]["status"], "no GitHub data: the cache is old")
        self.assertEqual(self.rows(t, projects=[])["game"]["status"], "no such project in the registry")
    def test_folder_watcher_is_read_only_and_pushes_feed(self):
        t = self.conf([{"id": "other", "title": "Other", "source": "folder", "path": "/synthetic/dir"}])
        calls = []
        def run(cmd, **k):
            calls.append(cmd)
            out = " M a.txt\n?? b.txt\n" if "status" in cmd else "2 hours ago"
            return subprocess.CompletedProcess(cmd, 0, out, "")
        TP.watch(self.runs, t, NOW, run=run, isdir=lambda p: True)
        r = self.rows(t)["other"]
        self.assertEqual((r["status"], r["tone"]), ("2 changed files, last commit 2 hours ago", "plain"))
        self.assertTrue(all(c[0] == "git" and ("status" in c or "log" in c) for c in calls), calls)   # only read commands
        self.assertFalse(any(x in c for c in calls for x in ("add", "commit", "checkout", "reset", "pull", "fetch", "push")))
    def test_folder_watcher_missing_folder_and_git_failure_say_why(self):
        t = self.conf([{"id": "other", "title": "Other", "source": "folder", "path": "/synthetic/dir"}])
        TP.watch(self.runs, t, NOW, isdir=lambda p: False); self.assertEqual(self.rows(t)["other"]["status"], "folder not found on this PC")
        TP.watch(self.runs, t, NOW, isdir=lambda p: True, run=lambda c, **k: subprocess.CompletedProcess(c, 128, "", "fatal")); self.assertEqual(self.rows(t)["other"]["status"], "git could not read the folder")
    def test_watcher_feed_goes_stale_when_the_watcher_stops(self):
        t = self.conf([{"id": "other", "title": "Other", "source": "folder", "path": "/synthetic/dir"}])
        TP.watch(self.runs, t, NOW - 30 * 60, isdir=lambda p: True, run=lambda c, **k: subprocess.CompletedProcess(c, 0, "", ""))
        self.assertTrue(self.rows(t)["other"]["stale"])
    def test_owner_is_told_once_per_change_without_asking(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}])
        sent = []
        def send(m): sent.append(m); return 1
        TP.push(self.runs, "a", "merge stuck for #5", tone="bad", owner=True, now=NOW)
        rows = TP.build(self.runs, NOW, t, [], "ok", "")
        self.assertEqual(TP.notify_changes(self.runs, rows, send), 1)
        self.assertEqual(TP.notify_changes(self.runs, rows, send), 0)             # same state: no second message
        self.assertEqual(len(sent), 1); self.assertIn("A", sent[0]); self.assertIn("merge stuck for #5", sent[0])
        TP.push(self.runs, "a", "merge stuck for #6", tone="bad", owner=True, now=NOW)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW, t, [], "ok", ""), send), 1)   # a new change: told again
        TP.push(self.runs, "a", "fine", tone="ok", now=NOW)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW, t, [], "ok", ""), send), 0)
        TP.push(self.runs, "a", "merge stuck for #6", tone="bad", owner=True, now=NOW)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW, t, [], "ok", ""), send), 1)   # went back to fine, then stuck again
    def test_stale_or_no_data_gap_does_not_tell_the_owner_the_same_thing_twice(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}], stale=15)
        sent = []
        def send(m): sent.append(m); return 1
        TP.push(self.runs, "a", "merge stuck", tone="bad", owner=True, now=NOW)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW, t, [], "ok", ""), send), 1)
        stale = TP.build(self.runs, NOW + 20 * 60, t, [], "ok", ""); self.assertTrue(stale[0]["stale"])
        self.assertEqual(TP.notify_changes(self.runs, stale, send), 0)          # the feed went stale: nothing new, state kept
        TP.push(self.runs, "a", "merge stuck", tone="bad", owner=True, now=NOW + 21 * 60)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW + 21 * 60, t, [], "ok", ""), send), 0)   # same words after the gap
        (self.runs / "topics" / "a.json").unlink()
        nod = TP.build(self.runs, NOW + 22 * 60, t, [], "ok", ""); self.assertTrue(nod[0]["no_data"])
        self.assertEqual(TP.notify_changes(self.runs, nod, send), 0)
        TP.push(self.runs, "a", "merge stuck", tone="bad", owner=True, now=NOW + 23 * 60)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW + 23 * 60, t, [], "ok", ""), send), 0)   # same words after a no-data gap
        self.assertEqual(len(sent), 1)
        TP.push(self.runs, "a", "fine", tone="ok", now=NOW + 24 * 60)                # a fresh row that no longer needs him: forgotten
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW + 24 * 60, t, [], "ok", ""), send), 0)
        TP.push(self.runs, "a", "merge stuck", tone="bad", owner=True, now=NOW + 25 * 60)
        self.assertEqual(TP.notify_changes(self.runs, TP.build(self.runs, NOW + 25 * 60, t, [], "ok", ""), send), 1)
    def test_project_no_data_gap_keeps_the_told_state(self):
        t = self.conf([{"id": "g", "title": "G", "source": "project:toy"}])
        r = self.rows(t, projects=[{"name": "toy", "kind": "game", "issues": None, "prs": None}])["g"]
        self.assertTrue(r["no_data"]); self.assertFalse(r["needs_owner"])
        self.assertFalse(self.rows(t, projects=[{"name": "toy", "kind": "game", "issues": 1, "prs": 1}])["g"]["no_data"])
    def test_failed_send_is_retried_next_tick(self):
        t = self.conf([{"id": "a", "title": "A", "source": "push"}])
        TP.push(self.runs, "a", "x", tone="bad", owner=True, now=NOW); rows = TP.build(self.runs, NOW, t, [], "ok", "")
        self.assertEqual(TP.notify_changes(self.runs, rows, lambda m: 0), 0)
        self.assertEqual(TP.notify_changes(self.runs, rows, lambda m: 1), 1)
    def test_cli_push_and_check(self):
        env = {**os.environ, "OREN_BOARD_RUNS": str(self.runs)}
        out = subprocess.run([sys.executable, str(Path(__file__).with_name("board_topics.py")), "push", "console", "mirror ok", "--tone", "ok"], env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr); self.assertTrue((self.runs / "topics" / "console.json").is_file())
        bad = subprocess.run([sys.executable, str(Path(__file__).with_name("board_topics.py")), "push", "console", "x", "--bogus"], env=env, capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
    def test_cli_list_shows_shipped_project_topics_from_the_registry(self):
        runs = mk({"gh_cache.json": {"ts": NOW, "open": [], "prs": [], "open_complete": True}})
        rows = {r["id"]: r["status"] for r in TP.list_rows(runs, NOW)}
        self.assertEqual(list(rows), ["game", "factory", "console"])
        self.assertNotIn("no such project", rows["game"]); self.assertNotIn("no such project", rows["factory"])
        env = {**os.environ, "OREN_BOARD_RUNS": str(runs), "OREN_BOARD_TOPICS_LOCAL": str(runs / "none.json")}
        out = subprocess.run([sys.executable, str(Path(__file__).with_name("board_topics.py")), "list"], env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr); self.assertNotIn("no such project", out.stdout); self.assertIn("factory:", out.stdout)
    def test_board_json_carries_topics_and_never_crashes_the_writer(self):
        runs = mk({"gh_cache.json": {"ts": NOW, "open": [], "prs": [], "open_complete": True}})
        b = B.build(runs, NOW)
        self.assertEqual([x["id"] for x in b["topics"]], ["game", "factory", "console"])
        self.assertEqual(b["topics"][2]["status"], "no status pushed yet")
    def test_writer_tells_the_owner_once_and_only_when_a_notify_is_given(self):
        runs = mk({}); out = runs / "board.json"; sent = []
        def send(m): sent.append(m); return 1
        TP.push(runs, "console", "mirror broken", tone="bad", owner=True, now=NOW)
        B.write(runs, out, NOW); self.assertEqual(sent, [])                      # the one-off CLI tells nobody
        B.write(runs, out, NOW, None, send); B.write(runs, out, NOW + 60, None, send)
        self.assertEqual(len(sent), 1); self.assertIn("mirror broken", sent[0])
        self.assertEqual({t["id"]: t["needs_owner"] for t in json.loads(out.read_text(encoding="utf-8"))["topics"]}["console"], True)
    def test_stuck_text_has_no_counts_so_the_owner_is_not_told_again_for_every_new_pr(self):
        t = self.conf([{"id": "factory", "title": "F", "source": "project:infra"}])
        a = self.rows(t, projects=[{"name": "infra", "kind": "infra", "issues": 4, "prs": 2}], moving="red")["factory"]["status"]
        b = self.rows(t, projects=[{"name": "infra", "kind": "infra", "issues": 9, "prs": 3}], moving="red")["factory"]["status"]
        self.assertEqual(a, b)
    def test_watchdog_feeds_the_console_topic_and_passes_the_owner_push(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
        import watchdog as W
        old = W.R.RUNS; W.R.RUNS = self.runs
        try: W.topic_push("console", "mirror working", "ok")
        finally: W.R.RUNS = old
        self.assertEqual(json.loads((self.runs / "topics" / "console.json").read_text(encoding="utf-8"))["status"], "mirror working")
        src = (Path(__file__).resolve().parents[2] / "runner" / "watchdog.py").read_text(encoding="utf-8")
        self.assertIn("board.write(R.RUNS, R.RUNS / \"board.json\", None, R.pid_alive, owner_push.send, windows=_windows_or_none(), alarm=names_alarm_send, view_log=log)", src)
    def test_skill_explains_add_change_remove(self):
        s = (Path(__file__).resolve().parents[2].parent / ".claude" / "skills" / "board-topics" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(s.startswith("---\nname: board-topics"))
        for w in ("topics.json", "board_topics.json", "Add a topic", "Change a topic", "Remove a topic", "Reorder", "board_topics.py push", "folder", "stale"): self.assertIn(w, s, w)

    def test_missing_names_alarm_after_30_min(self):
        """#2413: a listed issue with no cached title is counted; the alarm text comes only after 30 min of the gap; the since-time is kept between writes."""
        runs = mk({"lanes.json": {"at": NOW, "issues": [5]}})
        out = runs / "board.json"
        b = B._name_gap(out, B.build(runs, NOW))
        self.assertEqual(b["names"]["missing"], 1); self.assertEqual(b["names"]["since"], NOW); self.assertEqual(B.names_alarm(b), "")
        out.write_text(json.dumps(b), encoding="utf-8")
        (runs / "lanes.json").write_text(json.dumps({"at": NOW + 1900, "issues": [5]}), encoding="utf-8")
        later = B._name_gap(out, {**B.build(runs, NOW + 1900), "at": NOW + 1900})
        self.assertEqual(later["names"]["since"], NOW)
        self.assertIn("NAMES MISSING", B.names_alarm(later)); self.assertEqual(B.names_alarm(later, NOW + 600), "")
        later["running"] = []; self.assertEqual(B._name_gap(out, later)["names"], {"missing": 0, "since": None})
    def test_write_sends_names_alarm(self):
        runs = mk({"lanes.json": {"at": NOW, "issues": [5]}}); out = runs / "board.json"; got = []
        old = {"at": NOW - 4000, "names": {"missing": 1, "since": NOW - 4000}}
        out.write_text(json.dumps(old), encoding="utf-8")
        B.write(runs, out, NOW, None, None, None, got.append)
        self.assertEqual(len(got), 1); self.assertIn("NAMES MISSING", got[0])

class Panel2786(unittest.TestCase):
    """#2786: synthetic numbers only."""
    ev = staticmethod(lambda e, n, ago, **k: json.dumps({"ts": NOW - ago, "issue": n, "event": e, **k}))

    def runs(self, gh_age=300, closed=(), events=(), locks=(), prs=None):
        pr = lambda n: {"number": 900 + n, "state": "OPEN", "headRefName": f"lane/{n}", "labels": []}
        gh = {"ts": NOW - gh_age, "open": [{"number": n, "title": f"t{n}", "labels": [{"name": "in-progress"}]} for n in (11, 12) if n not in closed],
              "closed": [{"number": n} for n in closed], "prs": [pr(11)] if prs is None else prs}
        d = mk({"gh_cache.json": gh})
        (d / "stats.jsonl").write_text("\n".join(events), encoding="utf-8")
        for n, since in locks: (d / f"issue-{n}.lock").write_text(f"4242\n\n{since}", encoding="utf-8")
        return d

    def listed(self, d):
        b = B.build(d, NOW, alive=lambda pid: True)
        self.assertEqual([r["n"] for r in b["running"]], b["lanes"]["issues"])
        return b["lanes"]["issues"]

    def test_merged_by_the_runner_leaves_even_with_a_lock_and_an_old_github_read(self):
        old_lock = [(11, NOW - 2000)]
        self.assertEqual(self.listed(self.runs(locks=old_lock)), [11, 12])
        for name in ("merged", "ended"):
            d = self.runs(locks=old_lock, events=[self.ev("start", 11, 1900), self.ev(name, 11, 60)])
            self.assertEqual(self.listed(d), [12], name)
            self.assertEqual(B.build(d, NOW)["done"], [11])
        self.assertEqual(B.LEAVE_S, 360); self.assertEqual(B.build(self.runs(), NOW)["leave_min"], 6)

    def test_closed_on_github_leaves(self):
        self.assertEqual(self.listed(self.runs(closed=(11,), prs=[], locks=[(11, NOW - 2000)])), [12])

    def test_new_work_after_a_merge_stays(self):
        merged = self.ev("merged", 11, 600)
        self.assertEqual(self.listed(self.runs(events=[merged, self.ev("start", 11, 300)])), [11, 12])
        self.assertEqual(self.listed(self.runs(events=[merged], locks=[(11, NOW - 100)])), [11, 12])
        self.assertEqual(self.listed(self.runs(events=[merged], gh_age=10)), [11, 12])   # a later GitHub read still shows an open PR

    def own_listed(self, state, windows=None, branch=None, lane=False, reported=False):
        """#5090: an owner task (#5) whose first PR merged: the numbers of the running rows, and the done list."""
        row = {"kind": "owner-worker", "name": "owner-task-5", "issue": 5, "where": "local", "pr": "#905", "state": state, "title": "own", "reported_done": reported}
        gh = {"ts": NOW - 10, "open": [{"number": 5, "title": "own", "labels": [{"name": "in-progress"}] if lane else []}], "closed": [],
              "prs": [{"number": 906, "state": "OPEN", "headRefName": branch, "labels": []}] if branch else []}
        d = mk({"gh_cache.json": gh, "owner_task.json": {"at": NOW, "panel_rows": [row]}})
        (d / "stats.jsonl").write_text(self.ev("merged", 5, 600), encoding="utf-8")
        b = B.build(d, NOW, windows=windows)
        return [r["n"] for r in b["running"]], b["done"]

    def test_live_owner_task_terminal_is_not_finished(self):
        live = [{"name": "owner-task-5", "state": "live"}]
        for lane in (False, True):
            self.assertEqual(self.own_listed("finished", live, lane=lane), ([5], []), lane)

    def test_kept_open_tab_that_reported_done_is_finished(self):
        live = [{"name": "owner-task-5", "state": "live"}]
        for lane in (False, True):
            self.assertEqual(self.own_listed("finished", live, lane=lane, reported=True), ([], [5]), lane)

    def test_open_pr_on_a_suffixed_lane_branch_is_not_finished(self):
        for lane in (False, True):
            self.assertEqual(self.own_listed("finished", branch="lane/5-board", lane=lane), ([5], []), lane)

    def test_finished_owner_task_still_leaves(self):
        gone = [{"name": "owner-task-5", "state": "gone"}, {"name": "owner-task-55", "state": "live"}]
        for lane in (False, True):
            self.assertEqual(self.own_listed("finished", gone, "lane/55-board", lane=lane), ([], [5]), lane)

    def test_counts_follow_github_for_the_israel_day_and_carry_their_age(self):
        day = B._midnight(NOW)
        self.assertEqual(B._il().fmt(day)[11:], "00:00")
        utc = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        m = lambda n, t: {"number": n, "state": "MERGED", "mergedAt": utc(t), "labels": []}
        d = mk({"gh_cache.json": {"ts": NOW - 240, "open_prs": 2, "prs": [m(1, day + 1), m(2, day - 1)], "game": {"open_prs": 1, "prs": [m(1, day + 5)]}}})
        (d / "stats.jsonl").write_text("\n".join([self.ev("merged", 5, 0, pr=1, merged_at=utc(day + 1)),       # already in the cache: once
                                                   self.ev("merged", 6, 0, pr=3, merged_at=utc(day + 2)),       # fell out of the cache list
                                                   self.ev("merged", 7, 0, pr=4, merged_at=utc(day - 90))]), encoding="utf-8")
        b = B.build(d, NOW)
        self.assertEqual(b["today"]["merged"], [3, 2]); self.assertEqual(b["open_prs"], 3)
        self.assertEqual((b["gh_age_min"], b["gh_at"]), (4, NOW - 240))
        old = B.build(mk({"gh_cache.json": {"ts": NOW - 1500, "prs": []}}), NOW)
        self.assertIsNone(old["open_prs"]); self.assertEqual(old["gh_age_min"], 25)   # too old for numbers: the age is still said

    def test_no_5h_figure_says_why_and_since_when(self):
        week = [{"kind": "seven_day", "pct": 3}]
        s = lambda ago, bk, pct=None: json.dumps({"at": NOW - ago, "pct": pct, "buckets": bk})
        d = mk({"usage.json": {"at": NOW, "week_pct": 3, "buckets": week}})
        (d / "usage_hist.jsonl").write_text("\n".join([s(9000, [{"kind": "five_hour", "pct": 1}], 1), s(7200, week), s(60, week)]), encoding="utf-8")
        self.assertIsNone(B.build(d, NOW)["five_h_note"])   # #3547: a reading without a 5-hour figure is normal, no note
        self.assertIsNone(B.build(mk({"usage.json": {"at": NOW, "five_h_pct": 7}}), NOW)["five_h_note"])
        self.assertIn("no usage file", B.build(mk({}), NOW)["five_h_note"])
        stale = mk({"usage.json": {"at": NOW - 5000, "five_h_pct": 7}})
        self.assertIn("last written", B.build(stale, NOW)["five_h_note"])

    def _install(self, runs, board_path):
        here, home = Path(B.__file__).resolve().parent, Path(tempfile.mkdtemp())
        dest = home / "mods" / "factory-board"; dest.mkdir(parents=True)
        for n in ("board.js", "mod.json", *B.ICONS): shutil.copy(here / n, dest / n)      # install.sh copies the place icons too (owner 21 Dec)
        (dest / "main.js").write_text((here / "main.js").read_text(encoding="utf-8").replace("__BOARD_JSON__", board_path), encoding="utf-8")
        return here, home, dest

    def test_old_installed_panel_is_copied_by_the_watchdog(self):   # #3398 (replaces the PANEL-VIEW-OLD alarm test)
        runs = mk({}); panel = (runs / "panel" / "board.json").as_posix()
        here = Path(B.__file__).resolve().parent
        self.assertEqual(B.view_sync(runs, Path(tempfile.mkdtemp())), [])   # not installed: nothing written
        _, home, dest = self._install(runs, panel)
        self.assertEqual(B.view_sync(runs, home), [])   # same as the repo: nothing written
        (dest / "board.js").write_text("// old", encoding="utf-8")
        self.assertEqual(B.view_sync(runs, home), ["board.js"])
        self.assertEqual((dest / "board.js").read_text(encoding="utf-8"), (here / "board.js").read_text(encoding="utf-8"))
        self.assertEqual(B.view_sync(runs, home), [])
        (dest / "icon-cloud.svg").unlink()   # an install made before the icons: the watchdog adds them
        self.assertEqual(B.view_sync(runs, home), ["icon-cloud.svg"]); self.assertTrue((dest / "icon-cloud.svg").is_file())
        _, home2, _d = self._install(mk({}), (mk({}) / "panel" / "board.json").as_posix())
        self.assertEqual(B.view_sync(runs, home2), [])   # a copy that reads another folder is not ours

    def test_written_board_has_the_lane_numbers(self):   # #5100: fresh sources -> running and allowed are numbers in the file the panel reads
        runs = mk({"governor.json": {"at": NOW, "lanes": 3, "stop": False, "line": "rule: pace"},
                   "working.json": {"at": NOW, "labels": [11, 12], "ready_nums": [13]}})
        B.write(runs, runs / "board.json", NOW)
        b = json.loads((runs / "panel" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual((b["counts"]["working"], b["counts"]["allowed"]), (2, 3))
        w = b["redesign"]["workers"]   # the panel reads its own copy of the two numbers
        self.assertEqual((w["running"], w["allowed"]), (2, 3))

    def test_view_sync_writes_only_into_the_mod_folder(self):   # #3398
        runs = mk({}); _, home, dest = self._install(runs, (runs / "panel" / "board.json").as_posix())
        (dest / "main.js").write_text(((dest / "main.js").read_text(encoding="utf-8")) + "\n// old", encoding="utf-8")
        for rel in ("settings.json", "keys.json", "layouts/factory.json"):
            f = home / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text("keep", encoding="utf-8")
        before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file() and dest not in p.parents}
        self.assertEqual(B.view_sync(runs, home), ["main.js"])
        self.assertEqual({p: p.read_bytes() for p in home.rglob("*") if p.is_file() and dest not in p.parents}, before)
        self.assertEqual(sorted(p.name for p in home.rglob("*") if p.is_file() and dest in p.parents), ["board.js", "icon-cloud.svg", "icon-local.svg", "main.js", "mod.json"])

    def test_view_that_reads_the_old_file_moves_to_the_watched_folder(self):   # #3398
        runs = mk({}); _, home, dest = self._install(runs, (runs / "board.json").as_posix())
        self.assertEqual(B.view_sync(runs, home), ["main.js"])
        self.assertIn(f'const BOARD = "{(runs / "panel" / "board.json").as_posix()}";', (dest / "main.js").read_text(encoding="utf-8"))
        self.assertEqual(B.view_sync(runs, home), [])

    def test_write_mirrors_the_board_and_logs_one_line_when_the_view_is_copied(self):   # #3398
        runs = mk({}); _, home, dest = self._install(runs, (runs / "panel" / "board.json").as_posix())
        (dest / "board.js").write_text("// old", encoding="utf-8"); told = []; logged = []
        os.environ["HERDR_APP_HOME"] = str(home)
        try: B.write(runs, runs / "board.json", NOW, alarm=told.append, view_log=logged.append)
        finally: os.environ.pop("HERDR_APP_HOME")
        self.assertEqual(json.loads((runs / "panel" / "board.json").read_text(encoding="utf-8")), json.loads((runs / "board.json").read_text(encoding="utf-8")))
        self.assertEqual([p.name for p in (runs / "panel").iterdir()], ["board.json"])   # the watched folder holds only that file
        self.assertEqual(len(logged), 1); self.assertIn("board.js", logged[0]); self.assertEqual(told, [])   # no alarm any more

    def test_input_ages_are_in_the_board(self):   # #3398: lanes, GitHub cache, usage, CI
        runs = mk({"lanes.json": {"at": NOW - 10, "issues": []}, "gh_cache.json": {"ts": NOW - 100, "prs": [], "open": []}, "usage.json": {"at": NOW - 5, "five_h_pct": 7, "read_at": NOW - 50}, "main_ci.json": {"at": NOW - 30, "state": "SUCCESS"}})
        self.assertEqual(B.build(runs, NOW)["input_at"], {"lanes": NOW - 10, "github": NOW - 100, "usage": NOW - 50, "ci": NOW - 30})
        e = B.build(mk({}), NOW)["input_at"]; self.assertEqual(e, {"lanes": None, "github": None, "usage": None, "ci": None})

    def test_the_board_is_written_by_the_fast_thread_only_not_between_steps(self):
        """#3747 (replaces the #2786 between-steps write): a slow tick never writes the board; board_tick is a fast step, not a tail step."""
        runs = tempfile.mkdtemp(prefix="runs-test-")
        code = ("import os, sys\n"
                f"os.environ['RUNNER_RUNS'] = {runs!r}; os.environ['OREN_TEST'] = '1'; sys.argv.append('--dry-run')\n"
                f"sys.path.insert(0, {str(Path(__file__).resolve().parents[2] / 'runner')!r})\n"
                "import watchdog as W\n"
                "seen = []\n"
                "W.board_tick = lambda: seen.append('board')\n"
                "W._in_tick['on'] = True; W._bd['last'] = 0.0\n"
                "W.step('a_tick', lambda: seen.append('a')); W.step('b_tick', lambda: seen.append('b'))\n"
                "print(','.join(seen), 'board' in [n for g in W.TAIL_GROUPS for n, _ in g], [n for n, _ in W.FAST_STEPS])\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.assertIn("a,b False ['lane_count_tick', 'needs_you_tick', 'board_tick', 'tile_age_tick', 'board_check_tick', 'console_views_kick', 'jobq_kick']", r.stdout)

    def test_watchdog_between_steps_flag_is_reset_when_interrupted(self):
        runs = tempfile.mkdtemp(prefix="runs-test-")
        code = ("import os, sys\n"
                f"os.environ['RUNNER_RUNS'] = {runs!r}; os.environ['OREN_TEST'] = '1'; sys.argv.append('--dry-run')\n"
                f"sys.path.insert(0, {str(Path(__file__).resolve().parents[2] / 'runner')!r})\n"
                "import watchdog as W\n"
                "try:\n"
                "    with W._between_steps():\n"
                "        seen = W._in_tick['on']; raise KeyboardInterrupt\n"
                "except KeyboardInterrupt: pass\n"
                "print(seen, W._in_tick['on'])\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.assertIn("True False", r.stdout)

class Pace2786(unittest.TestCase):
    def test_pace_is_the_runners_own_and_says_where_it_ends(self):
        import credit_pace
        cfg = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200}}
        d = mk({})
        (d / "credit_review_ledger.jsonl").write_text(json.dumps({"ts": NOW - 100, "cost_usd": 2.0, "status": "ok"}), encoding="utf-8")
        p = B._credit(d, NOW, cfg)["pace"]
        i = credit_pace.compute(cfg, d, NOW, B._il().now_il(NOW).date())
        self.assertEqual((p["left"], p["status"], p["days"]), (round(i["balance"], 2), i["status"], i["days_left"]))
        self.assertEqual(p["unused"], round(i["balance"] - 2.0 * i["days_left"], 2))
        self.assertIsNone(B._credit(d, NOW, {"credit_review": {"credit_day": 0}})["pace"])

    def test_runner_merges_without_a_pr_number_are_counted_once(self):
        day = B._midnight(NOW)
        utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(day + 100))
        up = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(day + 1000))
        gh = {"ts": NOW, "prs_complete": False, "prs": [{"number": 1, "state": "MERGED", "mergedAt": utc, "updatedAt": up, "headRefName": "lane/5", "labels": []}]}
        d = mk({"gh_cache.json": gh})
        ev = lambda n, t: json.dumps({"ts": t, "issue": n, "event": "merged"})
        (d / "stats.jsonl").write_text("\n".join([ev(5, day + 130), ev(6, day + 200), ev(6, day + 210), ev(7, day - 50)]), encoding="utf-8")
        self.assertEqual(B.build(d, NOW)["today"]["merged"], [2, None])      # #6734: the list does not reach all of yesterday: not known, never too low
        gh["prs_complete"] = True; (d / "gh_cache.json").write_text(json.dumps(gh), encoding="utf-8")
        self.assertEqual(B.build(d, NOW)["today"]["merged"], [1, 0])   # the list has every PR: the unnumbered events add nothing

    def test_ready_and_held_and_a_slow_loop_keeps_its_numbers(self):
        issue = lambda n: {"number": n, "title": "t", "labels": [{"name": "ready-for-agent"}]}
        d = mk({"queue.json": {"at": NOW, "order": [1]}, "gh_cache.json": {"ts": NOW - 900, "open_complete": True, "open": [issue(1), issue(2)], "prs": []},
                "inspector_mod.json": {"at": NOW - 900, "owner_q": 2, "todos": [], "console_qs": []}})
        b = B.build(d, NOW)
        self.assertEqual((b["queue"]["ready"], b["queue"]["held"]), (1, 1))
        self.assertEqual((b["owner_q"], b["gh_age_min"]), (0, 15))   # #3726: the number is the length of the one list (no questions, no steps)

class Stuck2786(unittest.TestCase):
    def test_an_old_github_read_never_says_stuck_by_itself(self):
        utc = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        pr = [{"number": 1, "state": "OPEN", "labels": []}, {"number": 2, "state": "MERGED", "mergedAt": utc(NOW - 1400), "labels": []}]
        gh = lambda read: {"gh_cache.json": {"ts": read, "prs": pr}}
        self.assertEqual(B.build(mk(gh(NOW - 900)), NOW)["moving"], "ok")      # 500 s without a merge as far as the read knows
        self.assertEqual(B.build(mk(gh(NOW)), NOW)["moving"], "red")           # a fresh read: really 1400 s
        d = mk(gh(NOW)); (d / "stats.jsonl").write_text(json.dumps({"ts": NOW - 60, "issue": 3, "event": "merged"}), encoding="utf-8")
        self.assertEqual(B.build(d, NOW)["moving"], "ok")                     # the runner merged a minute ago

class Snapshot3397(unittest.TestCase):
    """#3397: ONE snapshot (board.build) feeds the lane line, board.json and the console: counts, six tiles (value + why + source time), one work breakdown."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
    import lane_count as LC

    @staticmethod
    def issue(n, labels=(), body="", title=None):
        return {"number": n, "title": title or f"task {n}", "body": body, "labels": [{"name": l} for l in labels]}

    def fixture(self, finished=True, extra=()):
        """The 10 Dec case: #1 and #2 are in-progress but their worker is over (RESULT line out): the lane line says 0 working, lanes.json still lists both."""
        op = [self.issue(1, ["in-progress"]), self.issue(2, ["in-progress"]), self.issue(3, ["ready-for-agent"]), self.issue(4, ["ready-for-agent"]),
              self.issue(5, ["ready-for-agent"]), self.issue(6, ["ready-for-human"]), self.issue(7, ["blocked"], "Blocked by: #3"),
              self.issue(8, ["later"]), self.issue(9, ["needs-triage"])] + list(extra)
        files = {"gh_cache.json": {"ts": NOW, "open_complete": True, "open": op, "prs": [], "closed": []},
                 "governor.json": {"at": NOW, "lanes": 1, "stop": False, "line": "1 lane | rule: week pace", "week_projected": 70},
                 "queue.json": {"at": NOW, "order": [3, 4, 5] + [i["number"] for i in extra if "ready-for-agent" in [l["name"] for l in i["labels"]]]}, "lanes.json": {"at": NOW, "issues": [1, 2]},
                 "pass.json": {"at": NOW, "ready": 3, "idle_cause": "core limit reached"},
                 "inspector_mod.json": {"at": NOW, "owner_q": 2, "prs_waiting": 0, "todos": [], "console_qs": [{"text": "אישור מיזוג #4", "en": "merge ok", "window": "#4", "url": "", "at": iso(7200)[:19] + "Z"}, {"text": "שאלה", "en": "q", "window": "#6", "url": ""}]},
                 "usage.json": {"at": NOW, "buckets": [{"kind": "five_hour", "pct": 20}, {"kind": "seven_day", "pct": 41}]},
                 "main_ci.json": {"state": "SUCCESS", "oid": "a", "committedDate": iso(300), "at": NOW}}
        d = mk(files)
        if finished:
            for n in (1, 2):
                (d / str(n)).mkdir(); (d / str(n) / "worker1.out").write_text("RESULT: DONE https://x/pull/1\n", encoding="utf-8")
        put_deploy(d, 600)   # #3725: the deploy fact comes from the GitHub cache, never from stats.jsonl
        (d / "watchdog.beat").write_text(str(NOW - 20), encoding="utf-8")      # #3401: this PC alive
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 120, "told": {}}), encoding="utf-8")      # #3401: the game site
        return d

    def lane_line(self, d):
        logs = []
        issues = [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))["open"]]
        self.LC.tick(NOW, issues, d, logs.append, lambda *a: None)
        return logs[0]


    def test_one_build_reads_the_cache_and_the_stats_once(self):
        """#5696: gh_cache.json (3 MB) and stats.jsonl (5 MB) are read once per board.build(); every open() of the process is counted."""
        d = self.fixture()
        (d / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ({"ts": NOW - 500, "issue": 3, "event": "start"}, {"ts": NOW - 400, "issue": 2, "event": "merged"})), encoding="utf-8")
        seen, on = [], [True]
        def hook(ev, args):
            if on[0] and ev == "open" and isinstance(args[0], (str, os.PathLike)): seen.append(Path(args[0]))
        sys.addaudithook(hook)      # cannot be removed again: `on` stops it
        try: b = B.build(d, NOW)
        finally: on[0] = False
        reads = {n: seen.count(d / n) for n in ("gh_cache.json", "stats.jsonl")}
        self.assertEqual(reads, {"gh_cache.json": 1, "stats.jsonl": 1})
        self.assertIn(2, b["done"])                       # the merged record of the one read still counts
        self.assertEqual(b["today"]["started"][0], 1)
        self.assertEqual((b["gh_at"], b["work"]["total"]), (NOW, 9))
    def test_one_fixture_same_numbers_in_lane_line_and_board(self):
        d = self.fixture()
        line = self.lane_line(d)
        self.assertIn("working 0", line); self.assertIn("allowed 1", line); self.assertIn("ready 3", line)
        b = B.build(d, NOW)
        self.assertEqual(b["counts"], {"working": 0, "allowed": 1, "can_start": 3, "extra": 0})
        self.assertEqual(b["lanes"]["issues"], [], "the 10 Dec case: the board no longer says 2 working when the lane line says 0")
        self.assertEqual(b["plan"]["busy"], 0)
        self.assertEqual(b["work"]["parts"]["working"]["n"], 0)
        self.assertEqual(b["work"]["parts"]["can_start"]["n"], 3)

    def test_working_lane_is_counted_once_everywhere(self):
        d = self.fixture(finished=False)
        line = self.lane_line(d)
        self.assertIn("working 2", line)
        b = B.build(d, NOW)
        self.assertEqual((b["counts"]["working"], b["counts"]["allowed"]), (2, 1))
        self.assertEqual(b["lanes"]["issues"], [1, 2]); self.assertEqual(b["work"]["parts"]["working"]["n"], 2)

    def test_without_a_lane_line_the_board_counts_by_the_same_rule(self):
        d = self.fixture(finished=False)    # no working.json yet: the board counts the in-progress issues itself
        b = B.build(d, NOW)
        self.assertEqual(b["counts"]["working"], 2); self.assertEqual(b["counts"]["can_start"], 3)

    def test_work_breakdown_sums_to_open_count_with_reasons_and_blockers(self):
        d = self.fixture(); self.lane_line(d)
        w = B.build(d, NOW)["work"]
        p = w["parts"]
        self.assertEqual(w["total"], 9)
        self.assertEqual(tuple(p), B.TS.STATES)      # #6596: the nine states of the glossary
        self.assertEqual(sum(x["n"] for x in p.values()), w["total"])
        self.assertEqual(tuple(p[k]["n"] for k in ("can_start", "waits_for_you", "merging", "blocked", "unsorted", "parked")), (3, 1, 2, 1, 1, 1))   # a finished run waits for its merge, not "blocked"
        for k, x in p.items():
            self.assertEqual(sum(r["n"] for r in x["reasons"]), x["n"], k)
        self.assertEqual(([x["n"] for x in p["merging"]["items"]], [x["n"] for x in p["blocked"]["items"]]), ([1, 2], [7]))
        import blocker_hygiene as BH      # #5068: the tile's blocked and free counts are the alarm's own source (BH.review), not a second count
        rv = BH.review([i for i in json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))["open"]]); self.assertEqual((w["blocked"], w["free"]), (len(rv["blocked"]), rv["free"])); self.assertEqual((w["blocked"], w["free"]), (1, 8))
        last = p["blocked"]["items"][0]; self.assertIn("#3", last["why"]); self.assertIn("task 3", last["why"]); self.assertTrue(last["why"].startswith("מחכה ל-"))   # the blocker in words
        self.assertIn("later", p["parked"]["items"][0]["why"]); self.assertIn("מוינה", p["unsorted"]["items"][0]["why"])
        for k in ("blocked", "parked"):   # #3954: the panel's groups: every item in one, so they add up to the part
            self.assertEqual(sum(r["n"] for r in p[k]["groups"]), p[k]["n"], k)
        self.assertEqual(p["blocked"]["groups"], [{"why": "מחכות למשימה אחרת", "n": 1}])
        self.assertIn("סומנו לאחר כך", {r["why"] for r in p["parked"]["groups"]})
        self.assertNotIn("groups", p["can_start"])

    def test_5830_a_file_wait_names_the_holder(self):
        gh = {"open_complete": True, "open": [
            {"number": 1, "title": "holder task", "labels": ["in-progress"], "body": ""},
            {"number": 2, "title": "waits", "labels": ["blocked", "auto-wait"], "body": "x\n\nWaits for #1: same file tools/a.py (auto)"}]}
        item = B._work(gh, {1}, None, {})[0]["parts"]["blocked"]["items"][0]
        self.assertIn("#1 holder task", item["why"]); self.assertIn("tools/a.py", item["why"])

    def cards(self, d, qs):
        """#3727: rewrite the console's open cards of the fixture."""
        f = d / "inspector_mod.json"; m = json.loads(f.read_text(encoding="utf-8")); m["console_qs"] = qs; m["owner_q"] = len(qs)
        f.write_text(json.dumps(m), encoding="utf-8")

    def held_owner(self, d, nums):
        """#3727: the lane line's own record with the PRs that wait for a merge OK (held.owner)."""
        (d / "working.json").write_text(json.dumps({"at": NOW, "labels": [], "ready": 0, "ready_nums": [], "held": {"owner": nums, "core": []}}), encoding="utf-8")

    def test_3727_waits_for_you_only_with_an_open_card(self):
        """The 12 Dec case: ready-for-human, or a PR held for a merge OK, but no card is open anywhere -> not 'waits for you'; the real reason shows."""
        d = self.fixture(); self.cards(d, [{"text": "שאלה", "en": "q", "window": "#5", "url": "", "at": iso(60)[:19] + "Z"}])    # #6 has NO card now (the fixture's card is for #6)
        w = B.build(d, NOW)["work"]
        self.assertEqual(w["parts"]["waits_for_you"]["n"], 0)
        six = next(x for x in w["parts"]["unsorted"]["items"] if x["n"] == 6)
        self.assertIn("אין שאלה פתוחה", six["why"])
        self.assertEqual(w["total"], sum(x["n"] for x in w["parts"].values()))
        self.assertEqual(w["no_card"], [6])
        self.cards(d, [{"text": "שאלה", "en": "q", "window": "#6", "url": "", "at": iso(60)[:19] + "Z"}])
        w = B.build(d, NOW)["work"]
        self.assertEqual((w["parts"]["waits_for_you"]["n"], w["no_card"]), (1, []))

    def test_3727_a_held_pr_waits_for_you_only_with_a_merge_card(self):
        d = self.fixture(); self.held_owner(d, [3]); self.cards(d, [])
        w = B.build(d, NOW)["work"]
        self.assertEqual(w["parts"]["waits_for_you"]["n"], 0)
        three = next(x for x in w["parts"]["merging"]["items"] if x["n"] == 3)
        self.assertIn("ביקורת", three["why"]); self.assertIn(3, w["no_card"])
        self.cards(d, [{"text": "אישור מיזוג PR #30", "en": "", "window": "#3", "url": "", "at": iso(60)[:19] + "Z"}])
        w = B.build(d, NOW)["work"]
        self.assertEqual([x["n"] for x in w["parts"]["waits_for_you"]["items"]], [3]); self.assertNotIn(3, w["no_card"])

    def held(self, d, **kinds):
        (d / "working.json").write_text(json.dumps({"at": NOW, "labels": [], "ready": 0, "ready_nums": [], "held": {"owner": [], "core": [], **kinds}}), encoding="utf-8")

    def test_4408_approver_and_not_now_holds_are_merging_with_a_reason_and_no_card_alarm(self):
        d = self.fixture(); self.cards(d, [])
        self.held(d, approver=[3], refused=[4])
        w = B.build(d, NOW)["work"]
        by = {x["n"]: x["why"] for x in w["parts"]["merging"]["items"]}      # #6596: a built PR is "merging"
        self.assertIn("Opus", by[3]); self.assertIn("לא עכשיו", by[4])
        self.assertNotIn(3, w["no_card"]); self.assertNotIn(4, w["no_card"])
        self.assertEqual(w["total"], sum(x["n"] for x in w["parts"].values()))

    def test_4408_an_open_todo_step_of_the_issue_is_its_card(self):
        d = self.fixture(); self.cards(d, [])
        f = d / "inspector_mod.json"; m = json.loads(f.read_text(encoding="utf-8")); m["todos"] = [{"title": "צעד", "issue": 6, "at": NOW - 60}]; f.write_text(json.dumps(m), encoding="utf-8")
        w = B.build(d, NOW)["work"]
        self.assertEqual(w["parts"]["waits_for_you"]["n"], 1); self.assertNotIn(6, w["no_card"])
        m["todos"] = [{"title": "צעד", "issue": 5, "at": NOW - 60}]; f.write_text(json.dumps(m), encoding="utf-8")
        self.assertIn(6, B.build(d, NOW)["work"]["no_card"])      # a step of another issue is no card of #6

    def test_5191_a_task_stacked_on_a_carded_task_is_covered_by_that_card(self):
        d = self.fixture(); self.held_owner(d, [3, 6]); self.cards(d, [{"text": "אישור מיזוג", "en": "", "window": "#6", "url": "", "at": iso(60)[:19] + "Z"}])
        (d / "3").mkdir(exist_ok=True); (d / "3" / "stacked_on").write_text(json.dumps({"5": {"pr": 8, "sha": "abc"}}), encoding="utf-8")
        self.assertIn(3, B.build(d, NOW)["work"]["no_card"])      # #5 has no record and no card yet
        (d / "5").mkdir(exist_ok=True); (d / "5" / "stacked_on").write_text(json.dumps({"6": {"pr": 7, "sha": "abc"}}), encoding="utf-8")
        w = B.build(d, NOW)["work"]                                # two steps: #3 -> #5 -> #6 (has the card)
        self.assertNotIn(3, w["no_card"])
        self.assertIn("#6", {x["n"]: x["why"] for x in w["parts"]["merging"]["items"]}[3])

    def blocked_task(self, extra_labels=("blocked",)):
        """#5458: #10 has a PR held for a merge OK, no card, and is 'Blocked by' the open #3 (the 23 Dec case)."""
        d = self.fixture(extra=[self.issue(10, list(extra_labels), "Blocked by: #3")]); self.held_owner(d, [10]); self.cards(d, [])
        return d

    def part_of_10(self, w):
        return next((k, x["why"]) for k, p in w["parts"].items() for x in p["items"] if x["n"] == 10)

    def test_5458_an_open_blocker_hides_the_missing_card(self):
        for labels in (("blocked",), ("in-progress",)):
            w = B.build(self.blocked_task(labels), NOW)["work"]
            k, why = self.part_of_10(w)
            self.assertEqual(k, "merging"); self.assertIn("#3", why); self.assertNotIn(10, w["no_card"])      # #6596: its PR is open, merging comes before blocked
            self.assertEqual(w["total"], sum(x["n"] for x in w["parts"].values()))

    def test_5458_a_blocker_the_runner_does_not_hold_on_does_not_hide_the_missing_card(self):
        for name, body in (("merge_ok_hold", {"pr": 8, "sha": "abc"}), ("stacked_on", {"3": {"pr": 8, "sha": "abc"}})):
            d = self.blocked_task(); n = "3" if name == "merge_ok_hold" else "10"
            (d / n).mkdir(exist_ok=True); (d / n / name).write_text(json.dumps(body), encoding="utf-8")
            self.assertIn(10, B.build(d, NOW)["work"]["no_card"], name)

    def test_5425_a_released_stack_record_still_covers_the_blocked_by_line(self):
        """The runner lets #10 pass its 'Blocked by: #3' for any stack record (stacked_on), released or not: the missing card is still shown."""
        d = self.blocked_task(); g = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
        g["prs"] = [p for p in g.get("prs") or [] if p.get("headRefName") != "lane/10"] + [{"number": 90, "state": "OPEN", "headRefName": "lane/10", "headRefOid": "c" * 40, "body": "Fixes #10", "labels": []}]
        (d / "gh_cache.json").write_text(json.dumps(g), encoding="utf-8")
        (d / "10").mkdir(exist_ok=True); (d / "10" / "stacked_on").write_text(json.dumps({"3": {"pr": 8, "sha": "abc", "free": {"90": "c" * 40}}}), encoding="utf-8")
        self.assertIn(10, B.build(d, NOW)["work"]["no_card"])

    def test_5458_a_model_hold_or_a_chained_waiting_blocker_still_holds(self):
        """runner.owner_waiting / _unchained: the Opus approver's wait is not the owner's, and a waiting blocker stacked on an open issue is not stacked on."""
        d = self.blocked_task(); (d / "3").mkdir(exist_ok=True)
        (d / "3" / "merge_ok_hold").write_text(json.dumps({"pr": 8, "sha": "abc", "model": True}), encoding="utf-8")
        self.assertNotIn(10, B.build(d, NOW)["work"]["no_card"])
        (d / "3" / "merge_ok_hold").write_text(json.dumps({"pr": 8, "sha": "abc"}), encoding="utf-8")
        (d / "3" / "stacked_on").write_text(json.dumps({"4": {"pr": 7, "sha": "abc"}}), encoding="utf-8")
        self.assertNotIn(10, B.build(d, NOW)["work"]["no_card"])

    def test_5260_the_board_and_the_runner_agree_who_waits_for_the_owner(self):
        """#5260: board._real_holds repeats the rule of runner_picks.owner_waiting + _unchained: the two give the same answer on every record."""
        sys.path.insert(0, str(Path(B.__file__).resolve().parents[2] / "runner")); import runner as R, runner_picks as RP
        ok, open_ = {"pr": 8, "sha": "abc"}, {3, 4}
        for hold in (None, ok, {**ok, "model": True}, {"pr": 8}, {"sha": "abc"}, []):
            for stack in (None, {"4": {"pr": 7}}, {"99": {"pr": 7}}, {"3": {"pr": 8}}, {"99": {}, "4": {}}):
                d = mk({}); (d / "3").mkdir()
                for name, v in (("merge_ok_hold", hold), ("stacked_on", stack)):
                    if v is not None: (d / "3" / name).write_text(json.dumps(v), encoding="utf-8")
                gh = {"open": [{"number": n, "title": "t", "labels": []} for n in (*open_, 10)], "prs": []}
                with mock.patch.object(R, "RUNS", d), mock.patch.object(R, "blocker_open", lambda n: n in open_): runner = 3 in RP._unchained(RP.owner_waiting())
                self.assertEqual(B._real_holds(10, [3], gh, d) == [], runner, (hold, stack))

    def test_5458_no_open_blocker_or_ready_for_human_stays_in_the_no_card_list(self):
        d = self.fixture(extra=[self.issue(10, ["blocked"], "Blocked by: #999"), self.issue(11, ["ready-for-human"], "Blocked by: #3")])
        self.held_owner(d, [10]); self.cards(d, [])
        w = B.build(d, NOW)["work"]
        for n in (10, 11, 6): self.assertIn(n, w["no_card"])

    def test_4672_an_issue_with_its_approver_mid_retry_is_no_no_card_gap(self):
        d = self.fixture(); self.held_owner(d, [3]); self.cards(d, [])
        self.assertIn(3, B.build(d, NOW)["work"]["no_card"])
        (d / "3").mkdir(exist_ok=True); (d / "3" / ("approver_retry_" + "a" * 12)).write_text("1")
        self.assertNotIn(3, B.build(d, NOW)["work"]["no_card"])
        (d / "3" / ("approver_retry_alarmed_" + "a" * 12)).write_text("1")      # the second silent run: alarmed, the card is due
        self.assertIn(3, B.build(d, NOW)["work"]["no_card"])

    def test_5953_a_card_held_for_the_daily_round_is_no_gap_until_its_round_hour_passed(self):
        d = self.fixture(); self.held_owner(d, [3]); self.cards(d, [])
        def gap(held_at):
            (d / "owner_q.json").write_text(json.dumps({"pending": [{"window": "#3", "gates": [3], "held_until_round": True, "held_at": held_at}]}), encoding="utf-8")
            return 3 in B.build(d, NOW)["work"]["no_card"]
        self.assertFalse(gap(NOW - 60))
        self.assertTrue(gap(NOW - 86460))      # a round hour passed since and it is still not posted

    def test_3933_a_merge_card_covers_every_issue_it_gates(self):
        """#3933: a card that gates two issues puts both in 'waits for you' (no WAITS-NO-CARD for the second); the no-card reason does not claim a PR exists."""
        d = self.fixture(); self.held_owner(d, [3, 6]); self.cards(d, [{"text": "אישור מיזוג PR #30", "en": "", "window": "#3", "gates": [3, 6], "url": "", "at": iso(60)[:19] + "Z"}])
        w = B.build(d, NOW)["work"]
        self.assertEqual(sorted(x["n"] for x in w["parts"]["waits_for_you"]["items"]), [3, 6]); self.assertEqual(w["no_card"], [])
        self.cards(d, [{"text": "אישור מיזוג PR #30", "en": "", "window": "#3", "url": "", "at": iso(60)[:19] + "Z"}])
        w = B.build(d, NOW)["work"]; self.assertIn(6, w["no_card"])
        three = next((x for x in w["parts"]["merging"]["items"] if x["n"] == 6), None); self.assertIsNotNone(three)
        self.assertNotIn("ה-PR שלה", three["why"])

    def test_3857_a_card_of_another_console_project_counts_under_its_own_project(self):
        r = ({"default": "infra"}, {"infra": {"kind": "infra"}, "game": {"kind": "game"}})
        ny = [{"kind": "question", "q": {"window": "#1", "project": "game"}}, {"kind": "question", "q": {"window": "", "project": "other-repo"}}]
        self.assertEqual(B._owner_q_by_project(ny, {"open": []}, r, 2), {"infra": 1, "game": 1})

    def test_3727_unknown_cards_never_demote(self):
        """No readable card list = unknown: the old rule stands, nothing is hidden and no alarm record is made."""
        d = self.fixture(); (d / "inspector_mod.json").unlink()
        w = B.build(d, NOW)["work"]
        self.assertEqual(w["parts"]["waits_for_you"]["n"], 1); self.assertEqual(w["no_card"], [])

    def test_3727_alarm_after_30_min_with_no_card(self):
        d = self.fixture(); self.cards(d, []); out = d / "board.json"
        b = B._nocard_gap(out, B.build(d, NOW))
        self.assertEqual(b["no_card"], {"issues": [6], "since": NOW}); self.assertEqual(B.nocard_alarm(b), "")
        out.write_text(json.dumps(b), encoding="utf-8")
        later = B._nocard_gap(out, {**B.build(d, NOW), "at": NOW + 1900})      # the sources stay fresh; 31 min later
        self.assertEqual(later["no_card"]["since"], NOW)
        self.assertIn("#6", B.nocard_alarm(later)); self.assertEqual(B.nocard_alarm(later, NOW + 600), "")
        later["work"]["no_card"] = []; self.assertEqual(B._nocard_gap(out, later)["no_card"], {"issues": [], "since": None})

    def test_3727_write_sends_the_alarm_and_the_watchdog_routes_it_to_the_orchestrator(self):
        d = self.fixture(); self.cards(d, []); out = d / "board.json"; got = []
        out.write_text(json.dumps({"at": NOW - 4000, "no_card": {"issues": [6], "since": NOW - 4000}}), encoding="utf-8")
        B.write(d, out, NOW, None, None, None, got.append)
        self.assertEqual(len(got), 1); self.assertIn("WAITS-NO-CARD", got[0])
        src = (Path(__file__).resolve().parents[2] / "runner" / "watchdog.py").read_text(encoding="utf-8")
        fn = src.split("def names_alarm_send")[1].split("def board_tick")[0]
        self.assertIn('fast_bg("nocard_fix", lambda: nocard_send(text))', fn); self.assertNotIn("slack", fn.lower())   # the orchestrator path only; no Slack copy (#5270)

    def test_5435_a_member_of_a_blocked_batch_waits_with_it(self):
        for labels, body in ((["blocked"], ""), ([], "Blocked by: #6\n")):
            ops = [{"number": 20, "title": "Batch: x", "labels": labels, "body": body + "- [ ] #9"}, {"number": 6, "title": "t", "labels": [], "body": ""}]
            self.assertEqual(B._batch_of(ops), {9: 20}, (labels, body))

    def test_a_batch_member_is_parked_as_part_of_a_batch(self):
        d = self.fixture()
        gh = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
        gh["open"].append(self.issue(20, ["ready-for-agent"], "Members: #9 #5\n", title="Batch: small things"))   # #9 needs triage, #5 is READY and a member
        (d / "gh_cache.json").write_text(json.dumps(gh), encoding="utf-8")
        self.lane_line(d)
        b = B.build(d, NOW); w = b["work"]
        self.assertEqual(sum(x["n"] for x in w["parts"].values()), w["total"])
        self.assertTrue(any("אצווה" in r["why"] for r in w["parts"]["blocked"]["reasons"]), "the not-ready member waits for its batch")
        self.assertEqual(w["parts"]["can_start"]["n"], b["counts"]["can_start"], "a ready batch member is still can start: ONE number in one snapshot")
        self.assertIn(5, [x["n"] for x in w["parts"]["can_start"]["items"]])

    def test_5272_the_counter_is_the_rows_that_use_a_worker(self):
        """#5272: 0 of 4 above three rows. A building cloud worker counts (also before the lane line lists it); a PR that only waits for checks uses no worker."""
        d = self.fixture(extra=[self.issue(n, ["in-progress"]) for n in (20, 21, 22)])
        c = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
        c["prs"] = list(c.get("prs") or []) + [{"number": 90 + n, "state": "OPEN", "body": f"Fixes #{n}", "statusCheckRollup": [{"state": "PENDING"}]} for n in (20, 21)]
        (d / "gh_cache.json").write_text(json.dumps(c), encoding="utf-8")
        (d / "working.json").write_text(json.dumps({"at": NOW, "labels": [20, 21], "ready": 0, "ready_nums": [], "held": {"owner": [], "core": []}}), encoding="utf-8")
        for n in (20, 21, 22): (d / f"issue-{n}.lock").write_text("111\n", encoding="utf-8")
        (d / "22").mkdir(); (d / "22" / "where").write_text("remote", encoding="utf-8")
        alive = lambda pid: int(pid) == 111
        b = B.build(d, NOW, alive)
        self.assertEqual({r["n"]: r["waits"] for r in b["running"]}, {20: True, 21: True, 22: False})
        self.assertEqual((b["counts"]["working"], b["counts"]["extra"]), (1, 0))
        self.assertEqual(b["counts"]["working"] + b["counts"]["extra"], sum(not r["waits"] for r in b["running"]), "the counter and the running list disagree")
        (d / "stage-20").write_text("fix", encoding="utf-8")   # a fix round on a PR with pending checks: a worker again
        b = B.build(d, NOW, alive)
        self.assertEqual((b["counts"]["working"], {r["n"]: r["waits"] for r in b["running"]}[20]), (2, False))

    def test_5260_a_run_past_review_pass_waits_until_a_stage_runs(self):
        """#5260: a finished cloud run past review PASS (live post_pass) whose green PR has no auto-merge yet reads "review", but nothing works on it."""
        d = self.fixture(extra=[self.issue(20, ["in-progress"])])
        c = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
        c["prs"] = list(c.get("prs") or []) + [{"number": 90, "state": "OPEN", "body": "Fixes #20", "statusCheckRollup": [{"state": "SUCCESS"}]}]
        (d / "gh_cache.json").write_text(json.dumps(c), encoding="utf-8")
        (d / "working.json").write_text(json.dumps({"at": NOW, "n": 0, "labels": [], "ready": 0, "ready_nums": [], "held": {"owner": [], "core": []}}), encoding="utf-8")
        (d / "issue-20.lock").write_text("111\n", encoding="utf-8"); (d / "20").mkdir(); (d / "20" / "where").write_text("remote", encoding="utf-8")
        def row(): b = B.build(d, NOW, lambda pid: int(pid) == 111); r = b["running"][0]; return r["n"], r["state"], r["waits"], b["counts"]["working"]
        self.assertEqual(row(), (20, "review", False, 1))      # before the PASS: a review is work
        (d / "20" / "post_pass").write_text(str(os.getpid()), encoding="utf-8")
        self.assertEqual(row(), (20, "review", True, 0))
        why = [x["why"] for x in B.build(d, NOW, lambda pid: int(pid) == 111)["work"]["parts"]["working"]["items"] if x["n"] == 20]
        self.assertEqual(why, ["מחכה, בלי עובד"], "no agent is said to work on a row that only waits")
        for f in (d / "20" / "tester_wait", d / "stage-20"):      # the tester (its live pid) or a review round runs: a worker again
            f.write_text(str(os.getpid()) if f.name == "tester_wait" else "review", encoding="utf-8")
            self.assertEqual(row(), (20, "review", False, 1), f.name); f.unlink()
        (d / "20" / "where").write_text("local", encoding="utf-8")      # a local review writes no stage: not said to wait
        self.assertFalse(row()[2])

    def test_3546_express_worker_with_a_live_lock_shows_as_running(self):
        """#3546: an express / hand-started worker (labels manual + in-progress) holds a lock but the lane line does not count it: the board still shows it running within the minute."""
        d = self.fixture(extra=[self.issue(10, ["in-progress", "manual", "express"])])
        self.lane_line(d)
        (d / "issue-10.lock").write_text("111\n", encoding="utf-8"); (d / "issue-11.lock").write_text("222\n", encoding="utf-8")   # 222 = dead pid
        b = B.build(d, NOW, lambda pid: int(pid) == 111)
        self.assertEqual(b["lanes"]["issues"], [10]); self.assertEqual([r["n"] for r in b["running"]], [10])   # #3960: still listed as running
        self.assertEqual(b["counts"]["working"], 0)   # #3960: but the tile's count is the lane line's (it does not count hand-started / express runs)

    def test_3960_a_run_the_lane_line_does_not_count_does_not_raise_the_working_count(self):
        """#3960: a live lock or window (review, hand-started, express) is listed but the Workers tile count is the lane line's count."""
        d = self.fixture(extra=[self.issue(10, ["in-progress", "manual", "express"]), self.issue(11, ["in-progress"])])
        self.lane_line(d)
        (d / "issue-10.lock").write_text("111\n", encoding="utf-8"); (d / "issue-12.lock").write_text("112\n", encoding="utf-8")   # 12 = a review run, not in the lane line
        b = B.build(d, NOW, lambda pid: int(pid) in (111, 112))
        self.assertEqual(b["counts"]["working"], json.loads((d / "working.json").read_text(encoding="utf-8"))["n"])
        self.assertIn(10, b["lanes"]["issues"]); self.assertIn(12, b["lanes"]["issues"])

    def test_3546_old_number_keeps_its_value_and_says_its_age(self):
        """#3546 -> #3602 (owner 12 Dec): a source older than 15 min keeps the LAST value on its tile, marked stale with its source time (the view shows the age); usage counts by when the panel READ it."""
        d = self.fixture(); self.lane_line(d)
        (d / "usage.json").write_text(json.dumps({"at": NOW, "read_at": NOW - 7200, "buckets": [{"kind": "seven_day", "pct": 41}]}), encoding="utf-8")   # the file is fresh, its numbers are 2 h old
        by = {x["key"]: x for x in B.build(d, NOW)["tiles"]}
        self.assertFalse(by["week"]["unknown"]); self.assertEqual(by["week"]["value"], 41); self.assertTrue(by["week"]["stale"]); self.assertEqual(by["week"]["at"], NOW - 7200)
        self.assertFalse({x["key"]: x for x in B.build(self.fixture(), NOW)["tiles"]}["week"].get("stale"))
        (d / "usage.json").write_text(json.dumps({"at": NOW, "read_at": NOW - 600, "buckets": [{"kind": "seven_day", "pct": 41}]}), encoding="utf-8")
        self.assertFalse({x["key"]: x for x in B.build(d, NOW)["tiles"]}["week"].get("stale"))      # read 10 min ago = still current

    def test_3602_a_tile_never_says_no_data_while_it_ever_had_a_value(self):
        """#3602: walk every tile: a source goes old after a good write. The tile must carry its last value (and its age); 'no data' (no value, no `last`) only when there never was one.
        Fails with the list of tiles that are empty while a value existed, and the alarm list (stale_tiles) names every tile with an old source."""
        d = self.fixture(); self.lane_line(d); out = d / "board.json"
        B.write(d, out, NOW)                                                    # a good write: every tile has a value
        first = json.loads(out.read_text(encoding="utf-8"))["tiles"]
        self.assertEqual([x["key"] for x in first if x["value"] is None], [], "fixture: every tile has a value at first")
        later = NOW + 7200                                                      # two hours on, the factory wrote nothing: every source is old
        B.write(d, out, later)
        b = json.loads(out.read_text(encoding="utf-8")); by = {x["key"]: x for x in b["tiles"]}
        empty = [k for k in (x["key"] for x in first) if by[k]["value"] is None and (by[k].get("last") or {}).get("value") is None]
        self.assertEqual(empty, [], f"tiles empty while a value existed: {empty}")
        for x in b["tiles"]:
            if x["key"] == "health": self.assertEqual(x["value"], 1); continue   # #3956: a game site check that stopped is now a fault (one failing row), not unknown
            v = x["value"] if x["value"] is not None else x["last"]["value"]
            self.assertEqual(v, {y["key"]: y for y in first}[x["key"]]["value"], x["key"] + ": the last value is the one that was good")
        B.write(d, out, later + 60); b2 = json.loads(out.read_text(encoding="utf-8"))     # a second old write keeps the SAME last value (it is carried, not lost)
        self.assertEqual([x["key"] for x in b2["tiles"] if x["value"] is None and not x.get("last")], [])
        stale = dict(B.stale_tiles(b2, later + 60))
        self.assertTrue({"needs_you", "workers", "can_start", "done_today", "week"} <= set(stale), stale)   # health is rebuilt from what exists at each write: it has no source of its own
        self.assertTrue(all(a > B.TILE_FRESH_S for a in stale.values()), stale)
        self.assertEqual(B.stale_tiles(first and {"tiles": first}, NOW), [], "a fresh board has no stale tile")
        fresh = B.build(mk({}), NOW)                                            # never had a value: unknown, and no `last`
        self.assertTrue(all(x["unknown"] and "last" not in x for x in fresh["tiles"]))

    def test_3728_why_no_worker_names_a_reason(self):
        """#3728: lanes free + work ready + no pass cause = a reason with the time; unknown only when every source is unknown; never an English cause."""
        d = self.fixture(); self.lane_line(d)
        w = lambda cn: B._why_no_worker(d, NOW, None, cn, None)
        os.remove(d / "pass.json") if (d / "pass.json").exists() else None
        self.assertIn("יש מקום לעובד", w({"working": 0, "allowed": 24, "can_start": 40}))
        self.assertNotIn("עדיין לא ידועה", w({"working": 0, "allowed": 24, "can_start": 40}))
        (d / "pass.json").write_text(json.dumps({"at": NOW - 3600, "ready": 40, "idle_cause": ""}), encoding="utf-8")
        r = w({"working": 0, "allowed": 24, "can_start": 40}); self.assertIn("נכון ל־", r); self.assertNotIn("מאז", r); self.assertIn(B._hhmm(NOW - 3600), r)
        (d / "pass.json").write_text(json.dumps({"at": NOW, "ready": 3, "idle_cause": "some odd english cause"}), encoding="utf-8")
        r = w({"working": 0, "allowed": 24, "can_start": 40}); self.assertNotRegex(r, "[A-Za-z]")
        os.remove(d / "pass.json")
        self.assertIn("עדיין לא ידועה", w({"working": None, "allowed": None, "can_start": None}))

    def test_3728_week_tile_age_matches_usage_limit(self):
        """#3728: a usage reading 25 min old is still known (the limit is the health row's 30 min) and the tile says how old it is; 40 min old = unknown."""
        d = self.fixture(); self.lane_line(d)
        for age, unk in ((25, False), (40, True)):
            (d / "usage.json").write_text(json.dumps({"at": NOW - age * 60, "read_at": NOW - age * 60, "buckets": [{"kind": "seven_day", "pct": 41}]}), encoding="utf-8")
            os.utime(d / "usage.json", (NOW - age * 60, NOW - age * 60))
            wk = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["week"]
            self.assertEqual(wk["unknown"], unk, age)
            if not unk: self.assertIn("הקריאה בת 25 דקות", wk["why"])

    def test_3728_home_tiles_no_english(self):
        """#3728: no tile line on the console home holds an English word (digits and times only)."""
        d = self.fixture(); self.lane_line(d)
        for x in B.build(d, NOW)["tiles"]:
            self.assertNotRegex(re.sub(r"#\d+", "", x["why"]), "[A-Za-z]", x["key"])

    def test_six_tiles_value_why_and_source_time(self):
        d = self.fixture(); self.lane_line(d)
        t = B.build(d, NOW)["tiles"]
        self.assertEqual([x["key"] for x in t], ["needs_you", "workers", "can_start", "done_today", "health", "week"])
        for x in t:
            self.assertIsInstance(x["why"], str); self.assertTrue(x["why"], x["key"]); self.assertEqual(x["at"], NOW, x["key"]); self.assertFalse(x["unknown"], x["key"]); self.assertIsNotNone(x["value"], x["key"])
        by = {x["key"]: x for x in t}
        self.assertEqual(by["needs_you"]["value"], 2); self.assertIn("אישורי מיזוג", by["needs_you"]["why"]); self.assertIn("2 שעות", by["needs_you"]["why"])
        self.assertEqual(by["workers"]["value"], "0 מתוך 1"); self.assertIn("(לפי תקציב השבוע)", by["workers"]["why"]); self.assertNotIn("rule", by["workers"]["why"]); self.assertIn("מגבלת משימות הליבה", by["workers"]["why"]); self.assertNotIn("core limit", by["workers"]["why"])
        self.assertEqual(by["can_start"]["value"], 3); self.assertIn("1 חסומות", by["can_start"]["why"]); self.assertIn("1 מחכות לך", by["can_start"]["why"])
        self.assertEqual(by["health"]["value"], "תקין"); self.assertNotIn("עובד כשיש עבודה", by["health"]["why"]); self.assertEqual(by["week"]["value"], 41); self.assertIn("בקצב", by["week"]["why"])
        self.assertIn("אתמול", by["done_today"]["why"]); self.assertIn("באוויר", by["done_today"]["why"])

    def test_every_visible_text_is_hebrew(self):
        """All the why texts, the unknown-since texts and the work reasons are written in Hebrew at the source (the only Latin left are issue numbers, titles, alarm names, times)."""
        import re
        d = self.fixture(); self.lane_line(d)
        (d / "usage.json").unlink(); (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(3600)[:19] + "Z", "at": NOW, "run": "tests"}), encoding="utf-8")
        b = B.build(d, NOW)
        texts = [t["why"] for t in b["tiles"]] + [r["why"] for p in b["work"]["parts"].values() for r in p["reasons"]] + [i["why"] for p in b["work"]["parts"].values() for i in p["items"]]
        for t in texts:
            words = re.findall(r"[A-Za-z]{3,}", re.sub(r"#\d+ task \d+|task \d+|tests|ready-for-agent|later|core limit reached", "", t))
            self.assertTrue(re.search("[\u0590-\u05ff]", t) and not words, (t, words))
        self.assertTrue(all(isinstance(t["value"], (int, type(None))) or re.search("[\u0590-\u05ff]", t["value"]) for t in b["tiles"]))

    def test_missing_or_old_source_is_unknown_since_never_a_number(self):
        d = self.fixture(); self.lane_line(d)
        (d / "inspector_mod.json").write_text(json.dumps({"at": NOW - 5000, "owner_q": 2, "console_qs": []}), encoding="utf-8")   # old
        (d / "usage.json").unlink()                                                                                       # missing
        (d / "gh_cache.json").write_text(json.dumps({"ts": NOW - 5000, "open": [], "prs": []}), encoding="utf-8")         # old: can start, done today, work
        (d / "governor.json").write_text(json.dumps({"at": NOW - 5000, "lanes": 3}), encoding="utf-8")
        (d / "queue.json").write_text(json.dumps({"at": NOW - 5000, "order": [3]}), encoding="utf-8")
        os.utime(d / "working.json", (NOW - 5000, NOW - 5000)); w = json.loads((d / "working.json").read_text(encoding="utf-8")); w["at"] = NOW - 5000; (d / "working.json").write_text(json.dumps(w), encoding="utf-8")
        b = B.build(d, NOW); by = {x["key"]: x for x in b["tiles"]}
        for k in ("needs_you", "week", "workers", "can_start", "done_today"):
            self.assertIsNone(by[k]["value"], k); self.assertTrue(by[k]["unknown"], k); self.assertTrue(by[k]["why"].startswith("לא ידוע"), (k, by[k]["why"]))
        self.assertIn("מאז " + time.strftime("%H:%M", time.localtime(NOW - 5000)), by["needs_you"]["why"])
        self.assertIn("אין נתון עדכני מ", by["workers"]["why"]); self.assertNotIn("ישן מדי", by["workers"]["why"])   # #3397 review: no gender agreement with the label
        self.assertEqual(by["week"]["why"], "לא ידוע: עוד אין נתון מקובץ השימוש")
        self.assertIn("קובץ השימוש", by["week"]["why"]); self.assertEqual(b["counts"], {"working": 2, "allowed": None, "can_start": None, "extra": 0})   # #3591: working 2 = the running work the lanes / locks show (an estimate); allowed is unknown, so the tile stays unknown

    def test_stale_lane_line_with_running_work_is_an_estimate_not_no_data(self):
        """#3591 (owner 11 Dec: no 'no data' while work runs): a stale lane line but running work in the lanes / locks / labels -> the workers tile shows that count and says it is an estimate."""
        d = self.fixture(); self.lane_line(d)
        w = json.loads((d / "working.json").read_text(encoding="utf-8")); w["at"] = NOW - 5000; (d / "working.json").write_text(json.dumps(w), encoding="utf-8")
        b = B.build(d, NOW); t = {x["key"]: x for x in b["tiles"]}["workers"]
        self.assertIsNotNone(b["counts"]["working"]); self.assertIsNotNone(t["value"]); self.assertFalse(t["unknown"]); self.assertIn("ספירה לפי המקומות לעובדים והמנעולים", t["why"])
        self.assertTrue(str(t["value"]).startswith("≈") and b["working_estimate"])      # #3648: the tile value itself carries the estimate mark

    def test_governor_rule_is_a_short_hebrew_phrase(self):
        """#3397 review: the workers tile names the governor rule in Hebrew, never the English decision line."""
        tails = ("; override cap 1; week pace; ready/5h cap; floor 2; stop; efficiency; night; pace; behind; CI gate; owner override; governor rule; auto lanes", "")
        for rule, he in (("CI gate", "שער ה־CI: המצב הרע הוריד מקומות לעובדים"), ("behind +1", "מאחורי הקצב, נוספו מקומות לעובדים"), ("pace", "בלם הקצב היומי"), ("pace brake", "בלם הקצב היומי"),
                         ("use it or lose it", "ניצול התקציב שנשאר"), ("owner override", "הגדרה ידנית של הבעלים"), ("floor", "מינימום לעבודה מוכנה"),
                         ("governor rule", "כלל זמני של המווסת"), ("floor 2 (ready work)", "מינימום לעבודה מוכנה"), ("night floor 0 (over the week budget)", "לילה, מעל תקציב השבוע"),
                         ("stop", "המווסת עצר עבודה חדשה"), ("efficiency hold", "עצירת יעילות"), ("ready/5h cap", "תקרת 5 השעות"), ("week pace", "לפי תקציב השבוע"),
                         ("auto lanes", "מספר המקומות האוטומטי לעובדים"), ("measured cost", "לפי העלות שנמדדה")):
            self.assertEqual(B._rule_he(rule), he, rule)
            if rule.split()[0] in ("CI", "behind", "pace", "use", "owner", "floor", "governor") and rule not in ("pace brake", "floor 2 (ready work)"):
                self.assertEqual(B._rule_he(rule + ": 0 -> 2 lanes" + tails[0]), he, rule)   # a later step's word in the tail never changes the reason
        self.assertEqual(B._rule_he("floor 2 (ready work): 0 -> 2 lanes; owner override cap 1"), "מינימום לעבודה מוכנה")
        self.assertEqual(B._rule_he("CI gate: main red: 2 -> 1 lanes; ready/5h cap"), "שער ה־CI: המצב הרע הוריד מקומות לעובדים")
        self.assertNotIn("הגבלה", "".join(he for _, he in B.RULE_HE))
        self.assertIn("תקציב השבוע", B._rule_he("budget zero"))      # #3501: the week budget 0 has its own Hebrew reason, not the generic one
        self.assertEqual(B._zero_until({"budget_zero": {"until": 1_800_000_000.5}}), 1_800_000_000); self.assertIsNone(B._zero_until({})); self.assertIsNone(B._zero_until({"budget_zero": None}))
        self.assertEqual(B._rule_he(""), "סיבת המווסת לא רשומה"); self.assertEqual(B._rule_he("xyz"), "כלל של המתזמן")
        self.assertEqual(B._gov_rule({"line": "2 lanes | rule: floor 2 (ready work) | week 9%"}), "floor 2 (ready work)")
        self.assertEqual(B._gov_rule({"lane_rule": "credit: slow", "rule": "week pace"}), "credit: slow")
        self.assertEqual(B._gov_rule({"stop": True, "rule": "week pace"}), "stop")

    def test_3404_health_tile_counts_only_the_five_listed_rows(self):
        """The sixth row (no worker while work could start) is the strip's red mark, not a list row: a tile with a red problem over five green rows is wrong."""
        d = self.fixture(); self.lane_line(d)
        b = B.build(d, NOW); rows = {r["key"]: r["state"] for r in b["health"]}
        self.assertEqual(rows["no_worker"], "failing"); self.assertTrue(all(v == "ok" for k, v in rows.items() if k != "no_worker"))
        h = {x["key"]: x for x in b["tiles"]}["health"]; self.assertEqual(h["value"], "תקין"); self.assertNotIn("עובד כשיש עבודה", h["why"])
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(3600)[:19] + "Z", "at": NOW, "run": "tests / game"}), encoding="utf-8")
        h = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["health"]; self.assertEqual(h["value"], 1, "main tests failing + no_worker failing = ONE problem")
    def test_red_main_ci_names_the_check_since_when_and_the_fix_issue_with_its_state(self):
        fix = self.issue(30, ["ready-for-agent", "bug"], "main CI is red: tests / game fails", title="Fix main CI: tests / game is red")
        d = self.fixture(extra=[fix], finished=False); self.lane_line(d)
        gh = json.loads((d / "gh_cache.json").read_text(encoding="utf-8"))
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(3600)[:19] + "Z", "at": NOW, "run": "tests / game"}), encoding="utf-8")
        h = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["health"]
        self.assertEqual(h["value"], 1)
        self.assertIn("tests / game", h["why"]); self.assertIn("מאז " + time.strftime("%H:%M", time.localtime(NOW - 3600)), h["why"])
        self.assertIn("#30", h["why"]); self.assertIn("מוכנה", h["why"])
        (d / "gh_cache.json").write_text(json.dumps({**gh, "open": [i for i in gh["open"] if i["number"] != 30]}), encoding="utf-8")
        self.assertIn("אין משימת תיקון", {x["key"]: x for x in B.build(d, NOW)["tiles"]}["health"]["why"])

    def test_fix_issue_state_is_known_when_its_part_has_more_than_ITEMS_MAX_items(self):
        """#3397 review: part_of is built before the ITEMS_MAX cut, so a fix issue late in a long part still has its state."""
        more = [self.issue(100 + k, ["later"]) for k in range(B.ITEMS_MAX + 3)]
        fix = self.issue(200, ["later"], "", title="Fix main CI: tests / game is red")
        d = self.fixture(extra=more + [fix], finished=False); self.lane_line(d)
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(3600)[:19] + "Z", "at": NOW, "run": "tests / game"}), encoding="utf-8")
        b = B.build(d, NOW)
        self.assertGreater(b["work"]["parts"]["parked"]["n"], B.ITEMS_MAX); self.assertNotIn(200, [x["n"] for x in b["work"]["parts"]["parked"]["items"]])
        h = {x["key"]: x for x in b["tiles"]}["health"]["why"]
        self.assertIn("משימת תיקון #200 (בצד)", h); self.assertNotIn("מצב לא ידוע", h)

    # ---- #3401: Health = a fixed short list of facts true now; agent alarms are one folded line
    def ok_fixture(self):
        d = self.fixture(finished=False); self.lane_line(d); return d

    def test_3401_health_is_a_fixed_list_of_six_rows_each_with_state_sentence_and_since(self):
        b = B.build(self.ok_fixture(), NOW)
        self.assertEqual([r["key"] for r in b["health"]], ["main_tests", "deploy", "this_pc", "game_site", "usage", "no_worker"])
        for r in b["health"]:
            self.assertIn(r["state"], ("ok", "failing", "unknown")); self.assertTrue(r["text"]); self.assertIsInstance(r["since"], int); self.assertTrue(r["label"])
        self.assertEqual({r["state"] for r in b["health"]}, {"ok"})
        self.assertEqual({r["key"]: r["since"] for r in b["health"]}["deploy"], NOW - 600)   # since = the deploy, the source's own time
        h = {x["key"]: x for x in b["tiles"]}["health"]; self.assertEqual(h["value"], "תקין")

    def test_5768_voice_counts_come_from_the_watchdog_report(self):
        d = self.ok_fixture()
        report = dict(missing=1, unchecked=2, bad=3, waiting=4,
                      uncheckedSince=NOW - 3600, waitingSince=NOW - 7200)
        self.assertIsNone(B.build(d, NOW)["voice_health"])
        (d / "voice_health.json").write_text(json.dumps({"received": NOW, "report": report}))
        self.assertEqual(B.build(d, NOW)["voice_health"], report)
        self.assertIsNone(B.build(d, NOW + 1801)["voice_health"])

    def test_3401_since_is_when_the_condition_began_not_the_last_time_it_was_seen(self):
        d = self.ok_fixture()
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(3600)[:19] + "Z", "at": NOW, "run": "tests"}), encoding="utf-8")
        r1 = {r["key"]: r for r in B.build(d, NOW)["health"]}["main_tests"]
        self.assertEqual((r1["state"], r1["since"]), ("failing", NOW - 3600))   # the source's own begin time
        d2 = self.fixture(); self.lane_line(d2)   # nothing runs while 3 can start; the source has no begin time
        prev = [{"key": "no_worker", "state": "failing", "since": NOW - 1500}]
        self.assertEqual({r["key"]: r for r in B.build(d2, NOW, prev_health=prev)["health"]}["no_worker"]["since"], NOW - 1500)   # kept while the state is the same
        prev = [{"key": "no_worker", "state": "ok", "since": NOW - 1500}]
        self.assertEqual({r["key"]: r for r in B.build(d2, NOW, prev_health=prev)["health"]}["no_worker"]["since"], NOW)   # it was ok before: it began now
        self.assertEqual({r["key"]: r for r in B.build(d2, NOW)["health"]}["no_worker"]["since"], NOW)

    def test_3401_since_stays_at_the_first_failure_over_consecutive_failures(self):
        """Main red over two commits, or two failed deploys in a row: since is the FIRST one, never the newest."""
        d = self.ok_fixture()
        ci = lambda at, commit: json.dumps({"state": "FAILURE", "oid": commit, "committedDate": iso(NOW - at)[:19] + "Z", "at": NOW, "run": "tests"})
        (d / "main_ci.json").write_text(ci(NOW - 3600, "a"), encoding="utf-8")
        put_deploy(d, 3000, "failure")
        b1 = B.build(d, NOW); r1 = {r["key"]: r for r in b1["health"]}
        self.assertEqual((r1["main_tests"]["since"], r1["deploy"]["since"]), (NOW - 3600, NOW - 3000))
        T2 = NOW + 600   # a newer commit, still red, and a second failed deploy
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "committedDate": iso(-300)[:19] + "Z", "at": T2, "run": "tests"}), encoding="utf-8")
        put_deploy(d, -300, "failure", "b" * 40, 222, older=[(3000, "failure", SHA, 111, "failure")])
        (d / "watchdog.beat").write_text(str(T2), encoding="utf-8")
        r2 = {r["key"]: r for r in B.build(d, T2, prev_health=b1["health"])["health"]}
        self.assertEqual((r2["main_tests"]["state"], r2["main_tests"]["since"]), ("failing", NOW - 3600))
        self.assertEqual((r2["deploy"]["state"], r2["deploy"]["since"]), ("failing", NOW - 3000))
        # it went green in between: the next failure is a NEW condition and starts again
        green = [dict(r, state="ok") if r["key"] == "main_tests" else r for r in b1["health"]]
        r3 = {r["key"]: r for r in B.build(d, T2, prev_health=green)["health"]}
        self.assertGreater(r3["main_tests"]["since"], NOW - 3600)

    def test_3954_this_pc_runs_without_a_break_only_while_the_board_kept_looking_and_the_site_row_says_when_it_was_checked(self):
        d = self.ok_fixture(); out = d / "board.json"
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "told": {}}), encoding="utf-8")
        rows = lambda: {r["key"]: r for r in json.loads(out.read_text(encoding="utf-8"))["health"]}
        def old(age):
            b = B.build(d, NOW); b["at"] = NOW - age
            for r in b["health"]: r["since"] = NOW - 9000
            out.write_text(json.dumps(b), encoding="utf-8"); B.write(d, out, NOW)
            return rows()
        self.assertEqual(old(60)["this_pc"]["since"], NOW - 9000)
        self.assertEqual(old(B.LOOP_STALE_S + 60)["this_pc"]["since"], NOW)
        self.assertTrue(rows()["game_site"]["checked_local"])

    def test_3401_game_site_is_unknown_when_the_live_page_could_not_be_read(self):
        d = self.ok_fixture()
        gs = lambda: {r["key"]: r for r in B.build(d, NOW)["health"]}["game_site"]
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "read": True, "told": {}}), encoding="utf-8")
        self.assertEqual(gs()["state"], "ok")
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "read": False, "told": {}}), encoding="utf-8")   # fetch failed: a fresh check, no problem, no evidence
        g = gs(); self.assertEqual(g["state"], "failing"); self.assertIn("לא נקרא", g["text"])   # #3956: a page that cannot be read is a fault with a reason, since when and who handles it
        self.assertIn("המשגיח", g["text"]); self.assertEqual(g["since"], NOW - 60)
        h = {x["key"]: x for x in B.build(d, NOW)["tiles"]}["health"]; self.assertFalse(h["value"] == "תקין")   # never a green tile on it
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "told": {}}), encoding="utf-8")   # an older file without `read`: as before
        self.assertEqual(gs()["state"], "ok")

    def test_3401_a_condition_that_ended_is_gone_at_the_next_snapshot(self):
        d = self.ok_fixture()
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "at": NOW, "run": "tests"}), encoding="utf-8")
        b1 = B.build(d, NOW); self.assertEqual({r["key"]: r["state"] for r in b1["health"]}["main_tests"], "failing")
        self.assertEqual({x["key"]: x for x in b1["tiles"]}["health"]["value"], 1)
        T2 = NOW + 120   # the fake clock: two minutes later main is green again and every source was rewritten
        for name, body in (("main_ci.json", {"state": "SUCCESS", "oid": "c", "at": T2}), ("gh_cache.json", None), ("usage.json", None), ("governor.json", None), ("queue.json", None), ("inspector_mod.json", None)):
            f = d / name
            if body is None: x = json.loads(f.read_text(encoding="utf-8")); x["at" if "at" in x else "ts"] = T2; body = x
            f.write_text(json.dumps(body), encoding="utf-8")
        w = json.loads((d / "working.json").read_text(encoding="utf-8")); w["at"] = T2; (d / "working.json").write_text(json.dumps(w), encoding="utf-8")
        (d / "watchdog.beat").write_text(str(T2), encoding="utf-8"); (d / "live_check.json").write_text(json.dumps({"checked": T2, "told": {}}), encoding="utf-8")
        b2 = B.build(d, T2, prev_health=b1["health"])
        r = {r["key"]: r for r in b2["health"]}["main_tests"]
        self.assertEqual((r["state"], r["since"]), ("ok", T2))   # ended: ok, and its since starts now, never the old failing time
        h = {x["key"]: x for x in b2["tiles"]}["health"]; self.assertEqual(h["value"], "תקין"); self.assertNotIn("נכשלה", h["why"])

    def test_3401_a_source_older_than_its_limit_is_unknown_never_red_or_green(self):
        d = self.ok_fixture()
        (d / "watchdog.beat").write_text(str(NOW - B.LOOP_STALE_S - 1), encoding="utf-8")
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - B.LIVE_STALE_S - 1, "told": {"x": NOW - 9000}}), encoding="utf-8")   # old AND it holds a problem: still unknown
        (d / "main_ci.json").write_text(json.dumps({"state": "FAILURE", "oid": "b", "at": NOW - B.LOOP_STALE_S - 1, "run": "t"}), encoding="utf-8")
        (d / "usage.json").unlink()
        b = B.build(d, NOW); by = {r["key"]: r for r in b["health"]}
        for k in ("this_pc", "main_tests", "usage"): self.assertEqual(by[k]["state"], "unknown", k)
        self.assertEqual(by["game_site"]["state"], "failing"); self.assertIn("המשגיח", by["game_site"]["text"])   # #3956: a stale site check is a fault, not "no data"
        h = {x["key"]: x for x in b["tiles"]}["health"]
        self.assertNotEqual(h["value"], "תקין")   # #3956: the stale site check is failing now, the tile is never green
        c = json.loads((d / "gh_cache.json").read_text(encoding="utf-8")); c.pop("deploys"); c.pop("deploy_runs"); (d / "gh_cache.json").write_text(json.dumps(c), encoding="utf-8")
        self.assertEqual({r["key"]: r for r in B.build(d, NOW)["health"]}["deploy"]["state"], "unknown")

    def test_3401_failing_rows_name_their_cause_and_count_in_the_tile(self):
        d = self.ok_fixture()
        put_deploy(d, 900, "failure")
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "told": {"build:abc": NOW - 1200, "voice:abc": NOW - 600}}), encoding="utf-8")
        u = json.loads((d / "usage.json").read_text(encoding="utf-8")); u["at"] = NOW; u["read_at"] = NOW - 3 * 3600; (d / "usage.json").write_text(json.dumps(u), encoding="utf-8")
        b = B.build(d, NOW); by = {r["key"]: r for r in b["health"]}
        self.assertEqual((by["deploy"]["state"], by["deploy"]["since"]), ("failing", NOW - 900))
        self.assertEqual((by["game_site"]["state"], by["game_site"]["since"]), ("failing", NOW - 1200))   # the FIRST problem time
        self.assertEqual(by["usage"]["state"], "failing")
        self.assertEqual({x["key"]: x for x in b["tiles"]}["health"]["value"], 3)

    def test_3401_two_rows_never_contradict_the_10_dec_case(self):
        """Nothing runs together with over the cap: the no-worker row and the workers tile read the SAME counts; with 3 working and 2 allowed the row is ok, with 0 working it is failing and never says over the cap."""
        d = self.fixture(finished=False); self.lane_line(d)
        b = B.build(d, NOW); self.assertEqual((b["counts"]["working"], b["counts"]["allowed"]), (2, 1))   # over the cap
        self.assertEqual({r["key"]: r["state"] for r in b["health"]}["no_worker"], "ok")                  # so something runs: never 'nothing runs'
        d2 = self.fixture(); self.lane_line(d2)
        b2 = B.build(d2, NOW); nw = {r["key"]: r for r in b2["health"]}["no_worker"]
        self.assertEqual((b2["counts"]["working"], nw["state"]), (0, "failing")); self.assertNotIn("מעל", nw["text"])
        for bb in (b, b2):
            self.assertEqual(sum(r["key"] == "no_worker" and r["state"] == "failing" for r in bb["health"]) and bb["counts"]["working"], 0)   # failing only at 0 working
            self.assertNotIn("alarms", bb)   # no 'LANES OVER' row beside it

    def test_3401_agent_alarms_never_count_in_health_or_needs_you(self):
        inc = {f"A{i}": {"kind": "alarm", "source": "s", "owner": "orchestrator", "opened": NOW - 600, "last": NOW - 10, "repeats": 1} for i in range(4)}
        d = self.ok_fixture(); (d / "journal_state.json").write_text(json.dumps({"incidents": inc}), encoding="utf-8")
        b = B.build(d, NOW); by = {x["key"]: x for x in b["tiles"]}
        self.assertEqual(b["agent_alarms"]["count"], 4)
        self.assertEqual((by["health"]["value"], by["needs_you"]["value"]), ("תקין", 2))   # the same as with no alarm at all
        self.assertEqual(sum(r["state"] == "failing" for r in b["health"]), 0)

    # ---- #3726: ONE list of "needs you" (open questions + open merge cards + open to-do steps); the tile number is its length, the panel reads the same list
    def with_todos(self, days, qs=None):
        d = self.fixture(finished=False); self.lane_line(d)
        m = json.loads((d / "inspector_mod.json").read_text(encoding="utf-8"))
        m["todos"] = [{"key": f"t{i}", "kind": "step", "title": f"צעד {i}", "at": NOW - int(x * 86400)} for i, x in enumerate(days)]
        if qs is not None: m["console_qs"] = qs; m["owner_q"] = len(qs)
        (d / "inspector_mod.json").write_text(json.dumps(m), encoding="utf-8")
        return d

    def test_3726_tile_number_is_the_length_of_the_one_needs_you_list(self):
        d = self.with_todos([1, 8, 12]); b = B.build(d, NOW); tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
        items = B.needs_you_items(json.loads((d / "inspector_mod.json").read_text(encoding="utf-8")), NOW)
        self.assertEqual([i["kind"] for i in items].count("todo"), 3); self.assertEqual(len(items), 5)   # 1 merge card + 1 question + 3 steps
        self.assertEqual(tile["value"], len(items)); self.assertEqual(tile["value"], 5)
        self.assertEqual(b["owner_q"], 5); self.assertEqual(len(b["owner_qs"]), 5)      # the panel: the same number and the same rows

    def test_3726_the_old_zero_case_one_merge_card_and_no_steps_is_one_everywhere(self):
        d = self.with_todos([], qs=[{"text": "אישור מיזוג #4", "en": "", "window": "#4", "url": "", "at": iso(60)[:19] + "Z"}])
        b = B.build(d, NOW); tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
        self.assertEqual((tile["value"], b["owner_q"], len(b["owner_qs"])), (1, 1, 1))

    def test_3726_why_names_the_three_counts_and_the_oldest_wait(self):
        why = {x["key"]: x for x in B.build(self.with_todos([1, 8, 12]), NOW)["tiles"]}["needs_you"]["why"]
        for w in ("1 אישורי מיזוג", "1 שאלות", "3 צעדים", "12 ימים"): self.assertIn(w, why)      # the oldest wait is the 12-day step (the merge card waits 2 h)
        self.assertIn("2 ישנים", why)
        self.assertEqual({x["key"]: x for x in B.build(self.with_todos([], qs=[]), NOW)["tiles"]}["needs_you"]["why"], "שום דבר לא מחכה לך")

    def test_3726_a_step_older_than_7_days_is_marked_old(self):
        rows = B.build(self.with_todos([1, 6.9, 7.1, 12]), NOW)["owner_qs"]
        steps = [r for r in rows if r.get("todo")]
        self.assertEqual({r["text"]: r["old"] for r in steps}, {"צעד 0": False, "צעד 1": False, "צעד 2": True, "צעד 3": True})
        self.assertEqual([r["text"] for r in steps], ["צעד 3", "צעד 2", "צעד 1", "צעד 0"])      # oldest first
        self.assertFalse(any(r.get("old") for r in rows if not r.get("todo")))      # a question or a merge card is never 'old'

    def test_3726_unknown_steps_make_the_tile_unknown_never_a_short_count(self):
        d = self.with_todos([1]); m = json.loads((d / "inspector_mod.json").read_text(encoding="utf-8")); m["todos"] = None
        (d / "inspector_mod.json").write_text(json.dumps(m), encoding="utf-8")
        b = B.build(d, NOW); tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
        self.assertTrue(tile["unknown"]); self.assertIsNone(tile["value"]); self.assertIsNone(b["owner_q"]); self.assertIsNone(b["owner_qs"])

    def test_3401_write_keeps_since_between_snapshots(self):
        d = self.fixture(); self.lane_line(d)
        B.write(d, d / "board.json", NOW, None)
        first = {r["key"]: r for r in json.loads((d / "board.json").read_text(encoding="utf-8"))["health"]}["no_worker"]
        self.assertEqual(first["state"], "failing"); self.assertEqual(first["since"], NOW)
        T2 = NOW + 300
        for f, k in (("working.json", "at"), ("gh_cache.json", "ts"), ("governor.json", "at"), ("queue.json", "at"), ("usage.json", "at"), ("inspector_mod.json", "at"), ("main_ci.json", "at")):
            x = json.loads((d / f).read_text(encoding="utf-8")); x[k] = T2; (d / f).write_text(json.dumps(x), encoding="utf-8")
        (d / "watchdog.beat").write_text(str(T2), encoding="utf-8")
        B.write(d, d / "board.json", T2, None)
        again = {r["key"]: r for r in json.loads((d / "board.json").read_text(encoding="utf-8"))["health"]}["no_worker"]
        self.assertEqual((again["state"], again["since"]), ("failing", NOW))   # the condition began at the first snapshot, not now

    # ---- #3725: the deploy fact comes from the GitHub cache (deploy.yml), never from the old local stats.jsonl
    def test_3725_the_deploy_is_the_newest_one_in_the_github_cache_not_the_old_local_record(self):
        d = self.ok_fixture()
        (d / "stats.jsonl").write_text(json.dumps({"ts": NOW - 16 * 86400, "event": "deploy", "ok": True, "issue": 0}) + "\n", encoding="utf-8")   # 16 days old, must not count
        put_deploy(d, 300)
        b = B.build(d, NOW)
        self.assertEqual((b["deploy"]["at"], b["deploy"]["ok"], b["deploy"]["sha"]), (NOW - 300, True, SHA[:7]))
        row = {r["key"]: r for r in b["health"]}["deploy"]
        self.assertEqual((row["state"], row["since"]), ("ok", NOW - 300)); self.assertIn(B._hhmm(NOW - 300), row["text"]); self.assertIn(SHA[:7], row["text"])
        c = json.loads((d / "gh_cache.json").read_text(encoding="utf-8")); c.pop("deploys"); c.pop("deploy_runs"); (d / "gh_cache.json").write_text(json.dumps(c), encoding="utf-8")
        self.assertIsNone(B.build(d, NOW)["deploy"])   # no GitHub data = unknown, never the 16-day-old local record
        self.assertEqual({r["key"]: r for r in B.build(d, NOW)["health"]}["deploy"]["state"], "unknown")

    def test_3725_a_cancelled_run_is_not_a_deploy_and_an_older_success_stays_the_last_deploy(self):
        d = self.ok_fixture()
        put_deploy(d, 200, "failure", "c" * 40, 222, conclusion="cancelled", older=[(5000, "success", SHA, 111, "success")])   # a cancelled job still posts a failed status
        b = B.build(d, NOW)
        self.assertEqual((b["deploy"]["at"], b["deploy"]["ok"], b["deploy"]["sha"]), (NOW - 5000, True, SHA[:7]))
        self.assertEqual({r["key"]: r for r in b["health"]}["deploy"]["state"], "ok")
        put_deploy(d, 200, "success", "c" * 40, 222, conclusion="cancelled", older=[(5000, "success", SHA, 111, "success")])   # a SUCCESS status counts even when its run is listed cancelled
        b = B.build(d, NOW); self.assertEqual((b["deploy"]["at"], b["deploy"]["ok"], b["deploy"]["sha"]), (NOW - 200, True, "c" * 7))
        put_deploy(d, 200, "failure", "c" * 40, 222, conclusion="failure", older=[(5000, "success", SHA, 111, "success")])   # a real failure counts
        b = B.build(d, NOW); self.assertEqual((b["deploy"]["at"], b["deploy"]["ok"]), (NOW - 200, False))
        self.assertEqual({r["key"]: r for r in b["health"]}["deploy"]["state"], "failing")

    def test_3725_a_time_older_than_today_shows_its_date(self):
        d = self.ok_fixture()
        for ago, dated in ((600, False), (16 * 86400, True)):
            put_deploy(d, ago); b = B.build(d, NOW)
            day = time.strftime("%d.%m", time.localtime(NOW - ago))
            row = {r["key"]: r for r in b["health"]}["deploy"]["text"]
            self.assertEqual(day in row, dated, row); self.assertIn(B._hhmm(NOW - ago), row)
            hr = {r["key"]: r for r in b["health"]}["deploy"]
            self.assertEqual(day in hr["since_local"], dated, hr["since_local"]); self.assertIn(B._hhmm(NOW - ago), hr["since_local"])   # the "since" time of every Health row too
            done = {t["key"]: t for t in b["tiles"]}["done_today"]["why"]
            self.assertEqual(day in done, dated, done)

    def test_3725_the_game_site_check_names_the_commit_it_compared_and_must_match_the_last_deploy(self):
        d = self.ok_fixture(); put_deploy(d, 300)
        gs = lambda: {r["key"]: r for r in B.build(d, NOW)["health"]}["game_site"]
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "read": True, "told": {}, "ok": {"sha": SHA[:7]}}), encoding="utf-8")
        self.assertEqual(gs()["state"], "ok"); self.assertIn(SHA[:7], gs()["text"])
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "read": True, "told": {}, "ok": {"sha": "9999999"}}), encoding="utf-8")   # the check compared an older commit
        self.assertEqual(gs()["state"], "ok"); self.assertIn(SHA[:7], gs()["text"]); self.assertIn("9999999", gs()["text"])   # #3956: a deploy younger than the limit waits its turn: not "no data", not "verified"
        self.assertNotIn("תואם", gs()["text"]); self.assertIn("עוד לא נבדק", gs()["text"])
        put_deploy(d, B.LIVE_WAIT_S + 60)   # still behind after the limit: a fault with reason, since when (the deploy) and who handles it
        g = gs(); self.assertEqual(g["state"], "failing"); self.assertEqual(g["since"], NOW - B.LIVE_WAIT_S - 60); self.assertIn("המשגיח", g["text"]); self.assertIn(SHA[:7], g["text"])
        put_deploy(d, 300)
        (d / "live_check.json").write_text(json.dumps({"checked": NOW - 60, "read": True, "told": {"build:" + SHA[:7]: NOW - 100}}), encoding="utf-8")
        self.assertEqual(gs()["state"], "failing")

    def test_3725_board_writes_make_no_github_call(self):
        d = self.ok_fixture(); put_deploy(d, 300)
        with mock.patch("subprocess.run", side_effect=AssertionError("gh called")), mock.patch("subprocess.Popen", side_effect=AssertionError("gh called")):
            self.assertEqual(B.build(d, NOW)["deploy"]["sha"], SHA[:7])

    def test_4015_balance_has_one_assignment_per_line(self):
        import inspect
        src = inspect.getsource(B._balance).splitlines()
        multi = [l.strip() for l in src if re.match(r"\s+\w+, \w+ = \w+\(.*\), \w+\(", l)]
        self.assertEqual(multi, [], "split dense multi-assignment lines in _balance for readability")

class Areas3957(unittest.TestCase):
    """#3957: the per-tag rows in board.json and the memory of closed issues beside it."""
    def test_rows_in_board_json_and_the_done_memory(self):
        it = lambda n, labels, **k: {"number": n, "title": f"T{n}", "state": "OPEN", "labels": [{"name": x} for x in labels], "body": "", **k}
        d = mk({"gh_cache.json": {"ts": NOW, "open_complete": True, "open": [it(1, ["area:dot", "ready-for-human"]), it(2, [])],
                                  "closed": [it(3, ["area:dot"], closedAt=iso(3600))], "closed_total": 1, "prs": []}})
        B.write(d, d / "board.json", NOW)
        b = json.loads((d / "board.json").read_text(encoding="utf-8"))
        rows = {r["key"]: r for r in b["areas"]["rows"]}
        subs = {r["key"]: r for r in rows["dot"]["subs"]}            # the sub-project rows of the config list; these issues name none
        self.assertEqual([subs["none"][k] for k in ("open", "waits", "done_7d")], [1, 1, 1])
        self.assertEqual(rows["panel"]["subs"], [])
        self.assertEqual([rows["dot"][k] for k in ("open", "working", "waits", "blocked", "done_24h", "done_7d")], [1, 0, 1, 0, 1, 1])
        self.assertEqual(rows["none"]["open"], 1)
        self.assertNotIn("area_done", b)
        self.assertIn("3", json.loads((d / "area_done.json").read_text(encoding="utf-8"))["closed"])

    def test_no_complete_open_list_is_unknown(self):
        self.assertIsNone(B.build(mk({}), NOW)["areas"])

class Redesign3954(unittest.TestCase):
    """#3954: the data of the redesigned panel (board_day): nothing is invented, what is not recorded stays empty."""
    def test_steps_are_do_now_and_what_waits_for_them(self):   # #5060: a step that waits is not in owner_todo's list, so it is `owner_later`, never a second list here
        import board_day as D
        gh = {"open": [{"number": 1, "title": "Step", "body": ""}, {"number": 2, "title": "Held step", "body": "Blocked by: #3"}, {"number": 3, "title": "Blocker", "body": ""},
                       {"number": 4, "title": "Waits for step", "body": "Blocked by: #1"}]}
        rows = [{"title": "one", "issue": 1, "repo": "o/r", "steps": ["להריץ: python x.py"], "at": NOW - 60}, {"title": "two", "issue": 2, "repo": "o/r", "at": NOW - 90}]
        s = D.steps(rows, gh, "", NOW)
        self.assertEqual(sorted(s), ["do"], "one list: there is no second `later` here")
        self.assertEqual([x["title"] for x in s["do"]], ["one", "two"])
        self.assertEqual((s["do"][0]["cmd"], s["do"][0]["url"]), ("python x.py", "https://github.com/o/r/issues/1")); self.assertIn("#4", s["do"][0]["waits"])
        self.assertIsNone(D.steps(None, gh, "", NOW))

    def test_hour_below_and_not_measured(self):
        import board_day as D
        smp = lambda w, a, r, why="": {"ts": NOW, "w": w, "a": a, "r": r, "why": why}
        h = D.hour_workers([smp(1, 3, 5, "ci gate")] * 2 + [smp(3, 3, 5)] * 10, NOW - 3600, NOW)
        self.assertEqual([h[k] for k in ("run", "sug", "short_min", "gap_min")], [1, 3, 10, 0]); self.assertTrue(h["why"])
        self.assertNotIn("below_min", h, "#4136: one key for the short minutes")
        none = D.hour_workers([], NOW - 3600, NOW)
        self.assertEqual((none["run"], none["sug"], none["gap_min"]), (None, None, 60))
        idle = D.hour_workers([smp(0, 3, 0)] * 12, NOW - 3600, NOW)
        self.assertEqual(idle["short_min"], 0, "nothing to start is not a shortfall")

    def test_workers_say_why_more_or_fewer(self):
        import board_day as D
        w = lambda working, allowed, run=(): D.workers([], {"counts": {"working": working, "allowed": allowed, "can_start": 4}, "running": list(run)}, "rule", NOW)
        over = w(4, 1, [{"labels": ["express"]}])
        self.assertEqual((over["over"], over["under"]), (3, 0)); self.assertIn("דחופה", over["why_over"]); self.assertTrue(over["short"])
        self.assertTrue(w(2, 1)["why_over"], "no record: said so")
        under = w(1, 3); self.assertEqual((under["under"], under["over"]), (2, 0)); self.assertIn("rule", under["why_suggested"])
        self.assertEqual(w(None, 3)["under"], 0)

    def test_health_row_says_who_or_that_nobody_is_listed(self):
        import board_day as D
        rows = [{"key": "usage", "state": "failing", "text": "x"}, {"key": "deploy", "state": "failing", "text": "משימת תיקון #7 (מחכה)"}, {"key": "this_pc", "state": "ok", "text": "y"}]
        who = D.health_who({"health": rows}, mk({}), NOW)
        self.assertEqual(who["usage"]["who"], "אין מטפל רשום"); self.assertIn("#7", who["deploy"]["who"]); self.assertNotIn("this_pc", who)

    def test_day_covers_the_last_24_hours(self):
        import board_day as D
        first = D._floor_hour(NOW) - 23 * 3600
        merged = lambda t, n: {"ts": t, "event": "pr_merged", "task": n, "detail": {"pr": 100 + n}}
        day = D.day([merged(first - 60, 1), merged(first + 60, 2), merged(NOW - 1, 3)], {}, {}, [], NOW)
        hours = day["hours"]
        self.assertEqual(len(hours), 24)
        self.assertEqual([h["ts"] for h in hours], [first + i * 3600 for i in range(23, -1, -1)], "newest first, one row per hour")
        self.assertEqual([h["now"] for h in hours], [True] + [False] * 23)
        self.assertEqual([e["n"] for h in hours for e in h["events"] if e["t"] == "done"], [3, 2], "older than 24 hours is left out")
        midnight = D._midnight(NOW)
        self.assertEqual([h["yday"] for h in hours], [h["ts"] < midnight for h in hours])
        self.assertEqual(day["summary"]["done"], sum(1 for t in (first + 60, NOW - 1) if D._floor_hour(t) >= midnight), "the sums are today only")
        self.assertIsNone(D.day(None, {}, {}, [], NOW), "no journal: unknown")

    def test_4104_hour_follows_the_minutes_of_the_log(self):
        import board_day as D
        h0 = NOW - 3600
        smp = lambda i, w, a, r, why="": {"ts": h0 + i * 300, "w": w, "a": a, "r": r, "why": why}
        # 3 short samples (15 min) apart in two stretches, 6 with a worker, the rest nothing recommended and nothing ran
        s = [smp(0, 0, 1, 5, "day limit"), smp(1, 0, 1, 5, "day limit"), smp(2, 1, 1, 5), smp(3, 1, 1, 5), smp(4, 1, 1, 5), smp(5, 1, 1, 5),
             smp(6, 0, 1, 5, "governor"), smp(7, 1, 1, 5), smp(8, 1, 1, 5), smp(9, 0, 0, 0), smp(10, 0, 0, 0), smp(11, 0, 0, 0)]
        h = D.hour_workers(s, h0, NOW)
        self.assertEqual([h["short_min"], h["run_min"], h["gap_min"]], [15, 30, 0], "red = short minutes, blue = minutes a worker ran, not one value for the hour")
        self.assertEqual(h["spans"], [[D._hhmm(h0), D._hhmm(h0 + 600)], [D._hhmm(h0 + 1800), D._hhmm(h0 + 2100)]], "only the short stretches, not first-to-last")
        self.assertEqual(h["why"], "מגבלת היום נוצלה", "a day-limit stop says day limit; the governor fallback is no cause")
        quiet = D.hour_workers([smp(i, 0, 0, 0) for i in range(12)], h0, NOW)
        self.assertEqual([quiet["short_min"], quiet["run_min"], quiet["gap_min"], quiet["run"]], [0, 0, 0, 0], "a measured empty hour")
        five = D.hour_workers([smp(0, 1, 0, 0)] + [smp(i, 0, 0, 0) for i in range(1, 12)], h0, NOW)
        self.assertEqual([five["run_min"], five["short_min"]], [5, 0], "5 minutes of work is 5 minutes")
        nor = D.hour_workers([smp(0, 0, 1, 5, "governor")], h0, NOW)
        self.assertEqual(nor["why"], "", "no recorded blocker stays empty here; the view says no recorded reason")

    def test_4104_real_sample_jitter_is_one_stretch(self):
        import board_day as D
        h0 = NOW - 3600
        ts = [h0 + 100 + 280 * i for i in range(4)] + [h0 + 100 + 280 * 3 + 900]     # four short samples ~280 s apart, then a later one
        s = [{"ts": t, "w": 0, "a": 1, "r": 3, "why": ""} for t in ts]
        h = D.hour_workers(s, h0, NOW)
        self.assertEqual(len(h["spans"]), 2, "jittered samples are one stretch, a 15 min hole splits")

    def test_4104_more_ran_than_allowed_is_counted_apart(self):
        import board_day as D
        h0 = NOW - 3600
        smp = lambda i, w, a, r, ex=0, ow=0: {"ts": h0 + i * 300, "w": w, "a": a, "r": r, "why": "", "ex": ex, "ow": ow}
        # fixed log: 3 over (allowed 1: 2 workers, then 3 with 1 express + 1 owner), 2 short, 3 normal, 4 idle
        s = [smp(0, 2, 1, 5, 1, 0), smp(1, 3, 1, 5, 1, 1), smp(2, 2, 1, 5, 1, 1), smp(3, 0, 1, 5), smp(4, 0, 1, 5), smp(5, 1, 1, 5), smp(6, 1, 1, 5), smp(7, 1, 1, 5)] + [smp(i, 0, 0, 0) for i in range(8, 12)]
        h = D.hour_workers(s, h0, NOW)
        self.assertEqual([h["over_min"], h["over_n"], h["over_express"], h["over_owner"], h["short_min"], h["run_min"]], [15, 2, 1, 1, 10, 30], "over is not short; run_min holds the over minutes too")
        none = D.hour_workers([smp(i, 1, 1, 5) for i in range(12)], h0, NOW)
        self.assertEqual([none["over_min"], none["over_n"]], [0, 0])
        old = D.hour_workers([{"ts": h0, "w": 2, "a": 1, "r": 1, "why": ""}], h0, NOW)
        self.assertEqual((old["over_min"], old["over_express"], old["over_owner"]), (5, None, None), "an old sample without the counts: unknown, never 0")

    def test_4104_now_line_counts_express_and_owner_apart(self):
        import board_day as D
        run = [{"labels": ["express", "in-progress"]}, {"labels": ["manual", "owner-worker"]}, {"labels": ["express", "owner-now"]}, {"labels": []}]
        w = D.workers([], {"counts": {"working": 5, "allowed": 2, "can_start": 4}, "running": run}, "rule", NOW)
        self.assertEqual((w["over"], w["over_express"], w["over_owner"]), (3, 2, 1))
        self.assertIn("3 עובדים מעל המומלץ", w["why_over"]); self.assertIn("2 עבודות דחופות", w["why_over"]); self.assertIn("עבודה אחת שלך", w["why_over"])

    def test_4104_only_express_is_a_cause_capped_at_the_excess(self):
        import board_day as D
        run = [{"labels": ["express"]}, {"labels": ["fast-path"]}, {"labels": ["manual", "owner-worker"]}]
        w = D.workers([], {"counts": {"working": 3, "allowed": 2, "can_start": 1}, "running": run}, "rule", NOW)
        self.assertEqual((w["over"], w["over_express"], w["over_owner"]), (1, 1, 1), "2 express but 1 over: the cause is capped at 1")
        self.assertIn("עבודה דחופה אחת", w["why_over"]); self.assertIn("בנוסף עבודה אחת שלך, מחוץ לספירה", w["why_over"])
        self.assertIn("היא לא נספרת", w["why_over"]); self.assertNotIn("הן לא נספרות", w["why_over"])
        o = D.workers([], {"counts": {"working": 3, "allowed": 2, "can_start": 1}, "running": [{"labels": ["manual"]}]}, "rule", NOW)
        self.assertEqual(o["over_express"], 0); self.assertTrue(o["why_over"].startswith("הסיבה לא רשומה")); self.assertIn("שלך", o["why_over"])

    def test_5177_two_express_over_reads_in_the_plural(self):
        import board_day as D
        w = D.workers([], {"counts": {"working": 4, "allowed": 2, "can_start": 1}, "running": [{"labels": ["express"]}, {"labels": ["express"]}]}, "rule", NOW)
        self.assertIn("הן לא נספרות", w["why_over"]); self.assertNotIn("היא לא נספרת", w["why_over"])

    def test_5177_board_day_shares_the_helpers_of_board(self):
        import board_day as D, lane_count
        for name in ("_hhmm", "_names", "_blockers", "_deploys", "_raw"):
            self.assertIs(getattr(D, name), getattr(B, name), name)
        self.assertIs(D.EXPRESS, lane_count.EXPRESS_LABELS)
        gh = {"deploys": {"o/r": [{"oid": "a" * 40, "ctx": {"deploy": {"state": "SUCCESS", "at": "2027-01-10T10:00:00Z"}}},
                                  {"oid": "b" * 40, "ctx": {"deploy": {"state": "FAILURE", "at": "2027-01-10T11:00:00Z"}}}]}}
        self.assertEqual(list(D._deploy_times(gh)), [B._epoch("2027-01-10T10:00:00Z")])

    def test_4105_owner_row_title_falls_back_to_the_issue(self):
        d = mk({"owner_task.json": {"at": NOW, "panel_rows": [{"kind": "owner-worker", "name": "owner-task-9001", "issue": 9001, "where": "local", "pr": None, "state": "running"}]},
                "gh_cache.json": {"ts": NOW, "open_complete": True, "open": [{"number": 9001, "title": "From the issue", "state": "OPEN", "labels": [], "body": ""}], "closed": [], "prs": []}})
        self.assertEqual(B.build(d, NOW)["owner_workers"]["rows"][0]["title"], "From the issue")

    def test_5260_today_is_the_israel_day_on_a_machine_in_another_zone(self):
        """#5260: a server's clock may be UTC: the day still starts at the Israel midnight, as in the rest of the board."""
        import board_day as D
        was = os.environ.get("TZ"); os.environ["TZ"] = "UTC"; time.tzset()
        try: hours = D.day([], {}, {}, [], NOW)["hours"]
        finally: os.environ.pop("TZ") if was is None else os.environ.update(TZ=was); time.tzset()
        first = min(h["ts"] for h in hours if not h["yday"])
        self.assertEqual(time.strftime("%H:%M", time.gmtime(first)), "22:00")      # NOW is in January: Israel = UTC+2

    def test_4104_day_has_24_hours_and_totals_match_the_boxes(self):
        import board_day as D
        first = D._floor_hour(NOW) - 23 * 3600
        mid = D._midnight(NOW)
        smp = lambda t, w, a, r, why="": {"ts": t, "event": "sample", "detail": {"workers": w, "allowed": a, "can_start": r, "why": why}}
        ev = []
        for i in range(24):
            h0 = first + i * 3600
            if i == 5: continue                                   # an hour with no readings at all
            for k in range(12):
                t = h0 + k * 300
                if t >= NOW: break
                if i == 7 and k >= 4: continue                    # half measured
                ev.append(smp(t, 0, 0, 0) if i != 9 else smp(t, 0, 1, 4, "day limit") if k < 3 else smp(t, 1, 1, 4))
        day = D.day(ev, {}, {}, [], NOW)
        hrs = day["hours"][::-1]
        self.assertEqual(len(hrs), 24)
        self.assertEqual([hrs[1]["short_min"], hrs[1]["run_min"], hrs[1]["gap_min"]], [0, 0, 0], "a measured hour with nothing is a box, not missing")
        self.assertEqual(hrs[5]["gap_min"], 60); self.assertEqual(hrs[7]["gap_min"], 40)
        self.assertEqual((hrs[9]["short_min"], hrs[9]["run_min"]), (15, 45))
        today = [h for h in hrs if h["ts"] >= mid]
        self.assertEqual(day["below"], {"minutes": sum(h["short_min"] for h in today), "hours": sum(1 for h in today if h["short_min"])})

class Provider5061(unittest.TestCase):
    """#5061 (provider rows, who runs a task) and #3954 / #5060 (the Needs you number is the rows; Later is kept apart)."""
    CFG = {"providers": {"claude": {"enabled": True, "online": True, "local": False, "roles": ["worker"], "models": {"opus": ["high"]}, "permissions": {"online": "bypassPermissions"}},
                         "codex": {"enabled": True, "online": False, "local": True, "stop_pct": 50, "limit_pct": 60, "roles": ["worker"], "models": {"astra": ["high"]}, "permissions": {"local": "never/workspace-write"}},
                         "agy": {"enabled": False, "models": {}}}, "grades": {"start": {}}}
    def build(self, files, **k):
        import providers as PR
        d = mk(files)
        with mock.patch.object(PR, "cfg", return_value=self.CFG): return d, B.build(d, NOW, **k)
    def test_provider_rows_one_per_enabled_provider_unknown_is_not_zero(self):
        d, b = self.build({"governor.json": {"at": NOW, "week_pct": 34, "lanes": 2}})
        rows = {r["name"]: r for r in b["providers"]["rows"]}
        self.assertEqual(sorted(rows), ["claude", "codex"], "a disabled provider has no row")
        self.assertEqual((rows["claude"]["mode"], rows["claude"]["week"], rows["claude"]["state"]), ("online", 34, "working"))
        self.assertEqual((rows["codex"]["mode"], rows["codex"]["week"]), ("local", None), "no reading = unknown, never 0")
        self.assertEqual((b["providers"]["move"], b["providers"]["stuck"]), (None, None))
    def test_every_step_shows_which_tool_runs_it(self):
        """#6177: the owner's switch: one row per step, with why Claude stands in."""
        import role_switch as RS
        with mock.patch.dict(self.CFG, {"role_routing": {"worker": "codex:astra:high", "tester": "router", "inbox": "codex"}}), mock.patch.object(RS, "_standing_in", return_value="no login"):
            d, b = self.build({"governor.json": {"at": NOW, "week_pct": 34, "lanes": 2}})
        rows = {r["role"]: r for r in b["providers"]["roles"]}
        self.assertEqual(sorted(rows), sorted(["inspector", "orchestrator", "inbox", "executor", "worker", "reviewer", "tester", "approver", "groomer", "checkers"]))
        self.assertEqual((rows["worker"]["tool"], rows["worker"]["model"], rows["tester"]["tool"], rows["inspector"]["tool"]), ("codex", "astra", "router", "claude"))
        self.assertEqual((rows["inbox"]["why"], rows["inspector"]["why"]), ("no login", ""))
    def test_an_old_week_reading_is_unknown(self):
        d, b = self.build({"governor.json": {"at": NOW - 7200, "week_pct": 34, "lanes": 2}})
        self.assertIsNone({r["name"]: r for r in b["providers"]["rows"]}["claude"]["week"])
    def test_move_and_stuck_show_only_while_they_last(self):
        import providers as PR
        d = mk({"governor.json": {"at": NOW, "week_pct": 10, "lanes": 2}})
        PR.save_state({"move": {"at": NOW, "issue": 7, "from": "codex", "to": "claude", "text": "Codex astra high -> Claude opus high"}, "blocks": {"codex/local": {"kind": "limit", "until": NOW + 600, "at": NOW}}, "stuck": {"at": NOW, "issue": 9, "role": "worker"}}, d)
        with mock.patch.object(PR, "cfg", return_value=self.CFG): b = B.build(d, NOW)["providers"]
        self.assertEqual(b["move"]["issue"], 7); self.assertEqual(b["stuck"]["issue"], 9)
        self.assertEqual({r["name"]: r["state"] for r in b["rows"]}["codex"], "blocked")
        PR.save_state({"move": {"at": NOW, "issue": 7, "from": "codex", "to": "claude", "text": "x"}, "blocks": {}}, d)
        with mock.patch.object(PR, "cfg", return_value=self.CFG): b = B.build(d, NOW)["providers"]
        self.assertEqual((b["move"], b["stuck"]), (None, None), "the block ended: the line is gone")
    def test_running_rows_carry_who_runs_them_and_invent_nothing(self):
        import providers as PR
        gh = {"ts": NOW, "open": [{"number": 5, "title": "a", "labels": [{"name": "in-progress"}]}, {"number": 6, "title": "b", "labels": [{"name": "in-progress"}]}], "prs": []}
        d = mk({"gh_cache.json": gh, "lanes.json": {"at": NOW, "issues": [5, 6]}, "owner_task.json": {"at": NOW, "panel_rows": [{"kind": "owner-worker", "name": "owner-task-9", "issue": 9, "where": "local", "pr": None, "state": "running", "title": "own"}]}})
        PR.note_record(5, "worker", {"provider": "codex", "mode": "local", "model": "astra", "effort": "high"}, d, NOW)
        PR.note_record(9, "worker", {"provider": "claude", "mode": "online", "model": "opus", "effort": "medium"}, d, NOW)
        with mock.patch.object(PR, "cfg", return_value=self.CFG): rows = {r["n"]: r for r in B.build(d, NOW)["running"]}
        self.assertEqual(rows[5]["by"], {"provider": "codex", "mode": "local", "model": "astra", "effort": "high"})
        self.assertNotIn("by", rows[6], "no record, nothing invented")
        self.assertEqual(rows[9]["by"]["model"], "opus", "an owner task is a row too, with its record")
    def test_needs_you_number_is_the_rows_and_a_waiting_or_closed_item_never_counts(self):
        """#5060 / #3954: the board number equals owner_todo's open list (+ the console cards); an item that waits is not in it, it is in `owner_later`; a closed one leaves at once."""
        import owner_todo as OT, modcache as MC
        d = Path(tempfile.mkdtemp()); self.addCleanup(setattr, OT, "STATE", OT.STATE); OT.STATE = d / "owner_todo.json"
        card = {"key": "c1", "text": "שאלה", "en": "", "window": "#1", "url": "u", "at": iso(60), "gates": []}
        st = {"open": [{"key": "s1", "kind": "step", "title": "צעד אחד", "issue": None, "at": NOW - 100}, {"key": "s2", "kind": "step", "title": "צעד שתיים", "issue": None, "at": NOW - 50}], "open_at": NOW,
              "later": [{"key": "s3", "title": "צעד שלוש", "on": "PR 5059 (הבדיקות נכשלו)", "when": "כשה-PR ימוזג"}], "later_at": NOW}
        OT._save(st)
        def board():
            (d / "inspector_mod.json").write_text(json.dumps({"at": NOW, "owner_q": 1, "prs_waiting": 0, "qs": [], "todos": MC.todos_of(OT.open_snapshot(NOW)), "console_qs": MC.qs_of([card])}), encoding="utf-8")
            (d / "owner_todo.json").write_text(OT.STATE.read_text(encoding="utf-8"), encoding="utf-8")
            return B.build(d, NOW)
        b = board(); tile = {x["key"]: x for x in b["tiles"]}["needs_you"]
        self.assertEqual((tile["value"], b["owner_q"], len(b["owner_qs"])), (3, 3, 3), "tile == number == rows")
        self.assertEqual(tile["value"], len(OT.open_snapshot(NOW)) + 1, "compared with owner_todo's list (+ the one console card)")
        self.assertEqual([x["on"] for x in b["owner_later"]], ["PR 5059 (הבדיקות נכשלו)"]); self.assertFalse(any(r.get("text") == "צעד שלוש" for r in b["owner_qs"]), "waiting is not in the rows")
        OT.drop_open("s1")      # the owner script closed it
        b = board(); self.assertEqual(({x["key"]: x for x in b["tiles"]}["needs_you"]["value"], len(b["owner_qs"])), (2, 2), "a closed item leaves at once")
    def test_later_is_unknown_when_the_tick_list_is_old(self):
        d = mk({"owner_todo.json": {"later": [{"title": "x", "on": "y", "when": "z"}], "later_at": NOW - 5000}})
        self.assertIsNone(B.build(d, NOW)["owner_later"])

import server_status as SS

class FakeProbe(SS.Probe):
    def __init__(self, down=(), mem=(4 * SS.GB, 8 * SS.GB)): self.down, self._mem = set(down), mem
    def uptime(self): return 3 * 86400 + 4 * 3600
    def load(self): return (0.5, 0.4, 0.3)
    def cores(self): return 4
    def mem(self): return self._mem
    def disk(self): return (100 * SS.GB, 200 * SS.GB)
    def rss(self, pid):
        if pid != 4242: raise OSError("no such process")
        return 300 * 1024 ** 2
    def run(self, argv):
        if "list-timers" in argv: return 0, json.dumps([{"unit": "factory-beatcheck.timer", "last": (NOW - 60) * 1000000}])
        if "is-enabled" in argv: return 0, "enabled\n"
        if "is-active" in argv: return 0, "inactive\n" if argv[-1] in self.down else "active\n"
        return 0, "[]"

class ServerSection(unittest.TestCase):
    """#5665: the SERVER section: every entry has a heartbeat; what is down keeps the last time it was seen."""
    def runs(self):
        d = mk({"backup_drive.json": {"checked_at": NOW - 100, "connected_at": NOW - 100, "error": ""}, "harden_watch.json": {"fails": 0}, "pass.json": {}})
        for n in ("watchdog.beat", "jobq.beat"): (d / n).write_text(str(NOW - 5), encoding="utf-8")
        for n in ("harden_watch.json", "pass.json"): os.utime(d / n, (NOW - 5, NOW - 5))
        (d / "watchdog.lock").write_text(f"4242\nwatchdog loop\n{NOW - 100}", encoding="utf-8")
        (d / "watchdog.log").write_text("", encoding="utf-8")
        return d
    WINDOWS = [{"name": n, "state": "live", "status": "working"} for n in ("orchestrator", "inbox", "inspector", "executor", "owner-task-7")]
    WORKERS = [{"issue": 7, "title": "Owner task: the thing", "where": "local", "state": "running"}, {"issue": 8, "title": "old", "state": "closed"}]
    def rows(self, snap): return {r["key"]: r for r in snap["rows"]}
    def test_all_well_every_entry_has_a_fresh_heartbeat(self):
        snap = SS.snapshot(self.runs(), NOW, self.WINDOWS, None, self.WORKERS, FakeProbe())
        for r in snap["rows"] + snap["tasks"]:
            self.assertFalse(r["bad"], r); self.assertLessEqual(NOW - r["at"], r["max_s"], r)
        self.assertEqual([(t["n"], t["title"], t["where"]) for t in snap["tasks"]], [(7, "the thing", "local")], "only the running ones")
    def test_what_is_down_is_bad_and_keeps_when_it_was_last_seen(self):
        d = self.runs(); first = SS.snapshot(d, NOW, self.WINDOWS, None, self.WORKERS, FakeProbe())
        later = SS.snapshot(d, NOW + 600, [], first, self.WORKERS, FakeProbe(down=["cron"], mem=(0, 8 * SS.GB)))
        r = self.rows(later)
        for key in ("svc-cron", "role-orchestrator"): self.assertEqual((r[key]["bad"], r[key]["at"]), (True, NOW), key)
        self.assertTrue(r["mem"]["bad"]); self.assertFalse(r["svc-ssh"]["bad"])
        self.assertEqual((later["tasks"][0]["bad"], later["tasks"][0]["at"]), (True, NOW))
        self.assertGreater(NOW + 600 - r["watchdog"]["at"], r["watchdog"]["max_s"], "an old beat turns red by its age")
    def test_login_watch_fails_means_the_log_was_not_read(self):
        d = self.runs(); (d / "harden_watch.json").write_text(json.dumps({"fails": 3}), encoding="utf-8")
        r = self.rows(SS.snapshot(d, NOW, self.WINDOWS, None, None, FakeProbe()))["logins"]
        self.assertEqual((r["value"], r["bad"]), ("יומן הכניסות לא נקרא", True))
        r = self.rows(SS.snapshot(self.runs(), NOW, self.WINDOWS, None, None, FakeProbe()))["logins"]
        self.assertEqual((r["value"], r["bad"]), ("פועלת", False))
    def test_play_data_timers_are_system_units_and_the_weekly_one_may_be_a_week_old(self):
        class Split(FakeProbe):
            def run(self, argv):
                if "list-timers" not in argv or "--user" in argv: return super().run(argv)
                return 0, json.dumps([{"unit": f"play-data-{j}.timer", "last": (NOW - 6 * 86400) * 1000000} for j in ("health", "weekly")])
        r = self.rows(SS.snapshot(self.runs(), NOW, self.WINDOWS, None, None, Split()))
        self.assertIn("beatcheck", r); self.assertFalse(r["beatcheck"]["bad"])
        age = lambda k: NOW - r[f"play-data-{k}.timer"]["at"]
        self.assertGreater(age("health"), r["play-data-health.timer"]["max_s"])
        self.assertLessEqual(age("weekly"), r["play-data-weekly.timer"]["max_s"])
        self.assertGreater(r["play-data-weekly.timer"]["max_s"], 7 * 86400)
    def test_a_window_list_that_is_empty_is_never_green(self):
        r = self.rows(SS.snapshot(self.runs(), NOW, [], None, None, FakeProbe()))["hc"]
        self.assertTrue(r["bad"]); self.assertNotIn("0", r["value"])
    def test_owner_tasks_are_the_ones_working_now_lists(self):
        workers = [{"issue": 7, "state": "finished", "still_on": True}, {"issue": 8, "state": "finished"}, {"issue": 9, "state": "parked"},
                   {"issue": 10, "state": "waiting"}]
        snap = SS.snapshot(self.runs(), NOW, self.WINDOWS, None, workers, FakeProbe())
        self.assertEqual([(t["n"], t["value"]) for t in snap["tasks"]], [(7, "רץ"), (10, "מחכה לתשובה שלך")])
        d = mk({"owner_task.json": {"at": NOW, "panel_rows": [{"issue": 7, "state": "finished"}]}})
        rows = B.build(d, NOW, windows=self.WINDOWS)["owner_workers"]["rows"]
        self.assertTrue(rows[0].get("still_on"), "board.py marks the worker with a live tab")
    def test_nothing_readable_never_crashes(self):
        class Dead(FakeProbe):
            def run(self, argv): return 1, ""
            def uptime(self): raise OSError("x")
        snap = SS.snapshot(mk({}), NOW, None, None, None, Dead())
        r = self.rows(snap)
        for key in ("up", "wd-mem", "wd-gaveup", "watchdog", "lanes", "hc", "beatcheck", "backup", "logins", "failed"): self.assertTrue(r[key]["bad"], key)
    def test_watchdog_memory_row_turns_red_over_its_limit(self):
        r = self.rows(SS.snapshot(self.runs(), NOW, self.WINDOWS, None, None, FakeProbe()))["wd-mem"]
        self.assertEqual((r["value"], r["bad"]), ("300 MB", False))
        class Fat(FakeProbe):
            def rss(self, pid): return 900 * 1024 ** 2
        r = self.rows(SS.snapshot(self.runs(), NOW, self.WINDOWS, None, None, Fat()))["wd-mem"]
        self.assertEqual((r["value"], r["bad"]), ("900 MB", True))
        d = self.runs(); (d / "watchdog.lock").unlink()
        self.assertTrue(self.rows(SS.snapshot(d, NOW, self.WINDOWS, None, None, FakeProbe()))["wd-mem"]["bad"])
    def test_steps_given_up_in_the_last_hour_are_counted_from_the_watchdog_log(self):
        def line(ago, text): return time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime(NOW - ago)) + text + "\n"
        gave = "step sos_tick abandoned after 240 s (gh calls 3, memo hits 0; still running; the loop goes on)"
        other = line(10, "WATCHDOG (#3855): step sos_tick was abandoned at its 240 s limit 3 runs in a row") + line(10, "step sos_tick took 90 s")
        def row(n):
            d = self.runs()
            (d / "watchdog.log").write_text(line(4000, gave) * 9 + "".join(line(60 + i, gave) for i in range(n)) + other, encoding="utf-8")
            return self.rows(SS.snapshot(d, NOW, self.WINDOWS, None, None, FakeProbe()))["wd-gaveup"]
        self.assertEqual((row(0)["value"], row(0)["bad"]), ("0", False))
        self.assertEqual((row(5)["value"], row(5)["bad"]), ("5", False))
        self.assertEqual((row(6)["value"], row(6)["bad"]), ("6", True))
        d = self.runs(); (d / "watchdog.log").unlink()
        self.assertTrue(self.rows(SS.snapshot(d, NOW, self.WINDOWS, None, None, FakeProbe()))["wd-gaveup"]["bad"])
    def test_only_a_server_writes_the_section(self):
        d = mk({}); B.write(d, d / "board.json", NOW)
        self.assertNotIn("server", json.loads((d / "board.json").read_text(encoding="utf-8")), "a runs folder with no settings next to it")
        root = Path(tempfile.mkdtemp()); (root / ".runs").mkdir(); (root / "config.toml").write_text('this_machine = "pc"\n', encoding="utf-8")
        self.assertFalse(SS.enabled(root / ".runs"))
        (root / "config.local.toml").write_text('this_machine = "server"\n', encoding="utf-8")
        self.assertEqual(SS.enabled(root / ".runs"), sys.platform.startswith("linux"))
        with mock.patch.object(SS, "enabled", return_value=True), mock.patch.object(SS, "Probe", FakeProbe):
            B.write(d, d / "board.json", NOW)
        self.assertIn("up", [r["key"] for r in json.loads((d / "board.json").read_text(encoding="utf-8"))["server"]["rows"]])

if __name__ == "__main__": unittest.main()
