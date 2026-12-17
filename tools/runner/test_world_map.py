#!/usr/bin/env python3
"""#4343 part 1C: the world map, the issue fingerprint, the HYGIENE line with W1..W9, the stale alarm. Run: python3 tools/runner/test_world_map.py"""
import json, os, sys, tempfile, time, types
RUNS_DIR = tempfile.mkdtemp(prefix="runs-test-")
os.environ["RUNNER_RUNS"] = RUNS_DIR; os.environ["OREN_TEST"] = "1"
os.environ["PRIVATE_NAMES"] = "Zorgon"                  # a dummy kid's name for the privacy case
os.environ.pop("HYGIENE_INTAKE_CAP", None)
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import world_map as W

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

NOW = 1_800_000_000
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def day(n): return NOW - n * 86400
def iss(n, title="t", body="", labels=(), age_d=3, closed_ago_d=None):
    d = {"number": n, "title": title, "body": body, "labels": [{"name": l} for l in labels], "createdAt": iso(day(age_d)), "updatedAt": iso(NOW), "state": "OPEN" if closed_ago_d is None else "CLOSED"}
    if closed_ago_d is not None: d["closedAt"] = iso(day(closed_ago_d)); d.pop("body")
    return d
def pr(n, body="", state="OPEN", files=(), merged_ago_h=None, ci="SUCCESS", head="h1", refs=()):
    return {"number": n, "title": f"pr {n}", "body": body, "state": state, "isDraft": False, "headRefName": f"lane/{n}", "headRefOid": head, "files": [{"path": f} for f in files],
            "mergedAt": iso(NOW - merged_ago_h * 3600) if merged_ago_h is not None else None, "statusCheckRollup": [{"state": ci}] if ci else [], "closingIssuesReferences": [{"number": r} for r in refs]}

# ---------- 1. the fingerprint changes with its five inputs and only with them ----------
base_issue = iss(10, body="## Acceptance\nedit tools/runner/foo.py\nBlocked by: #11\nsee #12", labels=("ready-for-agent", "core"))
states = {11: "open", 12: "open"}
def fp(issue=base_issue, st=None, prs=None, merged=None): return W.fingerprint(issue, lambda n: (st or states).get(n, "?"), prs or [], merged or [])
f0 = fp()
check("fingerprint stable", f0 == fp() and len(f0) == 16)
check("fp: body changes it", fp({**base_issue, "body": base_issue["body"] + " more"}) != f0)
check("fp: a label changes it", fp({**base_issue, "labels": base_issue["labels"] + [{"name": "blocked"}]}) != f0)
check("fp: label order does not", fp({**base_issue, "labels": list(reversed(base_issue["labels"]))}) == f0)
check("fp: PR state changes it", fp(prs=[("infra", pr(100))]) != fp(prs=[("infra", pr(100, ci="FAILURE"))]) and fp(prs=[("infra", pr(100))]) != f0)
check("fp: named issue state changes it", fp(st={11: "closed", 12: "open"}) != f0 and fp(st={11: "open", 12: "closed"}) != f0)
touch = pr(101, state="MERGED", files=("tools/runner/foo.py",), merged_ago_h=1)
check("fp: merged PR on its files changes it", fp(merged=[("infra", touch)]) != f0)
check("fp: merged PR on other files does not", fp(merged=[("infra", pr(102, state="MERGED", files=("tools/runner/zzz.py",), merged_ago_h=1))]) == f0)
check("fp: merged PR from before the issue does not", fp(merged=[("infra", {**touch, "mergedAt": iso(day(30))})]) == f0)
check("fp: comments, updatedAt, an unrelated issue do not", fp({**base_issue, "updatedAt": iso(NOW + 999), "comments": [{"body": "hi"}]}, st={11: "open", 12: "open", 99: "closed"}) == f0)

# ---------- 2. the fixture: every part of section 4.2 ----------
cache = {"ts": NOW, "closed_total": 0, "open": [
    iss(10, "Add the thing", base_issue["body"], ("ready-for-agent", "core", "creator:agent")),
    iss(11, "Blocker", "## Acceptance\nx", ("creator:owner",)),
    iss(14, "Diagnose #12", "", ("creator:diagnosis",), age_d=1),
    iss(15, "Epic child", "Part of #11\nBlocked by: #11", ("creator:agent", "blocked"), age_d=3)],
    "closed": [iss(12, "Done thing", age_d=5, closed_ago_d=1), iss(13, "Health alarm", age_d=4, closed_ago_d=1)],
    "prs": [pr(100, "Fixes #10", files=("tools/runner/foo.py",), head="abc"), pr(101, "Fixes #12", state="MERGED", files=("tools/runner/bar.py",), merged_ago_h=2, refs=(12,))]}
for k in range(20, 27): cache["closed"].append(iss(k, "machine", labels=("creator:health",), age_d=3, closed_ago_d=2))          # 7 machine issues: started, closed, no merge
cache["closed"][2:] = [{**c, "labels": [{"name": "creator:health"}]} for c in cache["closed"][2:]]
ev = [{"ts": day(2) + k, "issue": 20 + k, "event": "start", "lane": "1"} for k in range(7)]
ev += [{"ts": day(2), "issue": 12, "event": "start"}, {"ts": day(1), "issue": 12, "event": "merged"}]
ev += [{"ts": day(3) + k * 10, "issue": 30, "event": "review_fix", "tags": ["style_rule"]} for k in range(4)]
ev += [{"ts": day(3) + 100, "issue": 30, "event": "fix_done", "input": 1000, "output": 2000, "cache_read": 5}]
ev += [{"ts": day(2) + k, "issue": 40 + k, "event": "review_fix", "tags": ["spec_miss"]} for k in range(7)]
ev += [{"ts": NOW - 100, "issue": 15, "event": "blocked"}, {"ts": NOW - 4 * 3600, "issue": 11, "event": "blocked"}]
rv = [{"ts": day(1), "pr": 100, "head": "abc", "kind": "review", "verdict": "fix"}, {"ts": day(1) + 50, "pr": 100, "head": "abc", "kind": "rereview", "verdict": "pass"},
      {"ts": day(1), "pr": 101, "head": "zz", "kind": "review", "verdict": "pass"}]
rv.append({"ts": day(1) + 90, "pr": 100, "head": "zzz", "kind": "gate", "verdict": "pass"})      # #4324: a loop-gate row is no review verdict: the PR still shows its reviewed head abc
data = {"cache": cache, "events": ev, "reviews": rv, "alerts": {"items": {"STUCK|#77": {"last": NOW - 60, "n": 2, "text": "OWNERCHAT-ALERT"}, "OLD|x": {"last": day(5), "n": 1}}, "counts": {"STUCK": 3}},
        "main_ci": {"state": "FAILURE"}, "observer": {"observer.last": "all fine\nsecond line"}, "logs": {"runner.log": ["2026-12-16 10:00:01 ERROR push failed for 'x1' rc 128", "2026-12-16 10:05:09 ERROR push failed for 'x2' rc 129", "info ok"]},
        "actions": [{"id": "1-10-close", "ts": NOW - 3600, "kind": "close", "issue": 10, "source": "groomer", "why": "done", "fp": f0}], "state_ages": {"observer.last": 5}, "queue": [10, 11], "lanes": 3}
m = W.build(data, NOW)
for part in ("issues", "runs", "prs", "merged_24h", "problems", "logs", "scripts", "creators", "projects", "flow", "memory", "numbers"):
    check(f"part {part} present", part in m, list(m))
by = {i["number"]: i for i in m["issues"]}
check("open and recent closed issues", set(by) >= {10, 11, 12, 13, 14, 15} and by[12]["state"] == "closed", sorted(by))
check("issue facts", by[10]["has_acceptance"] and by[10]["files"] == ["tools/runner/foo.py"] and by[10]["blocked_by"] == [11] and by[10]["open_blockers"] == [11] and by[10]["creator"] == "agent", by[10])
check("open issue has fingerprint, closed does not", by[10].get("fingerprint") and "fingerprint" not in by[12], by[10].get("fingerprint"))
check("the map fingerprint equals the pure one", by[10]["fingerprint"] == fp(cache["open"][0], st={11: "open", 12: "closed"}, prs=[("infra", cache["prs"][0])], merged=[("infra", cache["prs"][1])]), by[10]["fingerprint"])
check("epic link", m["projects"]["epics"].get("11") == {"open": 1, "closed": 0}, m["projects"]["epics"])
check("runs: fix verdicts and tokens", m["runs"]["11"]["state"] == "blocked" and m["runs"]["10"]["state"] == "blocked" and m["runs"]["15"]["state"] == "blocked" and "30" not in m["runs"], m["runs"].get("10"))
check("prs: ci colour and reviewed head", m["prs"]["10"][0]["ci"] == "green" and m["prs"]["10"][0]["head_reviewed"] and m["prs"]["10"][0]["last_verdict"] == "pass", m["prs"].get("10"))
check("merged 24 h", [p["number"] for p in m["merged_24h"]] == [101] and m["merged_24h"][0]["fixes"] == [12], m["merged_24h"])
check("problems", m["problems"]["main_red"] and [a["rule"] for a in m["problems"]["alarms_24h"]] == ["STUCK"] and m["problems"]["observer"]["observer.last"][0] == "all fine", m["problems"])
check("logs counted and masked", m["logs"]["runner.log"] == [{"line": "ERROR push failed for '…' rc N", "n": 2}], m["logs"])
check("scripts: what scripts did", m["scripts"]["actions_24h"] == 1 and m["scripts"]["by_source"] == {"groomer": {"close": 1}}, m["scripts"])
check("creators score", "agent" in m["creators"]["score_7d"] and m["creators"]["last_24h"].get("diagnosis") == 1, m["creators"])
check("flow", m["flow"]["next_up"] == [10, 11] and 11 in m["flow"]["blocked_over_2h"] and 30 not in m["flow"]["two_fix_verdicts"], m["flow"])
check("memory per issue", m["memory"]["per_issue"]["10"][0]["kind"] == "close", m["memory"])
check("projects", m["projects"]["by_project"], m["projects"])
check("map is JSON", json.loads(json.dumps(m)) == m)
bad = W.build({}, NOW)
check("empty data: builds, numbers all no data", bad["issues"] == [] and all(v["value"] is None for v in bad["numbers"]["waste"].values()) and all(v is None for v in bad["numbers"]["headline"].values()), bad["numbers"])

# ---------- 3. the numbers and the HYGIENE line ----------
cache2 = {**cache, "open": cache["open"] + [iss(50, "Diagnose #12 again", "", ("creator:diagnosis",), age_d=1)]}
nums = W.numbers({**data, "cache": cache2}, NOW); wv = {k: v["value"] for k, v in nums["waste"].items()}; h = nums["headline"]
check("W1 started then closed no merge", wv["W1"] == 1.0, wv)         # 7 of them in 7 days (12 merged: not counted)
check("W2 machine issues closed with no change", wv["W2"] == 1.0, wv)
check("W3 and W7 unreadable: None, not 0", wv["W3"] is None and wv["W7"] is None, wv)
# fix round: a merged PR with no linked issue is not issue 0, so a diagnosis issue naming no task does not count as finished work (W8)
cache3 = {**cache2, "open": cache2["open"] + [iss(51, "Diagnosis with no task named", "", ("creator:diagnosis",), age_d=1)], "prs": cache2["prs"] + [pr(300, "no link here", state="MERGED", files=("tools/runner/zz.py",), merged_ago_h=1)]}
w3_ = W.numbers({**data, "cache": cache3}, NOW)["waste"]["W8"]["value"]
check("W8: an unlinked merged PR is not issue 0", w3_ == wv["W8"], (w3_, wv["W8"]))
n0 = len(sys.path); W.project_of(["tools/runner/x.py"], []); W.project_of(["tools/runner/x.py"], [])
check("project_of does not grow sys.path", len(sys.path) == n0, (n0, len(sys.path)))
sw = W.summary_waste(NOW, data={**data, "cache": cache2})
check("summary_waste: the numbers of the daily summary, unreadable ones left out", sw.get("started") == 1.0 and sw.get("closed_no_change") == 1.0 and "third_round" in sw and W.summary_waste(NOW, data={}) == {}, sw)
check("W4 third round or later", wv["W4"] == round(2 / 7, 1), wv)
check("W5 first review failed on spec", wv["W5"] == 1.0, wv)
check("W6 same head reviewed twice", wv["W6"] == round(1 / 7, 1), wv)
check("W8 diagnosis of finished work", wv["W8"] == round(2 / 7, 1), wv)       # #14 and #50 both name #12, which merged
check("W9 new minus closed", isinstance(wv["W9"], float), wv)
check("headline", h["open"] == 5 and h["first_review_pass"] == 50 and h["tokens_after_first_fix"] == int(3000 / 7) and h["waiting_on_blocker"] == 2 and h["fix2"] == 1 and h["blocked_over_2h"] == 1, h)
check("headline machine per day", h["machine_per_day"] == round(9 / 7, 1), h["machine_per_day"])
text = W.line(nums, {"W1": 2.0, "W5": 1.0, "W4": None})
check("line starts HYGIENE:", text.startswith("HYGIENE: ") and "\n" not in text, text)
check("line has all nine W numbers with target", all(f"W{k} " in text for k in range(1, 10)) and text.count("target") == 9 and "target <=0" in text, text)
check("unreadable prints no data, never 0", "W3 no data" in text and "W7 no data" in text and "W3 0" not in text, text)
check("W1 fell: not marked", "W1 1 (7d ago 2, target 0)" in text and "W1 1 (7d ago 2, target 0) NOT" not in text, text)
check("W5 not lower: marked", "W5 1 (7d ago 1, target 0) NOT FALLING" in text, text)
check("no before value: not marked", "W4 0.3 (7d ago no data, target 0);" in text, text)
check("not_falling rule", not W.not_falling(0, 0) and not W.not_falling(0, 3) and W.not_falling(2, 2) and W.not_falling(3, 2) and not W.not_falling(1, 2) and not W.not_falling(None, 1) and not W.not_falling(1, None)
      and not W.not_falling(-1.0, -1.0) and W.not_falling(1.0, 0.5))
check("headline in the line", "open 5" in text and "first-review pass 50%" in text and "tokens after first fix 428/day" in text and "2+ fix verdicts 1" in text, text)
# a cache that holds under one day of closed issues: the closed-based numbers are no data
short = {**cache2, "closed_total": 500, "closed": [iss(12, "x", age_d=5, closed_ago_d=0.1)]}
ns = W.numbers({**data, "cache": short}, NOW)
check("closed list under one day: W1/W2/W9 no data", all(ns["waste"][k]["value"] is None for k in ("W1", "W2", "W9")) and ns["waste"]["W4"]["value"] is not None, ns["waste"])
check("no stats file: event numbers no data", W.numbers({**data, "events": None}, NOW)["waste"]["W4"]["value"] is None)

# ---------- 4. history: the value 7 days before, written at most once a day ----------
hd = tempfile.mkdtemp()
check("history written once a day", W.record_history(nums, NOW, hd) is True and W.record_history(nums, NOW + 600, hd) is False)
check("history next day written", W.record_history(nums, NOW + 86400, hd) is True)
hist = W.load_history(hd)
check("before_values: none 3 days later", W.before_values(hist, NOW + 3 * 86400) is None)
check("before_values: 7 days later", (W.before_values(hist, NOW + 7 * 86400) or {}).get("W1") == 1.0, W.before_values(hist, NOW + 7 * 86400))
check("history keeps 20 days", len(W.load_history(hd)["days"]) == 2)
for k in range(2, 30): W.record_history(nums, NOW + k * 86400, hd)
check("history pruned", len(W.load_history(hd)["days"]) <= 20)

# ---------- 5. intake cap note in log mode (module built by another agent: optional) ----------
sys.modules["intake_cap"] = None          # import fails: the module is not there
check("no intake_cap module: no note", W.cap_note() == "")
fake = types.ModuleType("intake_cap"); fake.would_have = lambda: "would have held 3 of 41 issues"; sys.modules["intake_cap"] = fake
check("log mode: the note says what it would have done", "would have held 3 of 41" in W.cap_note() and "log mode" in W.cap_note(), W.cap_note())
check("note rides in the line", "log mode" in W.line(nums, None, W.cap_note()))
fake.would_have = lambda: {"mode": "log", "window_h": 24, "listed": 4, "later": 2, "by_creator": {}}
check("the real result shape (a dict) is put in words", "4 findings listed, 2 filed as later in 24 h" in W.cap_note(), W.cap_note())
os.environ["HYGIENE_INTAKE_CAP"] = "on"
check("on mode: no note", W.cap_note() == "")
os.environ["HYGIENE_INTAKE_CAP"] = "log"; fake.would_have = lambda: 1 / 0
check("a failing would_have never raises", W.cap_note() == "")
del fake.would_have
check("no would_have function: no note", W.cap_note() == "")
sys.modules.pop("intake_cap", None); os.environ.pop("HYGIENE_INTAKE_CAP", None)

# ---------- 6. the state-file fixture: the real files in RUNS -> the map file ----------
R = Path(RUNS_DIR)
(R / "gh_cache.json").write_text(json.dumps(cache), encoding="utf-8")
(R / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev) + "not json\n", encoding="utf-8")
(R / "review_log.jsonl").write_text("".join(json.dumps(e) + "\n" for e in rv), encoding="utf-8")
(R / "alerts.json").write_text(json.dumps(data["alerts"]), encoding="utf-8")
(R / "main_ci.json").write_text(json.dumps({"state": "SUCCESS"}), encoding="utf-8")
(R / "observer.last").write_text("no problems\n", encoding="utf-8")
(R / "runner.log").write_text("\n".join(data["logs"]["runner.log"]) + "\n", encoding="utf-8")
import hygiene_log
hygiene_log.log_action("close", 13, "groomer", "closed by script", {"labels": []}, now=NOW - 600)
mm = W.build_now(NOW)
disk = json.loads((R / "world_map.json").read_text(encoding="utf-8"))
check("state-file case: map written and equals the built one", disk["built"] == NOW and len(disk["issues"]) == len(mm["issues"]) and disk["scripts"]["actions_24h"] == 1, disk["scripts"])
check("state-file case: runs, prs, problems read from the files", disk["runs"]["15"]["state"] == "blocked" and disk["prs"]["10"][0]["ci"] == "green" and disk["problems"]["alarms_24h"] and disk["problems"]["observer"]["observer.last"] == ["no problems"] and not disk["problems"]["main_red"], disk["problems"])
check("state-file case: the log line counts", disk["logs"]["runner.log"][0]["n"] == 2, disk["logs"])
check("the line from the files", W.hygiene_line_now(NOW, data=None).startswith("HYGIENE: open 4;") or W.hygiene_line_now(NOW).startswith("HYGIENE: open "), W.hygiene_line_now(NOW))
check("history file written by the line", (R / "hygiene_history.json").exists())
for f in ("gh_cache.json", "stats.jsonl", "review_log.jsonl", "alerts.json", "world_map.json", "groom_log.jsonl"): (R / f).unlink(missing_ok=True)
none_map = W.build_now(NOW, write=False)
check("all files missing: builds, no data", none_map["issues"] == [] and none_map["numbers"]["headline"]["open"] is None)
(R / "gh_cache.json").unlink(missing_ok=True)

# ---------- 7. privacy: no play data, no kid's name, no owner chat text in the map ----------
secret = {**data, "cache": {**cache, "open": cache["open"] + [iss(60, "Zorgon game bug", "OWNERCHAT-SECRET the owner said Zorgon PLAYDATA-ANSWER", ("creator:agent",))]},
          "events": ev + [{"ts": NOW - 5, "issue": 60, "event": "start", "answer": "PLAYDATA-ANSWER", "words": "PLAYDATA-WORDS"}],
          "logs": {"runner.log": ["ERROR owner chat: OWNERCHAT-LOG-1 hello", "ERROR failed for Zorgon 'PLAYDATA-9 quoted'", "ERROR owner_q answer OWNERCHAT-LOG-2", "ERROR: Zorgon scored PLAYDATA-LOG"]},
          "observer": {"observer.last": "finding about Zorgon\nOWNERCHAT-OBS is not here"[:30]}}
js = json.dumps(W.build(secret, NOW), ensure_ascii=False)
for s in ("Zorgon", "OWNERCHAT-SECRET", "OWNERCHAT-LOG-1", "OWNERCHAT-LOG-2", "PLAYDATA-9", "OWNERCHAT-ALERT", "PLAYDATA-ANSWER", "PLAYDATA-WORDS"):
    check(f"privacy: {s} not in the map", s not in js)
check("privacy: the kid's name in a title is scrubbed, the title stays", "the kid game bug" in js, [i["title"] for i in W.build(secret, NOW)["issues"] if i["number"] == 60])
check("privacy: no issue body text in the map", "the owner said" not in js)
check("privacy: a chat line is dropped, an error line kept", "ERROR failed for the kid '…'" in js, W.build(secret, NOW)["logs"])

# ---------- 8. the stale alarm and the tick ----------
sd = tempfile.mkdtemp(); sent = []
check("no map, no failure: no alarm", W.stale_alarm(NOW, sent.append, sd) is None and not sent)
W.write_map({"built": NOW - 25 * 3600}, sd)
check("25 h old: no alarm", W.stale_alarm(NOW, sent.append, sd) is None and not sent)
W.write_map({"built": NOW - 27 * 3600}, sd)
t = W.stale_alarm(NOW, sent.append, sd)
check("27 h old: ONE alarm with owner and action", len(sent) == 1 and t == sent[0] and "Owner: inspector" in t and "Action:" in t and t.startswith("HYGIENE"), sent)
check("a failing sender never raises", W.stale_alarm(NOW, lambda t: 1 / 0, sd) is None)
check("a corrupt map file never raises", (Path(sd) / "world_map.json").write_text("{bad") is not None and W.stale_alarm(NOW, sent.append, sd) is None)
td = tempfile.mkdtemp(); sent2 = []; logs = []
m1 = W.tick(NOW, td, send=sent2.append, data=data, log=logs.append)
check("tick builds the map", m1 and (Path(td) / "world_map.json").exists() and not sent2, logs)
check("tick again within the hour: no rebuild", W.tick(NOW + 600, td, send=sent2.append, data=data, log=logs.append) is None)
check("tick after an hour: rebuild", W.tick(NOW + 3700, td, send=sent2.append, data=data, log=logs.append) is not None)
check("tick under test with no data: skipped", W.tick(NOW, td) is None)
fd = tempfile.mkdtemp(); sent3 = []; logs3 = []
r1 = W.tick(NOW, fd, send=sent3.append, data=5, log=logs3.append)       # a build that raises
check("failed build: never raises, logged, failure kept", r1 is None and logs3 and (Path(fd) / "world_map_fail.json").exists() and not sent3, logs3)
W.tick(NOW + 600, fd, send=sent3.append, data=5, log=logs3.append)
check("failed build is not retried inside the hour", len(logs3) == 1, logs3)
W.tick(NOW + 27 * 3600, fd, send=sent3.append, data=5, log=logs3.append)
check("builds failing for 26 h: the HYGIENE alarm", len(sent3) == 1 and "HYGIENE" in sent3[0], sent3)
W.tick(NOW + 28 * 3600, fd, send=sent3.append, data=data, log=logs3.append)
check("a good build clears the failure", not (Path(fd) / "world_map_fail.json").exists())

# ---------- 9. the alarm goes to the inspector only, has a Hebrew name; wired into nightly and watchdog ----------
import alerts, alarm_names
told, pushed, insp = [], [], []
out = alerts.raise_alarm("HYGIENE", "world-map", "x", path=Path(tempfile.mkdtemp()) / "a.json", journal_runs=Path(tempfile.mkdtemp()),
                         tell=lambda t: told.append(t) or 0, inspector=lambda t: insp.append(t) or 0, push=lambda *a, **k: pushed.append(a) or 0)
check("HYGIENE routes to the inspector only", out == "inspector" and insp and not told and not pushed, (out, told, pushed, insp))
check("HYGIENE has a Hebrew name", alarm_names.name_he("HYGIENE|world-map") != alarm_names.GENERIC)
nt = (HERE / "nightly.py").read_text(encoding="utf-8"); wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
check("nightly report carries the HYGIENE line", "world_map.hygiene_line_now(now)" in nt)
check("watchdog ticks the map", "world_map.tick(now, R.RUNS" in wd and 'alarm("HYGIENE"' in wd)

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
