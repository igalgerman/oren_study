"""#219 nightly retro + handoff + batch trigger with a fake claude and a fake gh. Run: python3 tools/runner/test_nightly.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import base64, json, subprocess, sys, threading, time
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R
import nightly as N

tmp = Path(tempfile.mkdtemp())
N.STATE = tmp / "nightly.state.json"
_dot = []; N.DOT_SUMMARY = lambda day: (_dot.append(day), "Dot ops " + day)[1]   # #2126: never the real console
N.trends_summary = lambda now: "24h: started 3"
N.transcripts = lambda now: "(none today)"
R.CFG["inspector_handoff"] = str(tmp / "INSPECTOR_HANDOFF.md")
R.CFG["retro_where"] = "local"     # the local (headless) mode first; #289's cloud mode is tested at the end

class FakeClaude:
    def __init__(self, out="", rc=0, gate=None, timeout=False): self.out, self.rc, self.gate, self.timeout, self.calls = out, rc, gate, timeout, []
    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.gate: self.gate.wait(5)
        if self.timeout: raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        return subprocess.CompletedProcess(cmd, self.rc, self.out, "")

class FakeGH:
    def __init__(self, existing=(), comments=()): self.calls, self.existing, self.comments = [], list(existing), list(comments)
    def __call__(self, argv, **kw):
        a = argv[1:]; self.calls.append(a)
        if a[:2] == ["issue", "list"]: return 0, json.dumps([{"number": 1, "title": t, "state": "OPEN"} for t in self.existing])
        if a[0] == "api" and "POST" in a and any(x.endswith("/issues") for x in a): return 0, json.dumps({"number": 300, "html_url": "https://github.com/x/y/issues/300"})     # #4313: the standing issue
        if a[0] == "api" and "POST" in a and any(x.endswith("/comments") for x in a): return 0, json.dumps({"html_url": "https://github.com/x/y/issues/300#issuecomment-9"})
        if a[0] == "api" and "/comments" in a[1]: return 0, json.dumps(self.comments)
        if a[:2] == ["issue", "create"]: return 0, "https://github.com/x/y/issues/300\n"
        if a[0] == "api" and "contents/ORCHESTRATOR.md?ref=main" in a[-1]:
            return 0, json.dumps({"sha": "f1", "content": base64.b64encode(b"# Orch\n\n## Rules\nx\n").decode()})
        if a[0] == "api" and a[-1].endswith("git/ref/heads/main"): return 0, json.dumps({"object": {"sha": "abc"}})
        if a[0] == "api" and "pulls" in " ".join(a): return 0, json.dumps({"html_url": "https://github.com/x/y/pull/301"})
        return 0, "{}"

# ---- pure ----
OUT = ("thinking...\nRETRO: cap the core lane at 2 | EVIDENCE: 14:02 #166 waited 59 min for a core slot\n"
       "RETRO: be nicer | EVIDENCE:\n- RETRO: rerun flaky reading suite alone | EVIDENCE: runner.log 16:40 #210 BLOCKED reading\n"
       "HANDOFF-INSPECTOR:\nWatch #210.\nHANDOFF-ORCHESTRATOR:\nStart with #166.\n")
props, insp, orch = N.parse(OUT)
assert props == [("cap the core lane at 2", "14:02 #166 waited 59 min for a core slot"), ("rerun flaky reading suite alone", "runner.log 16:40 #210 BLOCKED reading")]
assert insp == "Watch #210." and orch == "Start with #166."
assert N.parse("".join(f"RETRO: p{i} | EVIDENCE: #{i}\n" for i in range(10)))[0][2] == ("p2", "#2") and len(N.parse("".join(f"RETRO: p{i} | EVIDENCE: #{i}\n" for i in range(10)))[0]) == 3
assert N.parse("nothing useful") is None and N.parse("") is None
assert N.replace_section("# A\n\n## UPDATE\nold\nold2\n\n## Next\nkeep\n", "## UPDATE", "new") == "# A\n\n## UPDATE\nnew\n\n## Next\nkeep\n"
assert N.replace_section("# A\n", "## UPDATE", "new") == "# A\n\n## UPDATE\nnew\n" and N.replace_section("", "## UPDATE", "n") == "## UPDATE\nn\n"
# #2884: the orchestrator handoff never pushes ORCHESTRATOR.md over its cap (read from startup.py)
import startup as _S
_cap = dict(_S.CAPS["orchestrator"])["ORCHESTRATOR.md"]
_base = "# Orch\n\nrules " + "r" * 7000 + "\n\n## Handoff (nightly)\nDo first: run `journal_events.py prs`; answer any RETRO line.\nold item\n\n## Tail\nkeep me\n"
_long = " ".join(f"Sentence number {i} is here." for i in range(400))
_fit, _left = N.fit_section(_base, N.ORCH_HEADING, _long, _cap)       # #3800: too long -> day's items left out, standing kept
assert len(_fit) <= _cap and _left == _long and "Do first: run `journal_events.py prs`; answer any RETRO line." in _fit
assert "cut: over cap" not in _fit and "old item" not in _fit and _fit.endswith("## Tail\nkeep me\n")
_fit2, _left2 = N.fit_section(_base, N.ORCH_HEADING, "Do first: bogus\nStart with #166.", _cap)   # a model-written 'Do first:' never replaces the standing one
assert _left2 == "" and "Do first: run `journal_events.py prs`" in _fit2 and "bogus" not in _fit2 and "Start with #166." in _fit2 and "old item" not in _fit2
# #3516: the handoff leaves headroom, so a PR merged at the same time cannot push the file over the cap (main stayed red for hours)
assert N.ORCH_CAP() <= _cap - 300 and N.ORCH_CAP() > _cap - 1000, N.ORCH_CAP()
assert N.project_dir("C:/work/Oren_study/a") == "C--work-Oren-study-a"
tr = "\n".join(json.dumps(e) for e in [{"type": "user", "message": {"content": "hi  there"}}, {"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}, {"type": "tool_use"}]}}, {"type": "system"}]) + "\nbad"
assert N.transcript_tail(tr) == "user: hi there\nassistant: ok"
assert N.today_lines("2026-11-26 10:00 a\n2026-11-25 23:00 b\n2026-11-26 11:00 c", "2026-11-26") == "2026-11-26 10:00 a\n2026-11-26 11:00 c"
t23, t22 = time.strptime("2026-11-26 23:05", "%Y-%m-%d %H:%M"), time.strptime("2026-11-26 22:59", "%Y-%m-%d %H:%M")
assert N.retro_due(t23, 23, None) and not N.retro_due(t22, 23, None) and not N.retro_due(t23, 23, "2026-11-26") and not N.retro_due(t23, 0, None)
# #4021: left-out handoff items are named on the retro issue (the url's, else the existing standing one), else in the tell() message; nothing left = nothing posted
class BigGH(FakeGH):
    def __call__(self, argv, **kw):
        if argv[1:2] == ["api"] and "contents/ORCHESTRATOR.md?ref=main" in argv[-1]:
            self.calls.append(argv[1:]); return 0, json.dumps({"sha": "f1", "content": base64.b64encode(_base.encode()).decode()})
        return super().__call__(argv, **kw)
def _left_run(gh, text, url=None):
    N.GH = gh; tl = []; N.orchestrator_handoff_pr(text, "2026-11-26", lambda m: None, url, tell=tl.append)
    return [c for c in gh.calls if c[:2] == ["issue", "comment"]], tl
_c, _t = _left_run(BigGH(existing=["Daily retro"]), _long)
assert len(_c) == 1 and _c[0][2] == "1" and "did not fit" in " ".join(_c[0]) and not _t, (len(_c), _t)      # no new retro issue today: the existing standing issue
_c, _t = _left_run(BigGH(), _long)
assert not _c and len(_t) == 1 and "left out" in _t[0] and "Sentence number 1 " in _t[0], (_c, len(_t))      # no issue at all: the tell() message
_c, _t = _left_run(BigGH(existing=["Daily retro"]), _long, "https://github.com/x/y/issues/77")
assert len(_c) == 1 and _c[0][2] == "77" and not _t, (len(_c), _t)      # a new retro issue: commented there as today
_c, _t = _left_run(BigGH(existing=["Daily retro"]), "Start with #166.")
assert not _c and not _t, (_c, _t)      # nothing left out: nothing extra
print("ok parse")

# ---- one run: read-only command, issue 'Daily retro <date>' (retro, P2), handoffs, nothing applied ----
told, logs = [], []
fc = N.RUN = FakeClaude(OUT); g = N.GH = FakeGH()
now = time.mktime(time.strptime("2026-11-26 23:05", "%Y-%m-%d %H:%M"))
Path(R.CFG["inspector_handoff"]).write_text("# Inspector\n\n## UPDATE\nyesterday\n\n## Rules\nr\n", encoding="utf-8")
assert N.run_once(told.append, logs.append, now)
cmd, kw = fc.calls[0]
assert cmd[1:7] == ["-p", "--model", "sonnet", "--effort", "medium", "--no-session-persistence"] and kw["timeout"] == 900 and "retro.md" in kw["input"] and "handoff.md" in kw["input"]
assert "Edit" not in cmd and "Write" not in cmd and not any("comment" in c or "create" in c or "edit" in c for c in cmd)
ci = [c for c in g.calls if c[0] == "api" and "POST" in c and any(x.startswith("title=") for x in c)][0]
assert "title=Daily retro" in ci and "labels[]=retro" in ci and "labels[]=P2" in ci, ci                      # #4313: the standing issue, made once
assert not [c for c in g.calls if c[:2] == ["issue", "create"]]
cm = [c for c in g.calls if c[0] == "api" and "POST" in c and any(x.startswith("body=<!-- retro-day 2026-11-26 -->") for x in c)][0]
body = next(x for x in cm if x.startswith("body="))
assert "Daily retro 2026-11-26" in body and "1. cap the core lane at 2" in body and "Evidence: 14:02 #166" in body and "be nicer" not in body
assert Path(R.CFG["inspector_handoff"]).read_text(encoding="utf-8") == "# Inspector\n\n## UPDATE\nWatch #210.\n\n## Rules\nr\n"
put = [c for c in g.calls if c[:3] == ["api", "-X", "PUT"]][0]
assert "branch=nightly/handoff-2026-11-26" in put and "## Handoff (nightly)\nStart with #166." in base64.b64decode(next(x for x in put if x.startswith("content="))[8:]).decode()
assert not any("ref=refs/heads/main" in x for c in g.calls for x in c)                       # never a direct push to main
assert any("base=main" in c for c in g.calls if "pulls" in " ".join(c)) and "pull/301" in told[0] and "issues/300" in told[0]
g2 = N.GH = FakeGH(existing=["Daily retro"], comments=[{"body": "<!-- retro-day 2026-11-26 -->\nDaily retro 2026-11-26\nRETRO: x | EVIDENCE: #1"}]); N.run_once(told.append, logs.append, now)
assert not [c for c in g2.calls if c[0] == "api" and "POST" in c and any(x.startswith("body=<!-- retro-day") for x in c)]      # never two reports a day (#4313)
assert not [c for c in g2.calls if c[:2] == ["issue", "create"]]
N.RUN = FakeClaude(timeout=True); assert N.run_once(told.append, logs.append, now) is None
N.RUN = FakeClaude("x", rc=1); assert N.run_once(told.append, logs.append, now) is None
print("ok run")

# ---- retro_if_due: once per day, never two at once, off when 0 ----
gate = threading.Event(); N.RUN = FakeClaude(OUT, gate=gate); N.GH = FakeGH()
assert N.retro_if_due(told.append, logs.append, hour=0, now=now) is False                       # off
assert N.retro_if_due(told.append, logs.append, hour=23, now=now - 3600) is False                # before 23:00
assert N.retro_if_due(told.append, logs.append, hour=23, now=now) is True
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + 86400) is False               # first still running: never two
gate.set()
for _ in range(100):
    if not N._running["v"]: break
    time.sleep(0.05)
assert not N._running["v"] and len(N.RUN.calls) == 1
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + 600) is False                 # once per day
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + 86400) is True                # next day
for _ in range(100):
    if not N._running["v"]: break
    time.sleep(0.05)
R.CFG["retro_hour"] = 0; assert N.retro_if_due(told.append, logs.append, now=now + 3 * 86400) is False; R.CFG["retro_hour"] = 23
print("ok due")

# ---- batch trigger: once a day, early when one lane has >= 8 ready P2/P3 unbatched issues ----
I = lambda n, *L, title="x": {"number": n, "title": title, "labels": ["ready-for-agent", *L]}
iss = [I(1, "pack"), I(2, "pack", "P1"), I(3, "pack", "cloud"), I(4, "core", "P3"), {"number": 5, "title": "x", "labels": ["pack"]}, I(6, "pack", title="Batch: x"), I(7, "pack", "bug")]
assert N.batchable(iss) == {"pack": [1], "core": [4]}
bnow = time.mktime(time.strptime("2026-11-26 08:00", "%Y-%m-%d %H:%M"))
N.STATE.unlink(missing_ok=True); sent = []
send = lambda t: sent.append(t) or 0
assert "/batch" in N.batch_tick(send, logs.append, iss, bnow) and len(sent) == 1                  # first of the day
assert N.batch_tick(send, logs.append, iss, bnow + 600) is None                                     # once a day
many = [I(n, "pack") for n in range(10, 18)]
assert N.batch_tick(send, logs.append, many, bnow + 3600) is None                                   # 8 ready, but < 6 h after the last tell
assert "8 ready P2/P3 issues in lane pack" in N.batch_tick(send, logs.append, many, bnow + 7 * 3600) and len(sent) == 2
assert N.batch_tick(lambda t: 1, logs.append, iss, bnow + 2 * 86400) is None                        # inbox not reachable: retried next tick
assert N.batch_tick(send, logs.append, iss, bnow + 2 * 86400) and len(sent) == 3
# #1507: batchable() counts only issues the batch skill can group (one test per kind it leaves out)
B = lambda n, *L, title="x", body="": {"number": n, "title": title, "labels": ["ready-for-agent", "pack", *L], "body": body}
assert N.batchable([B(1), B(2, title="Polish backlog (pack)")]) == {"pack": [1]}                       # rolling Polish backlog list
assert N.batchable([B(1), B(4), B(2, body="Blocked by: #4"), B(3, body="x\n- Blocked by: #4, #99")]) == {"pack": [1]}   # an open 'Blocked by' (2, 3); #4 is blocked-by of them -> out too
assert N.batchable([B(2, body="Blocked by: #1"), B(1)]) == {}                                            # an issue another one is blocked by (and #2 waits itself)
assert N.batchable([B(1, body="Blocked by: #500"), B(5)]) == {"pack": [1, 5]}                           # blocker not in the open list (closed) = no block
for lab in ("owner-merge", "no-automerge", "express"): assert N.batchable([B(1), B(2, lab)]) == {"pack": [1]}, lab
# an early repeat is sent only when a countable issue is new since the last request; the daily check stays
many = [I(n, "pack") for n in range(10, 18)]
N.STATE.unlink(missing_ok=True); sent.clear()
assert N.batch_tick(send, logs.append, many, bnow) and len(sent) == 1
assert N.batch_tick(send, logs.append, many, bnow + 7 * 3600) is None and len(sent) == 1               # same 8, 7 h later: nothing new
many2 = many + [I(18, "pack")]
assert N.batch_tick(send, logs.append, many2, bnow + 7 * 3600) and len(sent) == 2                       # one new countable issue: early repeat
assert N.batch_tick(send, logs.append, many2, bnow + 14 * 3600) is None and len(sent) == 2
assert N.batch_tick(send, logs.append, many2, bnow + 86400) and len(sent) == 3                          # next day: the daily check still sends
N.GH = FakeGH(); N._batch_chk["at"] = 0
N.batch_tick(send, logs.append, None, bnow + 3 * 86400); N.batch_tick(send, logs.append, None, bnow + 3 * 86400 + 60)
assert len([c for c in N.GH.calls if c[:2] == ["issue", "list"]]) == 1                              # issue list read at most every 30 min
print("ok batch")

# #282: night report once a day at retro_hour: every open issue not ready-for-agent with its reason; no reason = alarm
lt = lambda h: time.mktime((2026, 11, 26, h, 5, 0, 0, 0, -1))
iss = [{"number": 5, "title": "t5", "state": "OPEN", "labels": ["later"], "body": "", "updatedAt": "2026-11-20T00:00:00Z", "createdAt": "2026-11-20T00:00:00Z"}]
told = []
assert N.night_report_if_due(told.append, lambda s: None, hour=23, now=lt(22), data=lambda: (iss, [], set())) is None and told == []
assert N.night_report_if_due(told.append, lambda s: None, hour=23, now=lt(23), data=lambda: (iss, [], set())).startswith("NIGHT REPORT")
assert len(told) == 1 and "ALARM no reason: #5" in told[0], told
# #2246: the night report carries the flaky causes (count by job + step) kept in the health state
import health as _H
(_H.hdir() / "state.json").write_text(json.dumps({"flaky": {"x": time.time(), "y": time.time()}, "flaky_why": {"x": {"job": "shard (2)", "step": "Run suites"}, "y": {"job": "shard (2)", "step": "Run suites"}}}), encoding="utf-8")
_st0 = N.STATE; N.STATE = tmp / "flaky.state.json"
_t = N.night_report_if_due([].append, lambda s: None, hour=23, now=lt(23), data=lambda: (iss, [], set()))
assert "Q6 flaky causes: 2x shard (2) / Run suites" in _t, _t
assert "SCOREBOARD:" in _t, _t      # #3334
assert "MSG" in _t, _t      # #3347
(_H.hdir() / "state.json").unlink(); N.STATE = _st0
assert N.night_report_if_due(told.append, lambda s: None, hour=23, now=lt(23) + 60, data=lambda: (iss, [], set())) is None and len(told) == 1   # once a day
print("nightly #282 night report OK")

# #849: GAME line: share of merged PRs that are game, ALARM under 50%, one owner message a day
import owner_push
NOWG = lt(23)
def pr(files, hours=1, game_repo=False): return {"ts": NOWG - hours * 3600, "files": files, "game_repo": game_repo}
G, S = ["oren2/talents.js"], ["tools/runner/x.py"]
l = N.game_line([pr(G)] * 3 + [pr(S)] * 7, NOWG)                       # 3 game of 10 -> 30% + ALARM
assert l == "GAME: 3 of 10 merged PRs in 24 h were game (30%) \u00b7 7d: 30% ALARM", l
l = N.game_line([pr(G)] * 6 + [pr(S)] * 4, NOWG)                       # 6 of 10 -> no alarm
assert l == "GAME: 6 of 10 merged PRs in 24 h were game (60%) \u00b7 7d: 60%", l
assert "ALARM" not in N.game_line([pr(G)] * 5 + [pr(S)] * 5, NOWG)      # exactly 50% is not under
assert N.game_line([pr(["oren2/tests/budget.txt"])] * 4 + [pr(G)], NOWG).startswith("GAME: 1 of 5") and "ALARM" in N.game_line([pr(["oren2/tests/budget.txt"])] * 4 + [pr(G)], NOWG)   # budget-only = system
# #3766: STARTS line: game vs factory starts of the last 7 days, ALARM over 40% factory
SEV = lambda side, **k: {"event": "start", "ts": NOWG - 3600, "cause": "first", "side": side, **k}
l = N.starts_line([SEV("game")] * 6 + [SEV("infra")] * 4, NOWG, 40)
assert l == "STARTS 7d (#3766): game 6, factory 4 (40% factory, limit 40%)", l
l = N.starts_line([SEV("game")] * 5 + [SEV("infra")] * 5, NOWG, 40)
assert l == "STARTS 7d (#3766): game 5, factory 5 (50% factory, limit 40%) ALARM", l
assert N.starts_line([SEV("game"), SEV("infra", free=True), SEV("infra", cause="review_fix"), SEV("infra", ts=NOWG - 9 * 86400)], NOWG, 40) == "STARTS 7d (#3766): game 1, factory 0 (0% factory, limit 40%)"
assert N.starts_line([], NOWG) == "STARTS 7d (#3766): no counted starts yet"
assert not N.is_game_pr(["oren2/tests/budget.txt", "docs/x.md", "oren2/README.md", "oren2/docs/a.txt"]) and N.is_game_pr(["oren2/tests/budget.txt", "oren2/arcade.js"])
assert N.is_game_pr(["anything.py"], in_game_repo=True)                 # after the split (#792) a PR in the GAME repo is game
l = N.game_line([pr(G, 2)] + [pr(S, 30)] * 3, NOWG)                    # 24 h window vs 7 days
assert "GAME: 1 of 1 merged PRs in 24 h were game (100%) \u00b7 7d: 25%" in l and "ALARM" not in l, l
assert N.game_line([pr(S, 24 * 8)], NOWG) == "GAME: 0 of 0 merged PRs in 24 h were game (-) \u00b7 7d: -"   # nothing merged: no alarm
# in the night report: the line is there; ALARM sends ONE owner message, never a second one the same day
N.STATE = tmp / "nightly.game.json"
sent = []; owner_push.send = lambda text, silent=False, **k: sent.append(text) or 1
told = []
txt = N.night_report_if_due(told.append, lambda s: None, hour=23, now=NOWG, data=lambda: (iss, [], set()), prs=lambda now: [pr(G)] * 3 + [pr(S)] * 7)
assert "GAME: 3 of 10" in txt and txt.rstrip().count("ALARM") >= 1 and len(sent) == 1 and "GAME: 3 of 10" in sent[0], (txt, sent)
N.save_state({**N.load_state(), "parked_day": None})                   # same day again (a reload): still one message
N.night_report_if_due(told.append, lambda s: None, hour=23, now=NOWG + 60, data=lambda: (iss, [], set()), prs=lambda now: [pr(G)] * 3 + [pr(S)] * 7)
assert len(sent) == 1, sent
N.STATE = tmp / "nightly.game2.json"; sent.clear()
txt = N.night_report_if_due(told.append, lambda s: None, hour=23, now=NOWG, data=lambda: (iss, [], set()), prs=lambda now: [pr(G)] * 6 + [pr(S)] * 4)
assert "GAME: 6 of 10" in txt and "ALARM no reason" in txt and not any("GAME" in x for x in sent), (txt, sent)
txt = N.night_report_if_due(told.append, lambda s: None, hour=23, now=NOWG + 86400, data=lambda: (iss, [], set()), prs=lambda now: None)   # GitHub unreadable: no GAME line, nothing sent
assert "GAME:" not in txt and sent == []
print("nightly #849 GAME line OK")

# ---- #289: the retro runs as a nightly CLOUD scheduled task (it opens 'Daily retro <date>' itself); the PC writes only the handoffs ----
N.STATE = tmp / "nightly.cloud.json"
N.LAUNCH = lambda *a, **kw: {"ok": True}   # #525: never a real cloud start here
fc = N.RUN = FakeClaude(OUT)
BODY = ("Nightly retro (cloud scheduled task, #289)\n\nRETRO: cap the core lane at 2 | EVIDENCE: 14:02 #166 waited\n"
        "HANDOFF-INSPECTOR:\nWatch #210.\nHANDOFF-ORCHESTRATOR:\nStart with #166.\n\n---\n_Generated by Claude Code_")
class CloudGH(FakeGH):
    def __init__(self, issues): super().__init__(); self.issues = issues
    def __call__(self, argv, **kw):
        if argv[1:3] == ["issue", "list"]: self.calls.append(argv[1:]); return 0, json.dumps(self.issues)
        return super().__call__(argv, **kw)
told, logs = [], []
Path(R.CFG["inspector_handoff"]).write_text("# Inspector\n\n## UPDATE\nyesterday\n", encoding="utf-8")
g = N.GH = CloudGH([])
assert N.retro_if_due(told.append, logs.append, hour=23, now=now, where="cloud") is False          # not there yet: nothing, no local claude
assert fc.calls == [] and told == []
g = N.GH = CloudGH([{"number": 310, "title": "Daily retro 2026-11-26", "body": BODY, "url": "https://github.com/x/y/issues/310"}])
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + 30, where="cloud") is False      # checked at most every RELAY_MIN
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + N.RELAY_MIN * 60, where="cloud") is True
assert fc.calls == [] and not [c for c in g.calls if c[:2] == ["issue", "create"]]                  # the cloud task made the issue
assert "## UPDATE\nWatch #210." in Path(R.CFG["inspector_handoff"]).read_text(encoding="utf-8")
assert [c for c in g.calls if c[:3] == ["api", "-X", "PUT"]], g.calls                                # orchestrator handoff PR (REST, deterministic)
assert len(told) == 1 and "NIGHTLY RETRO 2026-11-26" in told[0] and "issues/310" in told[0], told
assert N.retro_if_due(told.append, logs.append, hour=23, now=now + 3 * N.RELAY_MIN * 60, where="cloud") is False and len(told) == 1   # once a day
# no cloud retro by MISSING_H hours after retro_hour -> one note to the orchestrator that day
N.STATE = tmp / "nightly.cloud2.json"; N.GH = CloudGH([])
late = now                                                                                          # 23:05 = retro_hour 21 + MISSING_H
N.retro_if_due(told.append, logs.append, hour=23 - N.MISSING_H, now=late, where="cloud")
assert len(told) == 2 and "no 'Daily retro 2026-11-26'" in told[1] and "cloud-tasks.md" in told[1], told
N.retro_if_due(told.append, logs.append, hour=23 - N.MISSING_H, now=late + N.RELAY_MIN * 60, where="cloud"); assert len(told) == 2
import tomllib as _toml
assert _toml.loads((R.HERE / "config.toml").read_text(encoding="utf-8")).get("retro_where") == "cloud"
print("ok #289 cloud retro relay")

# ---- #525: no 'Daily retro <date>' 2 h after retro_hour -> the watchdog starts the retro prompt itself (a cloud job), once a day,
# until a trigger-made retro issue is seen. retro_hour 23 + 2 h = 01:00 the next day (the date is still the retro day) ----
N.STATE = tmp / "nightly.525.json"; N.GH = CloudGH([]); told = []; starts = []
N.LAUNCH = lambda n, task, cwd, name=None, model=None, desk=False: starts.append({"task": task, "name": name, "desk": desk}) or {"ok": True}
d26 = lambda h, m=5: time.mktime((2026, 11, 26, h, m, 0, 0, 0, -1))
N.retro_if_due(told.append, logs.append, hour=23, now=d26(23), where="cloud"); assert starts == [] and told == []
N.retro_if_due(told.append, logs.append, hour=23, now=d26(24, 30), where="cloud"); assert starts == []      # 00:35: < 2 h
N.retro_if_due(told.append, logs.append, hour=23, now=d26(25), where="cloud")                               # 01:05 on the 27th
assert len(starts) == 1 and starts[0]["name"] == "cloud-retro" and starts[0]["desk"] is True, starts
assert "Nightly retro" in starts[0]["task"] and "2026-11-26" in starts[0]["task"] and N.FALLBACK_MARK in starts[0]["task"]
assert len(told) == 1 and "no 'Daily retro 2026-11-26'" in told[0], told                                   # the note fires too now
N.retro_if_due(told.append, logs.append, hour=23, now=d26(26), where="cloud"); assert len(starts) == 1     # once a day
# the fallback's own issue (marker) is used for the handoffs but does not prove the trigger
FBODY = N.FALLBACK_MARK + "\n" + BODY
N.GH = CloudGH([{"number": 311, "title": "Daily retro 2026-11-26", "body": FBODY, "url": "u311"}])
assert N.retro_if_due(told.append, logs.append, hour=23, now=d26(26, 30), where="cloud") is True and not N.load_state().get("proven")
N.GH = CloudGH([])
N.retro_if_due(told.append, logs.append, hour=23, now=d26(49), where="cloud"); assert len(starts) == 2      # next night: again
N.GH = CloudGH([{"number": 312, "title": "Daily retro 2026-11-28", "body": BODY, "url": "u312"}])
N.retro_if_due(told.append, logs.append, hour=23, now=d26(71), where="cloud"); assert N.load_state().get("proven") is True
N.GH = CloudGH([])
N.retro_if_due(told.append, logs.append, hour=23, now=d26(97), where="cloud"); assert len(starts) == 2      # proven: off for good
print("ok #525 cloud retro fallback")

# ---- #641: once a day the watchdog archives yesterday's play events (tools/playlog.py day <yesterday>) on this PC ----
N.STATE = tmp / "nightly.641.json"; runs = []; logs = []
d27 = lambda h, m=5: time.mktime((2026, 11, 27, h, m, 0, 0, 0, -1))
rc_next = [1]
fake_run = lambda argv: runs.append(argv) or rc_next[0]
assert N.playlog_if_due(logs.append, now=d27(8), run=fake_run) == 1                       # network down: failed
assert runs[0][-2:] == ["day", "2026-11-26"] and runs[0][1].endswith("playlog.py"), runs
assert N.playlog_if_due(logs.append, now=d27(8, 30), run=fake_run) is None and len(runs) == 1   # retry at most once an hour
rc_next[0] = 0
assert N.playlog_if_due(logs.append, now=d27(9, 10), run=fake_run) == 0 and len(runs) == 2      # archived
assert N.playlog_if_due(logs.append, now=d27(23), run=fake_run) is None and len(runs) == 2      # once a day
assert N.playlog_if_due(logs.append, now=d27(24 + 2), run=fake_run) == 0 and runs[-1][-1] == "2026-11-27"   # next day: yesterday
assert any("archived" in l for l in logs), logs
print("ok #641 nightly playlog archive")

# #994: the night report carries the day's voice counts (made / missing / bad)
_t = "12 of 8500 kid sentences have no recording yet · voice 2026-11-28: made 400 · missing 12 · bad 3"
assert N.voice_line(lambda: {"n": 12, "text": _t}) == "Voice recordings: " + _t
assert N.voice_line(lambda: None) == "" and N.voice_line(lambda: {"n": 1, "text": "1 of 2 kid sentences have no recording yet"}) == ""
def _boom(): raise RuntimeError("x")
assert N.voice_line(_boom) == ""

# ---- #1910: the daily merged list names every merge ----
_m = [{"ts": NOWG - 3600, "number": 12, "title": "Auto merged one", "files": []}, {"ts": NOWG - 100, "number": 13, "title": "Second", "files": []}, {"ts": NOWG - 90000, "number": 9, "title": "Old", "files": []}]
_l = N.merged_list(_m, NOWG)
assert "(2)" in _l and "PR #12 Auto merged one" in _l and "PR #13 Second" in _l and "#9" not in _l, _l
assert N.merged_list([], NOWG) == "MERGED in 24 h: none"
assert "PR #13 Second" in N.night_report_if_due([].append, lambda s: None, hour=23, now=NOWG + 86400 * 3, data=lambda: (iss, [], set()), prs=lambda now: [dict(_m[1], ts=NOWG + 86400 * 3 - 50)])
# #2126 the dot summary runs once per day from the nightly cycle
N.STATE = tmp / "nightly.dot.json"; _dot.clear(); _nd = time.mktime((2026, 12, 5, 23, 0, 0, 0, 0, -1))
assert N.dot_summary_once(_nd, logs.append) == "Dot ops 2026-12-05" and _dot == ["2026-12-05"], _dot
assert N.dot_summary_once(_nd + 60, logs.append) == "" and len(_dot) == 1, "same day: not again"
assert N.dot_summary_once(_nd + 86400, logs.append) and len(_dot) == 2, "next day: once more"
N.STATE = tmp / "nightly.dot2.json"; _dot.clear(); N.RUN = FakeClaude("x", rc=1); N.run_once(told.append, logs.append, _nd); assert len(_dot) == 1, "run_once calls it, even when the retro fails"
# #2126 cloud mode (the live setting): retro_if_due still sends the dot summary once per day, from retro_hour on
N.STATE = tmp / "nightly.dot3.json"; _dot.clear(); _pre = N.LAUNCH; N.LAUNCH = lambda *a, **k: {"ok": False}
N.retro_if_due(told.append, logs.append, hour=23, now=_nd - 3600, where="cloud"); assert not _dot, "before retro_hour: not yet"
N.retro_if_due(told.append, logs.append, hour=23, now=_nd, where="cloud"); assert len(_dot) == 1, "cloud mode at 23:00: ran once"
N.retro_if_due(told.append, logs.append, hour=23, now=_nd + 600, where="cloud"); assert len(_dot) == 1, "same day: not again"
N.LAUNCH = _pre
# #2483: at most one open retro issue; the last day's recommendations as filed / merged / none; adoption share in the nightly line
class RetroGH(FakeGH):
    def __init__(self, issues): super().__init__(); self.issues = issues
    def __call__(self, argv, **kw):
        if argv[1:3] == ["issue", "list"]: self.calls.append(argv[1:]); return 0, json.dumps(self.issues)
        return super().__call__(argv, **kw)
_ri = [{"number": 5, "title": "Daily retro 2026-12-03"}, {"number": 6, "title": "Daily retro 2026-12-04"}, {"number": 7, "title": "Daily retro 2026-12-05"}, {"number": 8, "title": "Other thing"}]
g = N.GH = RetroGH(_ri); N.close_old_retros("Daily retro 2026-12-05", logs.append)
_closed = [c[2] for c in g.calls if c[:2] == ["issue", "close"]]
assert _closed == ["5", "6"], _closed                                                        # only the older retro issues; the kept one and other issues stay open
_kept, _cov = N.drop_covered([("cap the core lane at two", "e"), ("rerun flaky reading suite alone", "e"), ("add a new owner dashboard", "e")],
    [{"number": 20, "title": "Cap the core lane at two", "state": "OPEN"}, {"number": 21, "title": "Rerun flaky reading suite alone", "state": "CLOSED"}, {"number": 22, "title": "Unrelated", "state": "OPEN"}])
assert [p for p, _ in _kept] == ["add a new owner dashboard"] and [s for _, s in _cov] == ["filed #20", "merged #21"], (_kept, _cov)
# #3762: the 'Yesterday's recommendations' comment and the adoption line are gone
assert not any(hasattr(N, n) for n in ("adoption", "adoption_line", "adoption_now", "adoption_comment")), "adoption code removed"
assert "Yesterday's recommendations" not in open(N.__file__).read() and "RETRO-ADOPTION" not in open(N.__file__).read()
print("ok #2483 retro")
print("ok #1910 merged list")

# #3068: models_line_now keeps the findings it sent in models_seen.json: written once, a broken file counts as empty
import stats as _S
_t = time.time() - 600
def _ev(n, e, dt, **x): return {"ts": _t + dt, "issue": n, "lane": "core", "event": e, **x}
_evs = [x for n in (1, 2, 3) for x in (_ev(n, "start", 0, model="opus", effort="high"), _ev(n, "fix_done", 10), _ev(n, "fix_done", 20), _ev(n, "merged", 30))]
(R.RUNS / "stats.jsonl").write_text("\n".join(json.dumps(x) for x in _evs) + "\n")
_f = R.RUNS / "models_seen.json"
_f.write_text("{not json")
_l1 = N.models_line_now(time.time())
assert "inbox: change one row" in _l1 and "opus/high 3 hits" in _l1, _l1
assert json.loads(_f.read_text()) == ["opus/high"]                      # broken file = empty; finding recorded
_l2 = N.models_line_now(time.time())
assert "already sent to inbox: opus/high" in _l2 and "inbox: change" not in _l2, _l2     # second night: not repeated
print("ok #3068 models seen file")
