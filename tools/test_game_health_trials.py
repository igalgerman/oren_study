#!/usr/bin/env python3
# CI test (#1082): on/off trials of game changes. Fixture sessions only, no network, no play data. Run: python3 tools/test_game_health_trials.py
# The registry (one switch per trial, one at a time, fixed length, measures named up front), the arm rule, the private comparison,
# the closed conclusion (the only thing that reaches GitHub: no numbers), and the same arm rule in the game (oren2/trials.js).
import json, re, sys, tempfile
from datetime import date, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health_trials as GT, game_health_file as GF

T = {"id": "story-gate", "issue": 1075, "start": "2026-12-10", "days": 14, "missions": ["story-"], "measures": ["first_ok_rate", "idle_per_q"], "change": "x"}
def reg(*t): return {"trials": list(t)}
def row(day, ok, wrong, q, idle=0, sid=None, mis="story-3"):
    """A per-mission rollup row (kd 'mis') of fixture counts: `ok` of `ok+wrong` first answers right."""
    return {"sid": sid or f"{day}-{ok}-{wrong}-{idle}", "day": day, "kd": "mis", "id": mis, "q": q, "first_n": ok + wrong, "first_ok": ok, "wrong": 0, "idle": idle}
def d(n): return (date(2026, 12, 10) + timedelta(days=n)).isoformat()

def test_committed_registry_is_valid():
    p = ROOT / "oren2" / "trials.json"   # game-tree-ok: checked with is_file() below
    if not p.is_file(): return   # game-tree-optional (an infra-only checkout)
    r = json.loads(p.read_text(encoding="utf-8"))
    assert GT.validate(r) == [], GT.validate(r)

def test_registry_rules():
    assert GT.validate(reg(T)) == []
    bad = {"unknown key": {**T, "extra": 1}, "odd length": {**T, "days": 13}, "too long": {**T, "days": 62}, "no measures": {**T, "measures": []},
           "unknown measure": {**T, "measures": ["feelings"]}, "bad start": {**T, "start": "next week"}, "bad id": {**T, "id": "Story Gate!"}, "bad issue": {**T, "issue": "x"},
           "no missions": {**T, "missions": []}, "bad mission prefix": {**T, "missions": ["Story *"]}, "missions not a list": {**T, "missions": "story-"},
           "dropped measure": {**T, "measures": ["help_per_q"]}, "missing missions": {k: v for k, v in T.items() if k != "missions"}}
    for why, t in bad.items(): assert GT.validate(reg(t)), why
    assert GT.validate({"trials": "x"}) and GT.validate([]) and GT.validate({})

def test_one_trial_at_a_time():
    two = {**T, "id": "other", "start": d(13)}          # starts on the last day of the first window
    assert any("overlap" in p for p in GT.validate(reg(T, two)))
    ok = {**T, "id": "other", "start": d(14)}           # starts the day after it ends
    assert GT.validate(reg(T, ok)) == []
    assert any("duplicate" in p for p in GT.validate(reg(T, {**T, "start": d(30)})))

def test_arm_rule():
    assert GT.arm(T, d(-1)) is None and GT.arm(T, d(14)) is None
    assert [GT.arm(T, d(n)) for n in range(4)] == ["on", "off", "on", "off"]
    assert GT.arm(T, d(13)) == "off" and GT.arm(T, "garbage") is None
    on = sum(1 for n in range(14) if GT.arm(T, d(n)) == "on"); assert on == 7   # equal days, and every weekday once in each arm

def test_compare_keep_remove_unclear():
    def rows(on, off, n=6):
        return [row(d(2 * i), *on, sid=f"a{i}") for i in range(n)] + [row(d(2 * i + 1), *off, sid=f"b{i}") for i in range(n)]
    now = d(15)
    better = GT.compare(T, rows((9, 1, 10, 0), (6, 4, 10, 2)), now)
    assert better["verdict"] == "keep" and better["n_on"] == 6 and better["n_off"] == 6
    worse = GT.compare(T, rows((6, 4, 10, 2), (9, 1, 10, 0)), now)
    assert worse["verdict"] == "remove"
    same = GT.compare(T, rows((8, 2, 10, 1), (8, 2, 10, 1)), now)
    assert same["verdict"] == "unclear"
    mixed = GT.compare(T, rows((9, 1, 10, 4), (6, 4, 10, 0)), now)   # better answers, more idling
    assert mixed["verdict"] == "unclear"
    few = GT.compare(T, rows((9, 1, 10, 0), (6, 4, 10, 2), n=2), now)
    assert few["verdict"] == "unclear" and few["n_on"] == 2
    assert GT.compare(T, rows((9, 1, 10, 0), (6, 4, 10, 2)), d(5)) is None   # still running: no verdict yet

def test_only_the_trial_missions_move_the_verdict():
    """Other missions on the same days (a different mix each day, much bigger than the stories) never change the verdict or the session counts."""
    story = [row(d(2 * i), 9, 1, 10, sid=f"a{i}") for i in range(6)] + [row(d(2 * i + 1), 6, 4, 10, 2, sid=f"b{i}") for i in range(6)]
    base = GT.compare(T, story, d(15))
    noise = [row(d(2 * i), 2, 48, 50, 30, sid=f"a{i}", mis="math-1") for i in range(6)] + \
            [row(d(2 * i + 1), 50, 0, 50, 0, sid=f"b{i}", mis="arcade-run") for i in range(6)] + \
            [row(d(2 * i), 0, 9, 9, 9, sid=f"x{i}", mis="read-2") for i in range(6)]       # other sessions with no story at all
    mixed = GT.compare(T, story + noise, d(15))
    assert base["verdict"] == "keep" and mixed == base, (base, mixed)
    # the same noise alone (no story played) is no result
    alone = GT.compare(T, noise, d(15)); assert alone["n_on"] == 0 and alone["n_off"] == 0 and alone["verdict"] == "unclear"
    # screen rows of a story screen are not mission rows
    assert not GT.touches(T, {"kd": "scr", "id": "story-3"}) and GT.touches(T, {"kd": "mis", "id": "story-12"}) and not GT.touches(T, {"kd": "mis", "id": "x-story-1"})

def test_the_day_is_the_israel_day():
    """A row's arm comes from its ts in Israel time (the game's clock), not from the machine that ran the analyzer."""
    import calendar
    ts = calendar.timegm((2026, 12, 10, 22, 30, 0)) * 1000   # 22:30 UTC = 00:30 on 11 Dec in Israel (UTC+2)
    assert GT.day_il({"ts": ts, "day": d(0)}) == d(1) and GT.arm(T, GT.day_il({"ts": ts})) == "off"
    assert GT.day_il({"day": d(0)}) == d(0)

def test_compare_only_counts_the_window_and_sessions_with_questions():
    r = [row(d(-3), 1, 9, 10), row(d(20), 1, 9, 10), row(d(0), 0, 0, 0)]
    c = GT.compare(T, r, d(15)); assert c["n_on"] == 0 and c["n_off"] == 0

def test_run_is_private_idempotent_and_files_only_ids():
    with tempfile.TemporaryDirectory() as h:
        folder = Path(h) / "game_health"; folder.mkdir()
        rows = [row(d(2 * i), 9, 1, 10, sid=f"a{i}") for i in range(6)] + [row(d(2 * i + 1), 6, 4, 10, 2, sid=f"b{i}") for i in range(6)]
        (folder / "rollup.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        out = GT.run(h, reg(T), d(15)); assert out["concluded"] == ["story-gate"]
        again = GT.run(h, reg(T), d(16)); assert again["concluded"] == []
        conc = json.loads((folder / "trial_conclusions.json").read_text(encoding="utf-8"))
        assert conc == [{"trial": "story-gate", "verdict": "keep"}], conc
        assert not any(c.isdigit() for v in conc[0].values() for c in v)
        priv = json.loads((folder / "trials.json").read_text(encoding="utf-8"))   # the numbers stay here, in the private folder
        assert priv["story-gate"]["measures"]["first_ok_rate"]["on"] > priv["story-gate"]["measures"]["first_ok_rate"]["off"]
        assert GT.run(h, reg(T), d(5))["concluded"] == []

def test_filer_makes_a_task_from_ids_only():
    uni_trials = reg(T)
    out = GF.dry_run_trials([{"trial": "story-gate", "verdict": "keep"}, {"trial": "story-gate", "verdict": "remove"}, {"trial": "story-gate", "verdict": "unclear"}], uni_trials)
    assert len(out["issues"]) == 3 and out["dropped"] == []
    for it in out["issues"]:
        text = it["title"] + it["body"]
        assert "story-gate" in text and "## Acceptance" in text and "#1075" in text
        assert not re.search(r"\d+(\.\d+)?\s*%|\d{2,}", text.replace("1075", "")), text   # no numbers, percentages, minutes
    assert "needs-triage" in out["issues"][2]["labels"]
    bad = GF.dry_run_trials([{"trial": "nope", "verdict": "keep"}, {"trial": "story-gate", "verdict": "great"}, {"trial": "story-gate", "verdict": "keep", "n": 5},
                             {"trial": "story-gate"}, "x"], uni_trials)
    assert bad["issues"] == [] and len(bad["dropped"]) == 5

def test_cli_flags():
    assert GT.main(["--bogus"]) == 2
    assert GT.main(["--check"]) == 0

def test_the_game_uses_the_same_rule():
    js = (ROOT / "oren2" / "trials.js")   # game-tree-ok: checked with is_file() below
    if not js.is_file(): return
    src = js.read_text(encoding="utf-8") + (ROOT / "oren2" / "talents.js").read_text(encoding="utf-8")   # game-tree-ok: only after trials.js is there
    assert "TAL_trial('story-gate')" in src, "the story gate must ask the trial switch"
    assert re.search(r"TRIALS\*/\[\]", js.read_text(encoding="utf-8")), "trials.js must keep the build token the registry is injected at"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health trials")
