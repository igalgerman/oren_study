#!/usr/bin/env python3
"""#1084 the weekly owner page (tools/runner/owner_weekly.py). Fake data only, no network, no play data.
Proofs: four sections, nothing invented when a source is missing, no play numbers or words can ride along (sentinels), the push (changed / every 10 min /
failed retried / off), 10 KB cut, the watchdog step is wired, the page is private (read key) in the console tests.
Run: python3 tools/runner/test_owner_weekly.py"""
import json, os, re, sys, tempfile
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import owner_weekly as W

T0 = 1_800_000_000          # a Thursday; the week label is the ISO week in Israel
DAYS = 86400

CARD = {"project": "health", "word": "יש בעיות", "overall": "r", "counts": "8 מתוך 12 תקינים", "yellow": 1, "fixes_24h": 2,
        "reds": [{"id": "Q3", "label": "tests on main", "v": 40.5, "state": "מתקן"}, {"id": "F2", "label": "start to PR", "v": 120, "state": "צריך אותך"}]}
PAGE = {"v": 1, "ts": T0 * 1000, "week": "2026-W49", "overall": "r", "red": [{"id": "K1", "area": "sHome", "action": "filed"}],
        "sections": [{"key": "errors", "title": "שגיאות", "rows": [{"id": "E1", "label": "שגיאות בקוד", "c": "g"}, {"id": "E4", "label": "תמונות שבורות", "c": "y", "note": "sHome"}]},
                     {"key": "confusion", "title": "בלבול", "rows": [{"id": "K1", "label": "כמות נטישות", "c": "r", "note": "4137 sessions"}]}]}
SYS_ACT = {"fixed": [{"id": "Q3", "ts": T0 - 3600, "action": "rerun-tests"}, {"id": "Q3", "ts": T0 - 2 * DAYS, "action": "rerun-tests"}, {"id": "Q8", "ts": T0 - 9 * DAYS, "action": "x"}]}
GAME_ACT = {"fixed": [{"id": "E3", "ts": T0 - DAYS, "action": "dispatch-pregen"}, {"id": "G1", "ts": T0 - 100, "action": "x"}]}
LABELS = {"Q3": "tests on main", "Q8": "deploy", "G1": "site up", "F2": "start to PR"}

# ---- the four sections ----
p = W.build(CARD, PAGE, SYS_ACT, GAME_ACT, T0, labels=LABELS)
assert set(p) == {"v", "week", "system", "game", "play", "fixed"}, set(p)
assert re.fullmatch(r"\d{4}-W\d{2}", p["week"]), p["week"]
s = p["system"]
assert s["word"] == "יש בעיות" and s["overall"] == "r" and s["counts"] == "8 מתוך 12 תקינים", s
assert [r["id"] for r in s["reds"]] == ["Q3", "F2"] and s["reds"][0]["state"] == "מתקן" and s["reds"][0]["label"] == "tests on main", s
assert "v" not in s["reds"][0], "the metric value is not copied"
g = p["game"]
assert g["word"] == "יש בעיות" and g["overall"] == "r" and g["yellow"] == 1, g
assert g["reds"] == [{"id": "K1", "label": "כמות נטישות"}], g              # the check id + its Hebrew label; no area, no note
pl = p["play"]["links"]
assert len(pl) >= 1 and all(l["url"].startswith("https://") and "?" not in l["url"].split("/api/")[0] for l in pl), pl
assert all(set(l) == {"label", "url"} for l in pl), pl
f = p["fixed"]
assert f["days"] == 7 and f["count"] == 4, f                                # 2 system Q3 + E3 + game G1 in 7 days; Q8 (9 days ago) is out
by = {(i["src"], i["id"]): i for i in f["items"]}
assert by[("system", "Q3")]["n"] == 2 and by[("system", "Q3")]["label"] == "tests on main", by
assert by[("game", "G1")]["n"] == 1 and by[("game", "G1")]["label"] == "", "G1 of the game is not the system's G1 (the ids overlap)"
assert ("system", "Q8") not in by, "older than 7 days"
assert f["items"][0]["id"] == "Q3", "most fixes first"
print("ok four sections")

# ---- green, and a missing source says nothing instead of inventing ----
ok = W.build({**CARD, "overall": "g", "reds": [], "counts": "12 מתוך 12 תקינים"}, {**PAGE, "overall": "g", "red": []}, {}, {}, T0)
assert ok["system"]["word"] == "הכל תקין" and ok["system"]["reds"] == [] and ok["game"]["word"] == "הכל תקין" and ok["game"]["reds"] == [], ok
assert ok["fixed"] == {"days": 7, "count": 0, "items": []}, ok["fixed"]
none = W.build(None, None, None, None, T0)
assert none["system"] is None and none["game"] is None and none["fixed"]["count"] == 0 and none["play"]["links"], none
assert W.build({"overall": "weird"}, {"overall": 5}, None, None, T0)["system"] is None, "a broken card is no section"
print("ok green + missing")

# ---- privacy: a number, a sentence or a name from play cannot ride along ----
SENT = ("4137", "SENTINEL_WORD", "kid-answer-xyz", "sess-0f3a")
dirty_page = {"overall": "r", "red": [{"id": "K1", "area": "SENTINEL_WORD", "action": "kid-answer-xyz"}, {"id": "not an id 4137", "area": "x"}, {"id": "K2", "area": "x"}],
              "sections": [{"key": "k", "rows": [{"id": "K1", "label": "נטישות 4137", "c": "r", "note": "kid-answer-xyz"}, {"id": "K2", "label": "איטי", "c": "r", "note": "sess-0f3a"},
                                                   {"id": "SENTINEL_WORD", "label": "x", "c": "y"}, {"id": "E1", "label": "x" * 200, "c": "y"}]}],
              "trend": [{"area": "SENTINEL_WORD", "dir": "worse"}], "extra": "SENTINEL_WORD"}
dirty_card = {"overall": "r", "counts": "SENTINEL_WORD 4137", "reds": [{"id": "Q3", "label": "x", "state": "kid-answer-xyz 4137 " + "y" * 60}, {"id": "sess-0f3a", "label": "z", "state": "s"}], "kid": "SENTINEL_WORD"}
dirty_act = {"fixed": [{"id": "SENTINEL_WORD", "ts": T0, "action": "kid-answer-xyz"}, {"id": "K1", "ts": "4137", "action": "x"}, {"id": "K2", "ts": T0, "action": "sess-0f3a"}]}
body = json.dumps(W.build(dirty_card, dirty_page, dirty_act, dirty_act, T0), ensure_ascii=False)
for sent in SENT: assert sent not in body, f"sentinel {sent} leaked into the page"
d = json.loads(body)
assert d["game"]["reds"] == [{"id": "K1", "label": ""}, {"id": "K2", "label": "איטי"}], d["game"]      # the label with a digit is dropped, not the check
assert d["system"]["counts"] == "" and d["system"]["reds"][0]["state"] == "", d["system"]
print("ok no play data rides along")

# ---- the module itself never reads play data nor writes GitHub ----
src = (HERE / "owner_weekly.py").read_text(encoding="utf-8")
assert not re.search(r"^\s*(import|from)\s+(playlog|game_health)\b", src, re.M), "it must not import a play reader"
assert not re.search(r"\bgh\b|issues|subprocess|urllib", src.split('"""', 2)[2]), "no GitHub or network call of its own (the push goes through console_state.post)"
print("ok module is play-free")

# ---- the push ----
sent_bodies, code = [], [200]
def http(method, url, key, body): sent_bodies.append((method, url, key, body)); return code[0], {}
conf = {"url": "https://c.test", "push_key": "pk"}
inputs = (CARD, PAGE, SYS_ACT, GAME_ACT, LABELS)
st = {}
assert W.tick(T0, conf, http, st, True, "o/r", inputs) == "pushed" and len(sent_bodies) == 1
m, url, key, body = sent_bodies[0]
assert m == "POST" and url == "https://c.test/api/console/state" and key == "pk" and body["project"] == "weekly" and body["repo"] == "o/r", sent_bodies[0]
assert body["state"]["system"]["word"] == "יש בעיות" and len(json.dumps(body, ensure_ascii=False).encode("utf-8")) <= W.MAX_BYTES
assert W.tick(T0 + 60, conf, http, st, True, "o/r", inputs) == "same" and len(sent_bodies) == 1, "unchanged: no push inside 10 min"
assert W.tick(T0 + W.PUSH_EVERY_S + 1, conf, http, st, True, "o/r", inputs) == "pushed" and len(sent_bodies) == 2, "unchanged but 10 min passed: pushed again (the 'ישן' test)"
changed = (CARD, {**PAGE, "overall": "g", "red": []}, SYS_ACT, GAME_ACT, LABELS)
assert W.tick(T0 + W.PUSH_EVERY_S + 2, conf, http, st, True, "o/r", changed) == "pushed" and len(sent_bodies) == 3, "changed: pushed at once"
code[0] = 500; st2 = {}
assert W.tick(T0, conf, http, st2, True, "o/r", inputs) == "failed" and not st2, "a failed push is not remembered: retried next tick"
code[0] = 200
assert W.tick(T0, conf, http, {}, False, "o/r", inputs) == "off"
assert W.tick(T0, {"url": "", "push_key": ""}, http, {}, True, "o/r", inputs) == "no console"
n = len(sent_bodies)
assert W.tick(T0, conf, http, {}, True, "o/r", (None, None, None, None, {})) == "no data" and len(sent_bodies) == n, "no data at all: nothing is pushed"
assert W.tick(T0, conf, http, {}, True, "not a repo!!", inputs) == "pushed" and sent_bodies[-1][3]["repo"] == "weekly/weekly", "a bad repo name falls back"
assert W.tick(T0, conf, lambda *a: (_ for _ in ()).throw(RuntimeError("x")), {}, True, "o/r", inputs) == "failed", "never raises"
print("ok push")

# ---- the 10 KB cut ----
big_card = {**CARD, "reds": [{"id": f"F{i}", "label": "ת" * 70, "state": "מתקן"} for i in range(1, 100)]}
big_act = {"fixed": [{"id": f"Q{i}", "ts": T0, "action": "x"} for i in range(1, 100)]}
pg = W.build(big_card, PAGE, big_act, GAME_ACT, T0)
assert len(pg["system"]["reds"]) == W.MAX_ROWS and pg["system"]["more"] == 99 - W.MAX_ROWS and len(pg["fixed"]["items"]) == W.MAX_ROWS
assert len(json.dumps(W.payload(pg), ensure_ascii=False).encode("utf-8")) <= W.MAX_BYTES
print("ok size")

# ---- reading the files ----
with tempfile.TemporaryDirectory() as tmp:
    runs, home = Path(tmp) / "runs", Path(tmp) / "home"
    (runs / "health").mkdir(parents=True); (home / "game_health").mkdir(parents=True)
    (runs / "health" / "card.json").write_text(json.dumps(CARD, ensure_ascii=False), encoding="utf-8")
    (runs / "health" / "act.json").write_text(json.dumps(SYS_ACT), encoding="utf-8")
    (home / "game_health" / "page.json").write_text("{broken", encoding="utf-8")        # a broken file = no section, never a crash
    c, pg_, sa, ga, lab = W.read_inputs(runs, home)
    assert c == CARD and pg_ is None and sa == SYS_ACT and ga is None and "Q3" in lab, (c, pg_, sa, ga)
    assert W.build(c, pg_, sa, ga, T0, labels=lab)["game"] is None
print("ok read files")

# ---- wired: a watchdog step, the config switch, and the docs ----
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert "def owner_weekly_tick" in wd and '("owner_weekly_tick", owner_weekly_tick)' in wd, "the watchdog step is not in the step list"
assert re.search(r"^owner_weekly_push\s*=\s*true", (HERE / "config.toml").read_text(encoding="utf-8"), re.M), "config switch missing"
part = (ROOT / "tools" / "console" / "console_part.js").read_text(encoding="utf-8")
assert "conWeeklyClean" in part and "'weekly'" in part, "the Worker side does not take project weekly"
print("ALL OK")
