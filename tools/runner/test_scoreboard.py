"""#3334 SCOREBOARD line with synthetic data. Run: python3 tools/runner/test_scoreboard.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, time
sys.argv.append("--dry-run")
import scoreboard as S
import lane_count as L

NOW = time.mktime(time.strptime("2026-12-10 23:00:00", "%Y-%m-%d %H:%M:%S"))
def ts(min_ago): return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - min_ago * 60))
def lane(m, working, allowed, why, ready): return f"{ts(m)} lanes: working {working}{' (#5)' if working not in ('0', '?') else ' (none)'}, allowed {allowed} [local 0, cloud 0], limiting factor {why}, ready {ready}"

# the factor names a cloud pause (kind E)
assert L.factor({"lanes": 2}, 3, True, "paused until 10:00") == "cloud starts paused" and L.factor({"lanes": 2}, 0, True, "x") == "no ready work"

# A..E: one lane line per minute; minutes 9..1 contiguous except a 6 min silence (D)
lines = [lane(20, "0", 2, "governor: r", "3 startable, 0 held"),       # A
         lane(19, "0", 2, "governor: r", "2 startable, 1 held (#9 core)"),   # A
         lane(18, "0", 0, "governor: stop", "4"),                       # B
         lane(17, "0", 2, "no ready work", "0"),                        # C
         lane(16, "0", 2, "no ready work", "0 startable, 2 held (#1 owner, #2 core)"),   # C (held work is no startable work)
         lane(15, "0", 2, "cloud starts paused", "2 startable, 0 held"),    # E
         lane(14, "1", 2, "governor: r", "5"),                          # a worker runs: no zero-worker minute
         lane(13, "?", 2, "poller down", "?"),                          # unknown: not counted
         lane(6, "0", 2, "governor: r", "1"),                           # gap 13 -> 6 = 6 silent minutes (D), then A
         ts(5) + " other log line"]
z = S.zero_worker(lines, NOW)
assert z == {"A": 3, "B": 1, "C": 2, "D": 6, "E": 1}, z
assert S.zero_worker([lane(30 * 60, "0", 2, "x", "1")], NOW) is None          # nothing in the 24 h window = unknown
assert S.zero_worker(None, NOW) is None
assert S.split_text(z) == "5 (A 3, B 1, E 1; no work C 2, PC silent D 6)" and S.split_text(None) == "unknown"

# game vs factory by label (core / game = game)
rows = [{"labels": [{"name": "core"}], "ts": NOW - 60}, {"labels": ["game"], "ts": NOW - 90}, {"labels": [{"name": "pack"}], "ts": NOW - 120},
        {"labels": [], "ts": NOW - 130}, {"labels": ["core"], "ts": NOW - 3 * 86400}]
assert S.count_game(rows, "ts", NOW) == (2, 2) and S.count_game(None, "ts", NOW) is None and S.pair(None) == "unknown"

# #3497: merged PRs are counted by FILES (nightly.is_game_pr), the same way as the GAME line: the two numbers of one report never differ
import nightly as N
merged = [{"ts": NOW - 60, "files": ["oren2/talents.js"]}, {"ts": NOW - 90, "files": ["oren2/docs/x.md", "README.md"]},   # game; docs only = factory
          {"ts": NOW - 120, "files": ["tools/runner/runner.py"]}, {"ts": NOW - 130, "files": [], "game_repo": True},   # factory; a PR in the game repo = game
          {"ts": NOW - 300, "files": ["oren2/arcade.js", "tools/x.py"], "game_repo": False}, {"ts": NOW - 3 * 86400, "files": ["oren2/core.html"]}]
assert S.count_merged(merged, NOW) == (3, 2) and S.count_merged(None, NOW) is None
g1, t1, _, _ = N.game_share(merged, NOW)
assert S.count_merged(merged, NOW) == (g1, t1 - g1), "SCOREBOARD and GAME count game PRs the same way"
assert N.game_line(merged, NOW).startswith(f"GAME: {g1} of {t1} merged PRs in 24 h")
assert S.count_merged([{"ts": NOW - 60, "files": ["tools/x.py"], "labels": ["core"]}], NOW) == (0, 1), "a label no longer makes a merged PR game"
assert "merged PRs game 3 / factory 2" in S.line_now(NOW, merged=lambda: merged, issues=lambda: None, prs=lambda: [], log=lambda: None, open_issues=lambda: [])

# alarms by cause, top 3, polish lists
al = [f"{ts(i)} alarm {r} subj: told: text" for i, r in enumerate(["CANARY"] * 4 + ["DEPLOY"] * 3 + ["LANES"] * 2 + ["MERGE-GAP"])]
assert S.alarm_top(al, NOW) == "CANARY 4, DEPLOY 3, LANES 2" and S.alarm_top([], NOW) == "none" and S.alarm_top(None, NOW) is None
assert S.polish_open([{"title": "Polish backlog (core)"}, {"title": "Polish backlog (pack)"}, {"title": "other"}]) == 2 and S.polish_open(None) is None
assert S.longest_wait(None, NOW) is None and S.longest_wait([], NOW) == 0

# the whole line: counts only; an unreadable source is `unknown`, never 0
full = S.line_now(NOW, merged=lambda: [{"ts": NOW - 60, "files": ["oren2/talents.js"]}, {"ts": NOW - 90, "game_repo": True, "files": []}, {"ts": NOW - 120, "files": ["tools/x.py"]}, {"ts": NOW - 130, "files": ["FLOW.md"]}], issues=lambda: rows, prs=lambda: [], log=lambda: lines + al, open_issues=lambda: [{"title": "Polish backlog (core)"}], reopened=lambda: 2)
assert full.startswith("SCOREBOARD: merged PRs game 2 / factory 2 · new issues game 2 / factory 2 · zero-worker min with ready work 5 (A 3,"), full
assert "longest green PR wait 0 min" in full and "alarms top 3 CANARY 4, DEPLOY 3, LANES 2" in full and full.endswith("open Polish lists 1 · fixes reopened by symptom 2") and "\n" not in full
def boom(): raise RuntimeError("down")
bad = S.line_now(NOW, merged=boom, issues=lambda: None, prs=lambda: None, log=lambda: None, open_issues=lambda: None, reopened=boom)
assert bad == ("SCOREBOARD: merged PRs unknown · new issues unknown · zero-worker min with ready work unknown · longest green PR wait unknown"
               " · alarms top 3 unknown · open Polish lists unknown · fixes reopened by symptom unknown"), bad
assert " 0 " not in bad.replace("top 3", "")
print("test_scoreboard: ok")
