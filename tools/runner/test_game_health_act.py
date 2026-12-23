#!/usr/bin/env python3
# CI test (#1069, build issue G11): the red alarm, the healing ladder and the filer wiring of game health, on FAKES (no network, no gh, no play data).
# One alarm per red, the ladder (act once, look again, retry after an hour, stop), the caps (3 new issues a day, 3 confusion issues a week),
# the A actions, the "never" list as a static check. Run: python3 tools/runner/test_game_health_act.py
import os
os.environ["OREN_TEST"] = "1"
import ast, json, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #4213: the reopen marker goes to a throwaway stats.jsonl
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_health_act as GA, health_act

T0 = 1_800_000_000
UNI = {"screens": ["sHome", "sQuiz"], "missions": [{"id": "m1", "gate": "always"}, {"id": "m2", "gate": "always"}, {"id": "m3", "gate": "always"}, {"id": "m4", "gate": "always"}], "items": [], "worlds": []}

class Fakes:
    def __init__(self, ok=True): self.alarms, self.filed, self.acts, self.ok = [], [], [], ok
    def alarm(self, rule, subject, text, **kw): self.alarms.append((rule, subject, text))
    def filer(self, c): self.filed.append(c); return ("created", len(self.filed))
    def action(self, name):
        def fn(env): self.acts.append((name, env["now"])); return self.ok, f"{name} ran"
        return fn

def red(id, area=None, kind=None): return {k: v for k, v in {"id": id, "area": area, "kind": kind}.items() if v}

def step(st, reds, now, f, actions=None, since=None):
    GA.ladder(st, reds, now, actions or {}, f.filer, f.alarm, since=since or {}, env={"now": now}, log=lambda *a: None)

def test_a_red_with_an_a_action_runs_it_once_and_waits_quietly():
    f, st = Fakes(), {}; acts = {"S5": f.action("rerun-screens")}
    step(st, [red("S5", "sQuiz", "broken")], T0, f, acts)
    assert f.acts == [("rerun-screens", T0)] and f.alarms == [] and f.filed == []
    step(st, [red("S5", "sQuiz", "broken")], T0 + 60, f, acts); assert len(f.acts) == 1, "one auto-fix per rule per hour"
    step(st, [red("S5", "sQuiz", "broken")], T0 + 300, f, acts); assert f.alarms == [] and f.filed == []   # verify_at not yet reached

def test_green_after_the_action_is_done_and_counted():
    f, st = Fakes(), {}; acts = {"S5": f.action("rerun-screens")}
    step(st, [red("S5", "sQuiz", "broken")], T0, f, acts); step(st, [], T0 + 700, f, acts)
    assert st["ladder"] == {} and st["fixed"][-1]["id"] == "S5" and f.alarms == [] and f.filed == []

def test_failed_twice_stops_alarms_once_and_files_the_neutral_issue():
    f, st = Fakes(ok=True), {}; acts = {"S5": f.action("rerun-screens")}
    r = [red("S5", "sQuiz", "broken")]
    step(st, r, T0, f, acts)                         # try 1
    step(st, r, T0 + 700, f, acts)                   # looked again: still red -> retry_wait
    step(st, r, T0 + 3500, f, acts); assert len(f.acts) == 1
    step(st, r, T0 + 3700, f, acts); assert len(f.acts) == 2 and f.alarms == [], "one retry after an hour"
    step(st, r, T0 + 3700 + 700, f, acts)            # still red after the retry -> failed twice
    assert len(f.alarms) == 1 and "S5" in f.alarms[0][2] and "sQuiz" in f.alarms[0][2] and "twice" in f.alarms[0][2]
    assert [c["check"] for c in f.filed] == ["S5"] and f.filed[0]["kind"] == "broken" and f.filed[0]["area_id"] == "sQuiz"
    for i in range(5): step(st, r, T0 + 5000 + i * 600, f, acts)
    assert len(f.alarms) == 1 and len(f.acts) == 2 and len(f.filed) == 1, "stopped: no more tries, no second alarm, no second issue"
    step(st, r, T0 + 5000 + 25 * 3600, f, acts); assert len(f.alarms) == 1, "silent unless it goes green and red again"
    step(st, [], T0 + 25 * 3600 + 7000, f, acts); step(st, r, T0 + 25 * 3600 + 8000, f, acts)
    assert len(f.acts) == 3, "green and red again is a new episode"

def test_a_red_without_an_a_action_files_one_issue_and_no_alarm():
    f, st = Fakes(), {}
    r = [red("E1", "sHome", "error")]
    for i in range(4): step(st, r, T0 + i * 300, f, since={"E1|sHome": "2026-W49"})
    assert len(f.filed) == 1 and f.filed[0] == {"check": "E1", "area_id": "sHome", "kind": "error", "since": "2026-W49"} and f.alarms == []

def test_a_red_that_cannot_be_filed_tells_the_owner_once():
    f, st = Fakes(), {}
    boom = lambda c: (_ for _ in ()).throw(RuntimeError("gh down"))
    r = [red("E1", "sHome", "error")]
    GA.ladder(st, r, T0, {}, boom, f.alarm, since={}, env={"now": T0}, log=lambda *a: None)
    GA.ladder(st, r, T0 + 600, {}, boom, f.alarm, since={}, env={"now": T0 + 600}, log=lambda *a: None)
    assert len(f.alarms) == 1 and "E1" in f.alarms[0][2] and "could not be filed" in f.alarms[0][2]

def test_a_red_with_no_area_has_no_e_path_and_alarms_once():
    f, st = Fakes(), {}
    for i in range(3): step(st, [red("E1")], T0 + i * 600, f)
    assert f.filed == [] and len(f.alarms) == 1 and "E1" in f.alarms[0][2]

def test_cap_three_new_issues_a_day_the_rest_wait():
    f, st = Fakes(), {}
    r = [red("E4", a, "image") for a in ("sHome", "sQuiz")] + [red("E3", "sHome", "voice")] + [red("N4", "m1", "hard")]
    step(st, r, T0, f)
    assert len(f.filed) == 3 and f.alarms == [], "the fourth waits on the weekly page, no alarm"
    step(st, r, T0 + 3600, f); assert len(f.filed) == 3
    step(st, r, T0 + 25 * 3600, f); assert len(f.filed) == 4, "the day passed: the waiting one is filed"

def test_cap_three_confusion_issues_a_week():
    f, st = Fakes(), {}
    r = [red("K1", m, "quit") for m in ("m1", "m2", "m3", "m4")]
    step(st, r, T0, f); assert len(f.filed) == 3
    step(st, r, T0 + 2 * 86400, f); step(st, r, T0 + 4 * 86400, f); assert len(f.filed) == 3, "3 a week even when the day cap is free"
    step(st, r, T0 + 8 * 86400, f); assert len(f.filed) == 4

def test_a_duplicate_does_not_use_the_cap():
    f, st = Fakes(), {}
    f.filer = lambda c: (f.filed.append(c), ("commented", 7))[1]
    step(st, [red("E4", a, "image") for a in ("sHome", "sQuiz")] + [red("E3", "sHome", "voice")] + [red("N4", "m1", "hard")], T0, f)
    assert len(f.filed) == 4, "an issue that already exists is a comment, not a new issue"

class FakeF:
    """game_health_file on a fake: load_universe + file_all with a fixed tools/file.py result (rc, stderr)."""
    def __init__(self, rc, err=""): self.rc, self.err = rc, err
    def load_universe(self): return UNI
    def file_all(self, conc, uni, dry=True): return {"issues": [{"title": "t"}], "filed": [{"title": "t", "rc": self.rc, "out": "", "err": self.err}]}

def _filer(rc, err):
    calls = []; real = sys.modules.get("game_health_file"); sys.modules["game_health_file"] = FakeF(rc, err)
    try: filer = GA.default_filer(gh=lambda path, method="GET", fields=None: calls.append((path, method, fields)) or {})
    finally:
        if real is not None: sys.modules["game_health_file"] = real
        else: sys.modules.pop("game_health_file", None)
    return filer, calls

def test_a_duplicate_open_gets_one_comment_closed_is_reopened_else_error():
    c = {"check": "E4", "area_id": "sHome", "kind": "image", "since": "2026-W49"}
    filer, calls = _filer(2, "duplicate of #41 (OPEN) in o/game: comment there instead")
    assert filer(c) == ("commented", 41) and calls == [("repos/o/game/issues/41/comments", "POST", {"body": "Game health (#1069): E4 red again on sHome."})], calls
    filer, calls = _filer(2, "duplicate of #12 (CLOSED) in o/game: comment there instead")
    assert filer(c) == ("reopened", 12) and calls[0] == ("repos/o/game/issues/12", "PATCH", {"state": "open"}) and calls[2][0] == "repos/o/game/issues/12/comments", calls
    assert (12, "reopen") in [(e["issue"], e["event"]) for e in GA.stats.read_events()], "#4213: the filer's reopen is marked for health Q5"
    assert any(c_[0] == "repos/o/game/issues/12/labels" and "ready-for-agent" in c_[2]["labels"] for c_ in calls), "#2028: the reopen puts it back in the flow"
    assert not any(ch.isdigit() for ch in calls[2][2]["body"].replace("#1069", "").replace("E4", "")), "ids only"
    for err in ("usage: file.py [-h] ...\nfile.py: error: the following arguments are required: --title", "--round KIND [--min N] is only for `question`", ""):
        filer, calls = _filer(2, err)
        try: filer(c); raise AssertionError("rc 2 without a duplicate line is an error")
        except RuntimeError: pass
        assert calls == [], "nothing is written on a usage error"
    filer, _ = _filer(0, ""); assert filer(c) == ("created", None)
    # through the ladder: one comment per red episode, a usage error reaches the owner as 'could not be filed', a reopen uses the cap
    f, st = Fakes(), {}
    filer, calls = _filer(2, "duplicate of #41 (OPEN) in o/game: x")
    for i in range(3): GA.ladder(st, [red("E4", "sHome", "image")], T0 + i * 600, {}, filer, f.alarm, env={"now": T0}, log=lambda *a: None)
    assert len(calls) == 1 and f.alarms == [] and st["issues_new"] == [], "one comment per episode, no cap, no alarm"
    GA.ladder(st, [], T0 + 2000, {}, filer, f.alarm, env={}, log=lambda *a: None)
    GA.ladder(st, [red("E4", "sHome", "image")], T0 + 3000, {}, filer, f.alarm, env={}, log=lambda *a: None)
    assert len(calls) == 2, "green and red again is a new episode: one more comment"
    f, st = Fakes(), {}
    filer, calls = _filer(2, "file.py: error: argument kind: invalid choice")
    GA.ladder(st, [red("E4", "sHome", "image")], T0, {}, filer, f.alarm, env={}, log=lambda *a: None)
    assert len(f.alarms) == 1 and "could not be filed" in f.alarms[0][2] and calls == []
    f, st = Fakes(), {}
    filer, calls = _filer(2, "duplicate of #12 (CLOSED) in o/game: x")
    GA.ladder(st, [red("E4", "sHome", "image")], T0, {}, filer, f.alarm, env={}, log=lambda *a: None)
    assert len(st["issues_new"]) == 1 and f.alarms == [], "a reopen counts like a new issue (as #1068)"

def test_mirrors_twins_and_shown_only_checks_never_act():
    f, st = Fakes(), {}
    step(st, [red("S1"), red("S2"), red("N2"), red("E5"), red("C3", "sQuiz", "broken")], T0, f, {"S1": f.action("x")})
    assert f.filed == [] and f.alarms == [] and f.acts == [], "#1068 owns S1/S2/N2; C3 is filed under S5; E5 is shown only"

def test_the_alarm_text_has_ids_only():
    f, st = Fakes(), {}
    step(st, [red("E1")], T0, f)
    t = f.alarms[0][2]; assert f.alarms[0][0] == "HEALTH" and f.alarms[0][1].startswith("game:") and not any(ch.isdigit() for ch in t.replace("E1", "")), t

# ---------- #3757: an earlier game-health issue for the same check and area, however old; a closed one is judged on play since it closed ----------
import game_health as GH
import datetime
CLOSE_MS = int(datetime.datetime(2027, 1, 10, tzinfo=datetime.timezone.utc).timestamp() * 1000)      # the earlier issue's closed_at
def mrows(area, visits, left, ts_ms):   # one rollup row per visit batch of a mission (made-up numbers)
    return {"id": area, "kd": "mis", "ts": ts_ms, "n": visits, "done": visits - left, "skip": 0, "left": left}
def roll_for(since_visits, since_left):
    old = [mrows(f"m{i}", 20, 1, CLOSE_MS - 86400_000) for i in range(1, 4)] + [mrows("m4", 20, 15, CLOSE_MS - 86400_000)]    # before the fix: m4 bad
    new = [mrows("m4", since_visits, since_left, CLOSE_MS + 86400_000)] if since_visits else []
    return old + new
class FakeGh:
    def __init__(self, issues): self.issues, self.calls = issues, []
    def __call__(self, path, method="GET", fields=None):
        self.calls.append((method, path))
        if method == "GET":
            page = int(path.rsplit("page=", 1)[1]); return self.issues[(page - 1) * 100: page * 100]
        return {}
def old_issue(n, state="closed", title="Game health: K1 m4: make mission m4 easier"):
    return {"number": n, "title": title, "state": state, "closed_at": "2027-01-10T00:00:00Z" if state == "closed" else None}
def run_k1(issues, roll, now=None):
    now = now or T0; f, st, logs, gh = Fakes(), {}, [], FakeGh(issues)
    earlier = GA.default_earlier(gh, "o/r", roll, now * 1000)
    GA.ladder(st, [red("K1", "m4", "quit")], now, {}, f.filer, f.alarm, env={"now": now}, log=lambda *a: logs.append(a), earlier=earlier)
    return f, st, logs, gh
def test_3757_closed_and_no_play_since_files_nothing_and_logs_once():
    f, st, logs, gh = run_k1([old_issue(2686)], roll_for(0, 0), now=CLOSE_MS // 1000 + 3 * 86400)
    assert f.filed == [] and not [c for c in gh.calls if c[0] != "GET"], "nothing filed, nothing reopened"
    assert len(logs) == 1 and "2686" in logs[0][2] and "nothing filed" in logs[0][2], logs
def test_3757_closed_and_too_little_play_since_files_nothing():
    f, st, logs, gh = run_k1([old_issue(2686)], roll_for(3, 3), now=CLOSE_MS // 1000 + 3 * 86400)   # 3 visits < the minimum of 10
    assert f.filed == [] and not [c for c in gh.calls if c[0] != "GET"] and "few" in logs[0][2]
def test_3757_closed_enough_play_and_still_red_reopens_that_issue_no_new_one():
    f, st, logs, gh = run_k1([old_issue(2686)], roll_for(20, 16), now=CLOSE_MS // 1000 + 3 * 86400)
    writes = [c for c in gh.calls if c[0] != "GET"]
    assert f.filed == [] and ("PATCH", "repos/o/r/issues/2686") in writes and any(p.endswith("/2686/comments") for _, p in writes), writes
    assert st["issues_new"], "a reopen counts like a new issue"
def test_3757_enough_play_and_no_longer_red_files_nothing():
    f, st, logs, gh = run_k1([old_issue(2686)], roll_for(20, 1), now=CLOSE_MS // 1000 + 3 * 86400)
    assert f.filed == [] and not [c for c in gh.calls if c[0] != "GET"]
def test_3757_an_earlier_issue_older_than_the_last_200_is_found():
    filler = [old_issue(5000 + i, "open", f"Other issue {i}") for i in range(250)]
    f, st, logs, gh = run_k1(filler + [old_issue(2686)], roll_for(0, 0), now=CLOSE_MS // 1000 + 3 * 86400)
    assert f.filed == [] and "2686" in logs[0][2], "found on page 3"
    assert GA.find_earlier(gh, "o/r", "K1", "m4")["number"] == 2686
def test_3757_an_open_earlier_issue_gets_the_comment_not_a_new_issue():
    f, st, logs, gh = run_k1([old_issue(2686, "open")], roll_for(0, 0))
    assert f.filed == [] and [c for c in gh.calls if c[0] != "GET"] == [("POST", "repos/o/r/issues/2686/comments")]
def test_3757_no_earlier_issue_is_filed_as_today():
    f, st, logs, gh = run_k1([old_issue(7, "open", "Game health: K1 m3: other")], roll_for(0, 0))
    assert len(f.filed) == 1 and f.filed[0]["check"] == "K1" and logs == []
    f2 = Fakes(); GA.ladder({}, [red("K1", "m4", "quit")], T0, {}, f2.filer, f2.alarm, env={"now": T0}); assert len(f2.filed) == 1, "no finder at all: as today"
def test_3757_github_text_holds_ids_only():
    f, st, logs, gh = run_k1([old_issue(2686)], roll_for(20, 16), now=CLOSE_MS // 1000 + 3 * 86400)
    writes = [str(c) for c in gh.calls if c[0] != 'GET']; assert writes, 'a reopen happened'
    assert GA.again_text("K1", "m4") == "Game health (#1069): K1 red again on m4."

def test_run_reads_the_private_state_and_survives_a_broken_file():
    with tempfile.TemporaryDirectory() as h:
        d = Path(h) / "game_health"; d.mkdir()
        (d / "state.json").write_text(json.dumps({"reds": [red("E1", "sHome", "error")], "since": {"E1|sHome": "2026-W49"}}), encoding="utf-8")
        f = Fakes()
        out = GA.run(now=T0, home=h, alarm=f.alarm, filer=f.filer, actions={})
        assert out["ok"] and len(f.filed) == 1
        (d / "act.json").write_text("{nope", encoding="utf-8"); (d / "state.json").write_text("[", encoding="utf-8")
        assert GA.run(now=T0 + 600, home=h, alarm=f.alarm, filer=f.filer, actions={}) == {"ok": False, "skipped": "no state"}, "a broken file never raises"

def test_default_actions_reuse_the_1068_ones():
    a = GA.default_actions()
    assert set(a) == {"S5", "E3"} and a["E3"] is health_act.a_dispatch_deploy and a["S5"] is health_act.a_rerun_screens
    calls = []
    env = {"gh": lambda *x: calls.append(x), "now": T0, "st": {}, "repo": "o/r"}
    ok, text = health_act.a_rerun_screens(env); assert ok and "screens-nightly.yml/dispatches" in calls[0][0] and calls[0][1] == "POST"
    ok2, _ = health_act.a_rerun_screens(env); assert not ok2, "once an hour"

def test_the_never_list_static_check():
    src = (HERE / "game_health_act.py").read_text(encoding="utf-8"); tree = ast.parse(src)
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    strings = " ".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs).lower()   # code strings, not the docs that NAME the never-list
    for bad in ("--force", "push", "merge", "pkill", "killall", "taskkill", "settings.json", "permissions", "oren2/", "git commit", "checkout"):
        assert bad not in strings, f"never-list: {bad!r} in game_health_act.py"
    calls = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not calls & {"kill", "terminate", "system", "Popen", "rmtree", "unlink", "remove"}, calls

def test_it_is_wired_into_the_watchdog_step_and_never_writes_play_data():
    wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
    assert "game_health_act" in wd, "game_health_tick runs the ladder after the engine"
    import test_no_playdata_to_github as P
    assert not P.check(ROOT)

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health act")


def test_4217_reopen_keeps_triage_when_the_issue_still_needs_it():
    c = {"check": "E4", "area_id": "sHome", "kind": "hidden", "since": "2026-W49"}
    for labels, want in ((["needs-triage", "P2"], False), (["P2"], True)):
        calls = []
        def gh(path, method="GET", fields=None, labels=labels):
            calls.append((path, method, fields))
            return {"labels": [{"name": n} for n in labels]} if method == "PATCH" else {}
        GA._reopen(gh, "o/game", 5, c, True)
        got = any(c_[0].endswith("/labels") and "ready-for-agent" in c_[2]["labels"] for c_ in calls)
        assert got == want, (labels, calls)
