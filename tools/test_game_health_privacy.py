#!/usr/bin/env python3
# CI test (#1069, build issue G1): the privacy skeleton of game health. Written first; it must stay green while the engine grows (G3-G6).
#  1. Sentinel test: fixture events carry unique sentinels (a made-up screen word, a kid answer, a family id, a time, a session id, a number such as 4137);
#     the engine runs end to end; none of them may appear in conclusions.json, in the issue text game_health_file.py would send (dry run),
#     in any alarm text, in the weekly page json, or in any file under the repo. A leak = FAIL with the sentinel NAME, never its value.
#  2. Vocabulary test: game_health_file.py rejects an unknown key, a kind outside the set, an area_id not in the universe, a free-text or number-looking field.
#  3. Static test: the file module never imports the play-data modules and never reads a key; the engine never writes GitHub (STRICT in test_no_playdata_to_github.py).
# Run: python3 tools/test_game_health_privacy.py
import ast, io, json, re, subprocess, sys, tempfile
from contextlib import redirect_stdout
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import game_health as GH, game_health_file as GF

UNI = {"screens": ["scr-home", "scr-map"], "items": [{"id": "w:a", "name": "Area A", "gate": "always"}, {"id": "act-x", "name": "Act X", "gate": "always"}],
       "missions": [{"id": "m-one", "gate": "always"}]}
# sentinels: name -> value planted in the fixture events (values never printed)
SENT = {"screen_word": "zorbleflax", "answer": "kidsaid-wibble", "family": "a1b2c3", "session": "sidQ7Z9xk2", "time": "03:17:42", "number": "4137",
        "err_msg": "boom-quuxle", "sentence": "sn-flibber99"}

def fixture_events(day_ms=1_700_000_000_000):
    """Eight sessions an hour apart. One mission (m-one) and one screen (scr-home) are bad in every way; two other missions are fine, so the median rule lets the bad ones go red."""
    ev = []
    for n in range(8):
        t, i, sid = day_ms + n * 3600_000, 0, f"{SENT['session']}{n}"
        def add(k, **kw):
            nonlocal t, i
            i += 1; t += 1500
            ev.append({"sid": sid, "fam": SENT["family"], "i": i, "t": t, "k": k, **kw})
        add("ss", dev="phone", os="Android", br="Chrome 120", net="4g", scw=390, sch=844, dpr=3)
        for rep in range(3):
            add("scr", s="scr-home", **{"from": "scr-map"}, ms=int(SENT["number"]))
            for m in ("m-one", "m-ok1", "m-ok2"):
                bad = m == "m-one"
                add("mis", m=m, lv="l1", s="scr-home"); add("q", q="qh1", m=m, s="scr-home")
                for _ in range(3 if bad else 1): add("ans", q="qh1", ok=0 if bad else 1, ms=2000, txt=SENT["answer"], m=m, s="scr-home")
                if bad: add("idle", ms=30000, q="qh1", m=m, s="scr-home"); add("au", ev="missing", src="google", why="x", sn=SENT["sentence"], s="scr-home")
                add("mleft" if bad else "mdone", m=m, s="scr-home")
            add("err", msg=SENT["err_msg"] + SENT["time"], at="index.html:1:1", s="scr-home", m="m-one")
        add("err", msg="x", rs="img", at="/img/a.png", s="scr-map")
        add("se", dur=900)
    return ev

def walk_files(root):
    for p in Path(root).rglob("*"):
        if p.is_file() and ".git" not in p.parts and "node_modules" not in p.parts and "__pycache__" not in p.parts and not any(x.startswith(".runs-test") for x in p.parts): yield p   # other tests run in parallel and keep their own temp run dirs here

def leaks(texts):
    """-> names of the sentinels found in any text (never their values)."""
    return sorted(n for n, v in SENT.items() if any(v in t for t in texts))

def end_to_end(home):
    """The whole path of one run: engine -> conclusions.json -> filer dry-run text -> alarm text -> page json. Returns every text it produced."""
    res = GH.analyze(fixture_events(), UNI, home=home, now=1_700_000_000_000 + 9 * 3600_000)
    texts = [json.dumps(res["conclusions"]), json.dumps(res["page"])]
    texts += [t for t in res.get("alarms", [])]
    conc = Path(home) / "game_health" / "conclusions.json"
    assert conc.is_file(), "conclusions.json not written"
    texts.append(conc.read_text(encoding="utf-8"))
    out = GF.dry_run(json.loads(conc.read_text(encoding="utf-8")), UNI)
    for it in out["issues"]: texts += [it["title"], it["body"], " ".join(it["labels"])]
    return res, texts

def test_sentinels():
    with tempfile.TemporaryDirectory() as d:
        before = {p: p.stat().st_mtime_ns for p in walk_files(ROOT)}
        res, texts = end_to_end(d)
        assert res["conclusions"], "the fixture should make at least one conclusion (otherwise the test proves nothing)"
        bad = leaks(texts)
        assert not bad, "play data leaked into text bound for GitHub/alarms: " + ", ".join(bad)
        after = {p: p.stat().st_mtime_ns for p in walk_files(ROOT)}
        changed = [str(p.relative_to(ROOT)) for p in after if after[p] != before.get(p) and "__pycache__" not in str(p)]
        assert not changed, "the engine wrote a file inside the repo: " + ", ".join(changed)
        # the private folder may hold play-derived rows, but only there
        assert (Path(d) / "game_health" / "sessions.jsonl").is_file()

def test_sentinel_detector_works():
    assert leaks(["x " + SENT["answer"]]) == ["answer"] and leaks(["clean"]) == []

def good(**kw):
    c = {"check": "K1", "area_id": "m-one", "kind": "quit", "since": "2026-W49"}; c.update(kw); return c

def test_vocabulary():
    ok, why = GF.validate(good(), UNI); assert ok, why
    for bad, label in [(good(extra="x"), "unknown key"), (good(kind="whatever"), "kind outside the set"), (good(check="Z9"), "unknown check"),
                       (good(area_id="not-in-universe"), "area not in the universe"), (good(area_id="Make this harder, the kid said 'x'"), "free text"),
                       (good(area_id="4137"), "number-looking area"), (good(since="4137"), "number-looking since"), (good(since="2026-12-03 03:17"), "time of day"),
                       ({"check": "K1", "area_id": "m-one", "kind": "quit"}, "missing key"), ("not a dict", "not a dict"), (good(check=4137), "number check")]:
        ok, why = GF.validate(bad, UNI)
        assert not ok, "accepted: " + label
        assert "4137" not in why and "Make this" not in why, "the reason repeats the rejected value: " + label   # a rejection never echoes its input
    # every kind of the closed set and every check id passes with a fitting area
    for k in GF.KINDS:
        assert GF.validate(good(kind=k), UNI)[0], k
    for c in GF.CHECKS:
        assert GF.validate(good(check=c), UNI)[0], c

def test_templates_are_closed():
    out = GF.dry_run([good(), good(area_id="bogus"), good(kind="slow", area_id="scr-home", check="S4")], UNI)
    assert len(out["issues"]) == 2 and len(out["dropped"]) == 1, out["dropped"]
    for it in out["issues"]:
        assert it["title"].startswith("Game health: "), it["title"]
        assert "Source: game health" in it["body"] and "is green after the change" in it["body"]
        assert not re.search(r"\d+%|\d+ ?(min|sec|s\b)|\b\d{3,}\b", it["body"] + it["title"]), "a number in the text: " + it["body"]
    assert out["issues"][0]["title"] != out["issues"][1]["title"]   # the dedupe key differs per check + area
    # a dropped conclusion is logged by reason only, never by value
    assert "bogus" not in json.dumps(out["dropped"])

def test_dry_run_files_nothing():
    calls = []
    out = GF.file_all([good()], UNI, dry=True, run=lambda cmd, **kw: calls.append(cmd))
    assert not calls and out["issues"], "a dry run must not call the filer"
    GF.file_all([good()], UNI, dry=False, run=lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "https://x/1\n", ""))
    assert len(calls) == 1 and "tools/file.py" in " ".join(map(str, calls[0])).replace("\\", "/") and "issue" in calls[0], calls

def test_only_red_is_filed():
    c = [good(), good(check="K4", kind="bounce")]
    red = [{"id": "K4", "area": c[1]["area_id"], "kind": "bounce"}]
    kept, dropped = GF.only_red(c, red)
    assert [k["check"] for k in kept] == ["K4"] and len(dropped) == 1                      # red filed, yellow dropped
    assert GF.only_red(c, None)[0] == [] and GF.only_red(c, "junk")[0] == []             # no / unreadable state: nothing
    assert GF.only_red(c, [])[0] == []

def test_k4_text_says_what_it_measures():
    t = GF.build(good(check="K4", kind="bounce"), UNI)
    txt = (t["title"] + t["body"]).lower()
    assert "come straight back" in txt and "more than once" in txt and "way into" not in txt and "straight back out" not in txt

def test_static_modules():
    gf = (ROOT / "tools" / "game_health_file.py").read_text(encoding="utf-8")
    tree = ast.parse(gf)
    imported = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)} | {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {"playlog", "game_health", "game_health_sessions", "game_health_tick"}, "the filer imports a play-data module"
    assert not re.search(r"\b(read_token|LOG_READ_KEY|diag\.key|fetch_new|fetch_day)\b", gf), "the filer touches a play-data key or reader"
    import test_no_playdata_to_github as T
    assert not T.check(ROOT), T.check(ROOT)

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn): fn()
    print("ok: game health privacy skeleton")
