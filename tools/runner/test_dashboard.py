"""#142 dashboard: pure model() and text(). Run: python3 tools/runner/test_dashboard.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import calendar, re, sys, time
sys.argv.append("--dry-run")
import dashboard as D
now = calendar.timegm((2026, 11, 26, 8, 0, 0, 0, 0, 0))
I = lambda n, st, labels, c="2026-11-25T08:00:00Z", cl=None, body="": {"number": n, "title": f"t{n}", "state": st, "labels": labels, "createdAt": c, "closedAt": cl, "body": body}
issues = [I(1, "OPEN", ["in-progress", "P1"]), I(2, "OPEN", ["ready-for-human", "P0"]), I(3, "OPEN", ["blocked", "P2"]),
          I(4, "OPEN", ["ready-for-agent", "P2"], body="Blocked by: #1"), I(5, "OPEN", ["ready-for-agent"]), I(6, "OPEN", []),
          I(7, "CLOSED", ["P1"], cl="2026-11-26T07:00:00Z"), I(8, "CLOSED", [], c="2026-11-10T08:00:00Z", cl="2026-11-20T07:00:00Z")]
prs = [{"number": 9, "state": "MERGED", "mergedAt": "2026-11-26T06:00:00Z"}, {"number": 10, "state": "OPEN", "mergedAt": None}]
ev = [{"ts": now - 3600, "issue": 1, "event": "start"}, {"ts": now - 1800, "issue": 1, "event": "worker_done"},
      {"ts": now - 600, "issue": 0, "event": "deploy", "ok": True}]
m = D.model(issues, prs, ev, now)
assert m["open"] == 6 and m["by_prio"] == {"P0": 1, "P1": 1, "P2": 2, "P3": 0, "-": 2}, m["by_prio"]
assert {k: [r["n"] for r in v] for k, v in m["by_state"].items() if v or k in ("running", "needs_you", "blocked", "waiting", "ready", "other")} == {"running": [1], "needs_you": [2], "blocked": [3], "waiting": [4], "ready": [5], "other": [6]}, m["by_state"]
assert (m["closed_24h"], m["closed_7d"], m["closed_total"], m["merged_24h"], m["open_prs"]) == (1, 2, 2, 1, 1), (m["closed_24h"], m["closed_7d"], m["closed_total"], m["merged_24h"], m["open_prs"])
assert len(m["days"]) == 14 and m["days"][0]["label"] == "13 Nov" and m["days"][-1]["closed"] == 1 and m["days"][-1]["open_end"] == 6, m["days"][-1]
t = D.text(m)
assert t.startswith("Open issues: 6  (P0 1, P1 1, P2 2, P3 0, no priority 2)") and "Needs you: #2 t2" in t and "Last deploy:" in t, t
assert "<svg" in D.page(m) and "#2</a>" in D.page(m)
# #293: the PC load line (pcload.py's .runs/pc.json), red on the page when alarmed
mp = {**m, "pc": "PC: CPU 91% · RAM 12% free · ALARM"}
assert "PC: CPU 91% · RAM 12% free · ALARM" in D.text(mp) and "PC: CPU" not in t
assert 'style="color:var(--bad)">PC: CPU 91%' in D.page(mp)
# the answer at the top (verdict): worst thing first, every sentence from the model's own numbers
v = D.verdict(m)
assert (v["level"], v["head"]) == ("you", "1 issue needs you") and "1 issue waits for your answer or decision." in v["why"], v
pg = D.page(m)
assert "NEEDS YOU" in pg and "<h2>Needs you" in pg and "Is the system healthy?" in pg and "Watcher status is not available" in pg
calm = [i for i in issues if i["number"] != 2]
v = D.verdict(D.model(calm, prs, ev, now))
assert v["level"] == "ok" and v["head"] == "On track" and "closing 0.2 per hour, new 0.0 per hour" in v["why"][0], v      # 1 closed in the last 6 h, none opened
idle = D.model([i for i in calm if i["number"] != 1], prs, ev, now)                    # nothing runs, #5 is ready
v = D.verdict(idle)
assert v["level"] == "slow" and v["head"] == "Nothing is being worked on right now", v
pg = D.page(idle)
assert "<h2>Needs you" not in pg and "Nothing is being worked on right now.</p>" in pg  # no empty 'Needs you' card; honest empty state
grow = D.verdict(D.model(calm + [I(20 + k, "OPEN", ["ready-for-agent"], c="2026-11-26T07:30:00Z") for k in range(3)], prs, ev, now))
assert grow["level"] == "slow" and grow["why"] == ["In the last 24 hours 1 issue was closed and 3 new ones came in."], grow
failed = D.verdict(D.model(calm, prs, ev[:2] + [{"ts": now - 600, "issue": 0, "event": "deploy", "ok": False}], now))
assert failed["level"] == "bad" and "failed" in failed["why"][0], failed
esc = D.page(D.model([{**I(31, "OPEN", ["ready-for-agent"]), "title": "<i>x</i> & y"}], prs, ev, now))
assert "&lt;i&gt;x&lt;/i&gt; &amp; y" in esc and "<i>x" not in esc                       # issue titles are escaped
print("ok dashboard")
# v2 (#169): forecast ranges and honesty, truth numbers, running step
f = D.forecast(10, [now - 600 * k for k in range(12)], [now - 3600], now, 48)     # 12 closed in the last 2 h, 1 opened
assert f["net"] and f["net"][0] < f["net"][-1], f                                   # fast (6 h) and slow (24 h) ends of the range
assert D.forecast(10, [now - 60], [now - 60, now - 120], now, 48)["net"] is None    # more opened than closed: not shrinking
assert D.forecast(10, [], [], now, 48)["gross"] is None
assert "not shrinking" in D.fc_text(D.forecast(10, [now - 60], [now - 60, now - 120], now, 48), now, "x")
ev2 = ev + [{"ts": now - 900, "issue": 1, "event": "review_pass"}, {"ts": now - 800, "issue": 1, "event": "merged"},
            {"ts": now - 700, "issue": 2, "event": "start"}, {"ts": now - 600, "issue": 2, "event": "review_fix"}]
log = "2026-11-26 07:00:00 #3: BLOCKED: integrate.sh exit 4\n2026-11-26 07:10:00 #4: BLOCKED: integrate.sh exit 4"
m2 = D.model(issues, prs, ev2, now, log)
assert (m2["truth"]["started"], m2["truth"]["by_runner"], m2["truth"]["fixes"], m2["truth"]["passes"]) == (2, 1, 1, 1), m2["truth"]
assert m2["truth"]["stuck"] == [("integrate.sh exit 4", [3, 4])], m2["truth"]["stuck"]
assert [(r["n"], r["step"]) for r in m2["running"]] == [(1, "deploying")], m2["running"]
assert len(m2["hours"]) == 24 and m2["recent"][0]["n"] == 7
t2 = D.text(m2)
assert "Forecast (estimate" in t2 and "finished by itself 1 (50%)" in t2, t2
pg = D.page(m2)
assert "ESTIMATE" in pg and "How the work really gets done" in pg and "Recently finished" in pg
# #148: the finish-rate tile on the first screen, with the top stuck reasons from runner.log
assert D.S.finish_rate(ev2, now) == (1, 2) and D.S.finish_rate([], now) == (0, 0)
assert D.S.finish_rate(ev2 + [{"ts": now - 90000, "issue": 9, "event": "start"}], now) == (1, 2)      # older than 24 h: not counted
first = pg.split("More details")[0]
assert "1 of 2" in first and "runner finished on its own" in first and "integrate.sh exit 4 (2)" in first, first
low = D.page(D.model(issues, prs, ev2 + [{"ts": now - 500, "issue": 5, "event": "start"}], now, log))     # 1 of 3: under 50%
assert re.search(r'<div class="card attn"><div class="big">1 of 3</div>', low)
print("ok dashboard v2")
# #171 oversight + AI card
wl = "\n".join(["2026-11-26 07:30:00 told orchestrator: IDLE ALARM (watchdog): PR #31 quiet", "2026-11-26 07:40:00 told orchestrator: TREND ALARM: x",
                "2026-11-26 07:50:00 closed window issue-5 (t1, was live)", "2026-11-26 07:55:00 error: boom", "2026-11-26 07:56:00 trends: 24h: started 3",
                "2026-11-24 07:00:00 told orchestrator: too old", "garbage"])
o = D.oversight(wl, now - 30, now - 600, "09:32 · 0 actions", now - 4000, now)
assert (o["told"], o["idle"], o["trend"], o["closed_windows"], o["errors"]) == (2, 1, 1, 1, 1), o
assert o["last_told"][0][1].startswith("TREND") and o["trends_last"] == "trends: 24h: started 3"
assert "STOPPED" not in D.ov_text(o) and "STOPPED" in D.ov_text(D.oversight("", now - 900, None, "", None, now))
m2["ov"] = o; m2["ai"] = {"at": now - 60, "model": "haiku", "text": "- **Good:** things go well.\n- Risk: <b>x</b>"}
pg = D.page(m2)
assert "Oversight: who watches the system" in pg and "STOPPED?" in pg     # observer last ran 67 min ago > 60
vb = D.verdict(m2)
assert vb["level"] == "bad" and vb["head"] == "Something looks wrong" and vb["why"][0].startswith("The observer looks stopped"), vb
assert "PROBLEM" in pg and "2 of 6 checks need a look" in pg and "1 idle alarm and 1 trend alarm" in pg     # observer stopped + #3 blocked
assert [(n, ok) for n, _, _, ok in D.watcher_health(o)] == [("runner", True), ("watchdog", True), ("observer", False)]
assert "<b>Good:</b>" in pg and "AI assessment" in pg and "&lt;b&gt;x&lt;/b&gt;" in pg and "may be wrong" in pg
m2["ai"] = None; assert "Not written yet" in D.page(m2)
print("ok dashboard ai/oversight")
# #173 merge ETA per issue + bottom line
t0 = {"avg_build": 1200, "avg_review": 300, "avg_merge": 3600}
fc0 = {"c6": 2.0, "c24": 1.0}
rows0 = [{"n": 1, "prio": "P0", "state": "ready", "blockers": []}, {"n": 2, "prio": "P1", "state": "ready", "blockers": []},
         {"n": 3, "prio": "P1", "state": "waiting", "blockers": [1]}, {"n": 4, "prio": "P2", "state": "needs_you", "blockers": []},
         {"n": 5, "prio": "P2", "state": "waiting", "blockers": [4]}, {"n": 6, "prio": "P1", "state": "running", "blockers": []}]
run0 = [{"n": 6, "step": "merging (CI)", "for_s": 3000}]
pl = D.eta_plan(rows0, run0, t0, fc0, now, lanes=3)
assert pl[6] == (now + 1050, now + 1575), pl[6]                                  # merging: half the CI/merge wait (2100 s)
assert pl[1] == (now + 3600, now + 5400) and pl[2] == (now + 3600, now + 7200), (pl[1], pl[2])   # at least one cycle; place 2 at 1/h = 2 h
assert pl[3][0] >= pl[1][0] + 3600 and pl[3][1] >= pl[1][1] + 5400, pl[3]           # after its blocker + one cycle
assert pl[4] == "waits for you" and pl[5] == "after #4", (pl[4], pl[5])
assert D.eta_str("waits for you", now) == "waits for you" and "–" in D.eta_str(pl[2], now)
mm = {"plan": pl, "rows": [{**r, "title": "t"} for r in rows0], "now": now}
bl = dict(D.bottom_line(mm))
assert "all 1 P0" in bl and "2 without an estimate" in bl["everything open now"], bl
pg = D.page(m2)
assert "When will it be finished?" in pg and "<h2>Timeline" in pg and "ESTIMATE" in pg and "Next in line" in pg
assert "≈ " + D.eta_str(m2["plan"][1], now) in pg and "merged, now going live" in pg     # the running issue: its estimate and its step in plain words
assert "No estimate for" in pg and "(waits for you)" in pg                              # the P0 that waits for the owner is named, not hidden
assert pg.count("<details") >= 6 and "How these numbers are made" in pg and "stats.jsonl" in pg.split("How these numbers are made")[1]
assert "stats.jsonl" not in pg.split("More details")[0]                                # no internal file names on the first screen
assert D.last_eta(mm, mm["rows"])[0] == (max(x[0] for x in pl.values() if isinstance(x, tuple)), max(x[1] for x in pl.values() if isinstance(x, tuple)))
assert "Bottom line (estimate)" in D.text(m2)
pl1 = D.eta_plan(rows0, run0, t0, {"c6": 50.0, "c24": 50.0}, now, lanes=1)        # 1 lane, busy until #6 merges
assert pl1[1][0] == now + 1050 + 3600 and pl1[2][0] == now + 1050 + 7200, (pl1[1], pl1[2])   # lane frees, then one cycle each
print("ok merge eta")
# #136 cloud lanes: lanes line, one row per cloud lane, STALE, not in "Running now"
ic = issues + [I(11, "OPEN", ["in-progress", "cloud", "P0"]), I(12, "OPEN", ["cloud"])]
cl = [{"n": 11, "title": "t11", "state": "working", "line": "", "last": "2026-11-26T06:30:00Z", "stale": True, "pr": "", "session": "https://claude.ai/code/session_01A"},
      {"n": 12, "title": "t12", "state": "done", "line": "RESULT: DONE", "last": "2026-11-26T07:50:00Z", "stale": False, "pr": "https://github.com/x/y/pull/201", "session": ""}]
m3 = D.model(ic, prs, ev, now, "", cl)
assert m3["lanes"] == f"local 1/{D.R.CFG.get('local_lanes', 3)} · cloud 1/{D.R.CFG.get('remote_lanes', 0)}" + (f" · canary slot 0/{D.R.CANARY_SLOT} free" if D.R.CANARY_SLOT else ""), m3["lanes"]   # #263: done #12 not a lane; #910: the canary slot is shown
assert [r["n"] for r in m3["running"]] == [1], m3["running"]
t3 = D.text(m3)
assert "Lanes: local 1/" in t3 and "cloud #11 t11 — working · last " in t3 and " · STALE · https://claude.ai/code/session_01A" in t3, t3
assert "cloud #12" not in t3 and "Cloud done: #12 t12" in t3, t3                         # #263: done goes to DONE, not the lanes
pg3 = D.page(m3)
assert "Cloud lanes" in pg3 and ">session</a>" in pg3 and "STALE" in pg3
assert "Cloud lanes" not in D.page(m)
assert "Cloud lanes" in pg3 and "Cloud done" in pg3 and "pull/201" not in pg3.split("Cloud lanes")[1].split("</section>")[0]
assert [c["n"] for c in m3["cloud"]] == [11] and [c["n"] for c in m3["cloud_done"]] == [12]
# #263: all cloud sessions done -> no cloud lane, count 0; a manual session still working gets a 'manual' tag
m5 = D.model(ic, prs, ev, now, "", [{**cl[0], "state": "done"}, cl[1]])
assert m5["cloud_n"] == 0 and m5["cloud"] == [] and "Cloud lanes" not in D.page(m5), m5["lanes"]
m6 = D.model(ic, prs, ev, now, "", [{**cl[0], "manual": True}, cl[1]])
assert "cloud #11 t11 — working · manual · last " in D.text(m6) and '<span class="tag">manual</span>' in D.page(m6)
print("ok dashboard cloud")
# #192: with deploy_in_ci the deploys come from the GitHub deployments of the deploy workflow (environment production), not stats.jsonl
st = [{"state": "success", "created_at": "2026-11-26T07:50:00Z", "environment_url": "https://ab.oren-game.pages.dev"},
      {"state": "failure", "created_at": "2026-11-26T07:20:00Z", "environment_url": ""}, {"state": "in_progress", "created_at": "2026-11-26T07:55:00Z"}, None]
de = D.deploy_events(st)
assert de == [{"ts": now - 600, "issue": 0, "event": "deploy", "ok": True, "url": "https://ab.oren-game.pages.dev"},
              {"ts": now - 2400, "issue": 0, "event": "deploy", "ok": False, "url": ""}], de
md = D.model(issues, prs, [e for e in ev if e["event"] != "deploy"] + de, now)
assert md["last_deploy"]["ok"] is True and md["truth"]["deploys_ok"] == 1 and md["truth"]["deploys_fail"] == 1
assert D.merge_deploys(ev, de, ci=True) == [e for e in ev if e["event"] != "deploy"] + de      # old runner deploy records are dropped
assert D.merge_deploys(ev, de, ci=False) == ev
print("ok dashboard ci deploys")
# #400: the deploy workflow's pregen job posts a 'voice-missing' commit status; a non-zero count is shown, never as a failure
vs = [{"context": "tests", "state": "success", "description": "green"},
      {"context": "voice-missing", "state": "success", "description": "22 of 3400 kid sentences have no recording yet"}]
assert D.voice_missing(vs) == {"n": 22, "text": "22 of 3400 kid sentences have no recording yet"}, D.voice_missing(vs)
assert D.voice_missing([{"context": "tests", "description": "x"}]) is None and D.voice_missing([]) is None
mv = D.model(issues, prs, ev, now); mv["voice"] = D.voice_missing(vs)
assert "Voice: 22 of 3400 kid sentences have no recording yet (first 20 in the deploy log)" in D.text(mv)
hc = D._health_card(mv)
assert "Voice recordings" in hc and "22 of 3400 kid sentences" in hc and "MISSING" in hc
mv0 = D.model(issues, prs, ev, now); mv0["voice"] = D.voice_missing([{"context": "voice-missing", "description": "0 of 3400 kid sentences have no recording yet"}])
assert "Voice:" not in D.text(mv0) and "no recording yet" not in D._health_card(mv0)
bad = lambda h: re.search(r"(\d+) of \d+ checks need", h)
assert (bad(hc).group(1) if bad(hc) else "0") == (bad(D._health_card(mv0)).group(1) if bad(D._health_card(mv0)) else "0")   # not a failure
print("ok dashboard voice missing (#400)")
m3["governor"] = "governor: 6 lanes (5h 40% -> ~89% at 19:00)"
assert "Lanes: " in D.text(m3) and "· governor: 6 lanes (5h 40% -> ~89% at 19:00)" in D.text(m3) and "governor: 6 lanes" in D.page(m3)
m3["governor"] = "governor: 4 lanes · efficiency 1.00 merged/10% (last 0.75) · wasted 1 (last 3)"   # #245
assert "efficiency 1.00 merged/10% (last 0.75) · wasted 1 (last 3)" in D.text(m3) and "efficiency 1.00 merged/10%" in D.page(m3)
print("ok dashboard governor")

# #1385: the AI summary input labels 'used now' and 'projected at the reset' in words, so 27% used and an 89% projection cannot read as one number
mA = dict(m3, ov={"watchdog_age": 10, "observer_age": 20, "runner_age": 30, "told": 1, "idle": 0, "trend": 0, "closed_windows": 0, "errors": 0, "trends_last": ""})
mA["governor"] = "governor: 1 lanes: week 27%, on pace, 4 ready · b̂ 0.20%/h (prior) · week -> 89% (24h slope, b0 0.30%/h) · 5h 12% (cap 97%)"
ai = D.ai_numbers(mA)
assert "week used now 27%" in ai and "projected week usage at the weekly reset (a forecast, NOT used so far): 89%" in ai, ai
assert "week -> 89%" not in ai and "week 27%" not in ai, ai                          # no bare number left to misread
assert ai.startswith(D.text(mA).split("Lanes: ")[0][:40]) and D.ov_text(mA["ov"]) in ai   # still the page's own numbers + the oversight line
assert "used now" in D.AI_PROMPT and "projected" in D.AI_PROMPT and "never" in D.AI_PROMPT.lower().split("projected")[1], D.AI_PROMPT   # the prompt says which is which
mA["governor"] = "governor: 6 lanes (5h 40% -> ~89% at 19:00)"                       # the 5h arrow form is a forecast too
assert "5h used now 40%" in D.ai_numbers(mA) and "projected" in D.ai_numbers(mA).split("5h used now 40%")[1][:60] and "-> ~89%" not in D.ai_numbers(mA)
mA["governor"] = ""
assert "Lanes: " in D.ai_numbers(mA)                                                   # no governor line: nothing to relabel, nothing breaks
print("ok dashboard AI summary labels used vs projected (#1385)")
m3["github"] = "GitHub: 12 calls/min · graphql 900/5000 (18%) · core 4900/5000 (98%) · cache 20 s old · ALARM GitHub budget < 20%"   # #329
assert m3["github"] in D.text(m3) and "graphql 900/5000 (18%)" in D.page(m3)
print("ok dashboard GitHub line (#329)")
m3["canary"] = "flow ok 14:45"   # #330: .runs/canary.json text
assert "Canary: flow ok 14:45" in D.text(m3) and "Canary: flow ok 14:45" in D.page(m3)
m3["canary"] = "NEEDS-ATTENTION: canary #401 step pr late (30 min)"
assert "Canary: NEEDS-ATTENTION: canary #401 step pr late (30 min)" in D.text(m3)
print("ok dashboard canary line (#330)")
# #538: canary PRs are counted on their own, not in 'merged by runner' (nor in 'not finished by the runner')
ci = issues + [I(60, "CLOSED", ["canary", "express", "P3", "pack"], cl="2026-11-26T07:30:00Z")]
cprs = prs + [{"number": 61, "state": "MERGED", "mergedAt": "2026-11-26T07:20:00Z", "headRefName": "claude/x", "title": "canary", "body": "Fixes #60"},
              {"number": 62, "state": "MERGED", "mergedAt": "2026-11-26T07:40:00Z", "headRefName": "lane/60", "title": "canary", "body": ""}]
cev = ev2 + [{"ts": now - 2400, "issue": 60, "event": "start"}, {"ts": now - 1200, "issue": 60, "event": "merged"}]
mc = D.model(ci, cprs, cev, now, log)
assert (mc["truth"]["started"], mc["truth"]["by_runner"], mc["truth"]["canary"]) == (2, 1, 2), mc["truth"]
assert mc["merged_24h"] == 1, "the canary PRs are not in the merged count either"
assert "canary PRs merged 2 (not counted above)" in D.text(mc), D.text(mc)
assert "2</b> canary pull requests" in D.page(mc)
print("ok dashboard canary PRs apart (#538)")
# #236: an in-progress issue running remote without the cloud label is a cloud lane (a remote.cloud() row), not local
ic4 = issues + [I(13, "OPEN", ["in-progress", "P0"])]
cl4 = [{"n": 13, "title": "t13", "state": "working", "line": "", "last": "2026-11-26T07:50:00Z", "stale": False, "pr": "", "session": ""}]
m4 = D.model(ic4, prs, ev, now, "", cl4)
assert m4["cloud_n"] == 1 and 13 not in [r["n"] for r in m4["running"]], (m4["cloud_n"], m4["running"])
assert m4["lanes"] == f"local 1/{D.R.CFG.get('local_lanes', 3)} · cloud 1/{D.R.CFG.get('remote_lanes', 0)}" + (f" · canary slot 0/{D.R.CANARY_SLOT} free" if D.R.CANARY_SLOT else ""), m4["lanes"]
print("ok dashboard remote lanes")
# #277: a remote run waiting for a core slot is listed as 'waiting for core slot', but is no busy cloud lane and not a local one
cl7 = [{"n": 13, "title": "t13", "state": "waiting for core slot", "line": "", "last": "2026-11-26T07:50:00Z", "stale": False, "pr": "", "session": ""}]
m7 = D.model(ic4, prs, ev, now, "", cl7)
assert m7["cloud_n"] == 0 and 13 not in [r["n"] for r in m7["running"]], (m7["cloud_n"], m7["running"])
assert "cloud #13 t13 — waiting for core slot" in D.text(m7) and "waiting for core slot" in D.page(m7)
assert m7["lanes"] == f"local 1/{D.R.CFG.get('local_lanes', 3)} · cloud 0/{D.R.CFG.get('remote_lanes', 0)}" + (f" · canary slot 0/{D.R.CANARY_SLOT} free" if D.R.CANARY_SLOT else ""), m7["lanes"]
print("ok dashboard core wait (#277)")
# #282: batch members count under their batch; manual and later have their own counts, not 'not triaged'
pk = [I(40, "OPEN", ["ready-for-agent", "P2"], body="- [ ] #41  a\n- [ ] #42  b") | {"title": "Batch: x (#41, #42)"},
      I(41, "OPEN", ["P2"]), I(42, "OPEN", ["P2"]), I(43, "OPEN", ["manual"]), I(44, "OPEN", ["later"]), I(45, "OPEN", [])]
mp = D.model(pk, prs, ev, now)
assert {k: [r["n"] for r in v] for k, v in mp["by_state"].items() if v} == {"ready": [40], "batch": [41, 42], "manual": [43], "later": [44], "other": [45]}, mp["by_state"]
assert [r["batch"] for r in mp["by_state"]["batch"]] == [40, 40] and mp["plan"][41] == "in batch #40" and mp["plan"][43] == "manual"
tp = D.text(mp)
assert "in a batch 2" in tp and "not triaged / other 1" in tp and "In batches: #40 (#41 #42)" in tp, tp
assert "In a batch" in D.page(mp)
print("dashboard #282 OK")
# #280: 'not triaged' counts only the leftovers (no live state); an open PR or an open owner question is a live state
lf = [I(50, "OPEN", []), I(51, "OPEN", []), I(52, "OPEN", ["later"]), I(53, "OPEN", ["needs-triage"]), I(54, "OPEN", ["later"])]
lprs = [{"number": 60, "state": "OPEN", "mergedAt": None, "headRefName": "lane/51", "title": "x", "body": ""}]
ml = D.model(lf, lprs, ev, now, qnums={52})
assert [r["n"] for r in ml["by_state"]["other"]] == [50], ml["by_state"]
assert [r["n"] for r in ml["by_state"]["aside"]] == [51], ml["by_state"]
assert ml["leftovers"] == [50, 53, 54], ml["leftovers"]
ml["questions"] = [{"key": "k", "window": "#52", "text": "q", "url": "u", "at": "2026-11-25T02:00:00Z"}]
tl = D.text(ml)
assert "Not triaged (no live state, #280): 3 (#50 #53 #54)" in tl, tl
assert "waiting for owner 30h" in tl, tl
print("dashboard #280 OK")
# 26 Nov (#465): the 'waiting for another issue' count uses select()'s rule: an open 'later' blocker counts as done
_li = [I(20, "OPEN", ["later", "pack"]), I(21, "OPEN", ["pack"]),
       I(22, "OPEN", ["ready-for-agent"], body="Blocked by: #20"), I(23, "OPEN", ["ready-for-agent"], body="Blocked by: #21")]
_lm = D.model(_li, [], [], now)
assert [r["n"] for r in _lm["by_state"]["waiting"]] == [23] and 22 in [r["n"] for r in _lm["by_state"]["ready"]], _lm["by_state"]
assert {r["n"]: r["blockers"] for r in _lm["rows"]}[22] == [], _lm["rows"]
print("dashboard #465 OK")

# #618: bugs found by the tester / the post-deploy tour vs bugs the owner reports from the live game (a photo or "Owner" in the body)
_bm = D.model(issues + [I(30, "OPEN", ["bug", "P0"], body="tour failed\n<!-- found-by: tester -->"),
                        I(31, "CLOSED", ["bug"], cl="2026-11-26T07:00:00Z", body="Owner (27 Nov): no voice"),
                        I(32, "OPEN", ["bug"], body="![shot](https://x/y.png) skip does nothing"),
                        I(33, "OPEN", ["enhancement"], body="Owner wants")], prs, ev, now)
assert _bm["bug_sources"] == {"tester": 1, "owner": 2}, _bm["bug_sources"]
assert "Bugs found by the tester: 1 · reported by the owner from the live game: 2" in D.text(_bm), D.text(_bm)
assert "found by the tester" in D.page(_bm)
# #1213: control session context against the refresh limit
assert D.ctx_line({"_ctx": {"orchestrator": 90000, "inbox": 160000}, "_ctx_limit": 150000}) == "Control context: inbox 160k/150k NEEDS-ATTENTION · orchestrator 90k/150k"
assert D.ctx_line({}) == "" and D.ctx_line({"_ctx": {"inbox": 1}}) == ""
# #1966: no f-string that nests its own quote inside a {} field (a SyntaxError before Python 3.12)
import tokenize, io
from pathlib import Path
_st, _bad = [], []
for _t in tokenize.generate_tokens(io.StringIO(Path(D.__file__).read_text(encoding="utf-8")).readline):
    if getattr(tokenize, "FSTRING_START", None) is None: break
    if _t.type == tokenize.FSTRING_START:
        if _st and _st[-1] == _t.string[-1]: _bad.append(_t.start[0])
        _st.append(_t.string[-1])
    elif _t.type == tokenize.FSTRING_END: _st.pop()
assert not _bad, f"dashboard.py f-string nests its own quote (needs Python 3.12) at lines {sorted(set(_bad))}"
print("dashboard #618 OK")
