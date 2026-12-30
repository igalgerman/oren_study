#!/usr/bin/env python3
"""#3954: "needs you" is only what the owner can act on now; everything else says what it waits for and when. Run: python3 tools/runner/test_owner_wait.py"""
import contextlib, io, json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="ow-runs-")   # never the real .runs
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_wait as W
import owner_todo as T
import console_mirror as CM

NOW = 1_800_000_000
# set_wait validates dates against Israel's current day without a now argument.
_now_il = W.IL.now_il
W.IL.now_il = lambda now=None: _now_il(NOW if now is None else now)
R = "o/i"
bot = {"login": "oren-study-bot"}
W.trust.only = lambda cs: list(cs or [])          # the trust rule has its own tests
card = lambda key, head: {"author": bot, "body": f"<!-- owner-q:{key} -->\n**שאלה:** x\n\nmerge-ok PR #9 head {head}"}
no = lambda key: {"author": bot, "createdAt": "2026-12-12T19:10:00Z", "body": f"OWNER ANSWER (question window, owner-q:{key} via console): לא עכשיו\n<!-- owner-answer:{key} -->"}
issue = lambda n, body="", title="", state="open": {"number": n, "title": title or f"title {n}", "body": body, "labels": ["ready-for-agent"], "state": state}
A, B, C = "aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"
HEAD, NEW = "1" * 40, "2" * 40
CACHE = {"open": [issue(1, "Blocked by: #2"), issue(2, title="fix the site"), issue(3, "Blocked by: #4"), {**issue(5), "comments": [card(A, HEAD), no(A), card(B, HEAD), card(C, NEW)]}],
         "closed": [issue(4, state="closed")]}
EVENTS = [{"event": "start", "issue": 40, "ts": NOW - 4000, "lane": "pack"}, {"event": "merged", "issue": 40, "ts": NOW - 400}]
todo = lambda k, n=None, repo=R: {"key": k, "repo": repo, "issue": n}

# ---- an open "Blocked by" = waiting, with the blocker and an estimate with its basis; a closed one = his to do ----
rows = W.compute([todo("held", 1), todo("free", 3), todo("none"), todo("other", 1, "o/game")], [], CACHE, EVENTS, {}, NOW, R)
assert list(rows) == ["held"], rows
assert rows["held"]["on"] == "fix the site (#2)" and rows["held"]["when"].startswith("בערך ") and "מיזוגים בשעה" in rows["held"]["when"], rows
# no merges = no date, and it says why
assert W.compute([todo("held", 1)], [], CACHE, [], {}, NOW, R)["held"]["when"].startswith("לא ידוע: "), "never a guessed date"

# ---- a card for a PR version already answered "not now" waits; a new version is his to answer ----
rows = W.compute([], [B, C], CACHE, EVENTS, {}, NOW, R)
assert list(rows) == [B] and rows[B]["on"] == "דחית: לא עכשיו (12.12)" and rows[B]["when"].startswith("לא ידוע: "), rows

# ---- explicit waits: an issue, a date, or why no date is known; never bare ----
runs = Path(tempfile.mkdtemp(prefix="ow-"))
(runs / "gh_cache.json").write_text(json.dumps({**CACHE, "open_complete": True}), encoding="utf-8")
for bad in ({}, {"on": "Roy"}, {"until": "2030-01-01"}, {"unknown": "x"}, {"on": "x", "until": "soon"}, {"issue": 2, "until": "2030-01-01"},
            {"issue": 999}, {"issue": 4}, {"on": "x", "until": "2000-01-01"}):      # a mistyped or closed number, a passed date: each would hide the item
    try: W.set_wait(runs, "k", **bad); raise AssertionError(f"accepted {bad}")
    except ValueError: pass
later = W.IL.day(NOW + 3 * 86400)
W.set_wait(runs, "a", issue=2); W.set_wait(runs, "b", on="the move", until=later); W.set_wait(runs, "c", on="Roy", unknown="no date from Roy", now=NOW)
stored = W._read(runs / W.FILE); stored["d"] = {"on": "old", "until": "2000-1-5"}; stored["e"] = {"issue": 4}; stored["f"] = {"issue": 999}; W._write(runs / W.FILE, stored)
ex = W._read(runs / W.FILE)
rows = W.compute([todo(k) for k in "abcdef"], [], {**CACHE, "open_complete": True}, EVENTS, ex, NOW, R)
assert sorted(rows) == ["a", "b", "c"], "a passed date and a closed issue end the wait"
assert rows["a"]["on"] == "fix the site (#2)" and rows["b"]["when"] == "עד {2}.{1}".format(*later.split("-")) and rows["c"]["when"] == "לא ידוע: no date from Roy", rows
assert all(r["on"].strip() and r["when"].strip() for r in rows.values())
assert W.clear_wait(runs, "a") and not W.clear_wait(runs, "a")

# an unpadded date is stored in one shape; a passed wait falls back to "Blocked by"; ended waits are deleted
y, mo, da = later.split("-"); W.set_wait(runs, "g", on="x", until=f"{y}-{int(mo)}-{int(da)}")
assert W._read(runs / W.FILE)["g"]["until"] == later
assert W.compute([todo("h", 1)], [], CACHE, EVENTS, {"h": {"on": "old", "until": "2000-01-01"}}, NOW, R)["h"]["on"] == "fix the site (#2)"
W.update([todo(k) for k in "bcdef"], [], R, runs, NOW)
assert sorted(W._read(runs / W.FILE)) == ["b", "c", "g"], W._read(runs / W.FILE)
# (#3954) an unchecked wait ends after MAX_LIFE: --unknown (no date, no issue), also on a card key; an unreadable other-repo issue from its first failed read
LIFE = W.MAX_LIFE
runs3 = Path(tempfile.mkdtemp(prefix="ow3-")); (runs3 / "gh_cache.json").write_text(json.dumps(CACHE), encoding="utf-8")
W._write(runs3 / W.FILE, {"u": {"on": "Roy", "unknown": "x", "at": NOW}, A: {"on": "Roy", "unknown": "x", "at": NOW}, "old": {"on": "Roy", "unknown": "x"}})
ex3 = W._read(runs3 / W.FILE)
assert W.ended(ex3["u"], {}, False, "2030-01-01", None, NOW + LIFE) is False and W.ended(ex3["u"], {}, False, "2030-01-01", None, NOW + LIFE + 1), "7 days, then over"
assert W.ended(ex3["u"], {}, False, "2030-01-01") is False, "no clock = no age rule"
assert sorted(W.compute([todo("u")], [A], CACHE, EVENTS, ex3, NOW + 86400, R)) == [A, "u"]
rows = W.compute([todo("u")], [A], CACHE, EVENTS, ex3, NOW + LIFE + 1, R)
assert rows == {A: rows.get(A)} and "u" not in rows and rows[A]["on"].startswith("דחית"), "the unknown wait on the todo is over; the card falls back to the rules"
W.update([todo("u")], [A], R, runs3, NOW + 86400)
assert W._read(runs3 / W.FILE)["old"]["at"] == NOW + 86400, "a wait saved before the age rule starts its life now"
W.update([todo("u")], [A], R, runs3, NOW + LIFE + 1)
assert sorted(W._read(runs3 / W.FILE)) == ["old"], "ended unknown waits are deleted: the items count and ping again"
W.update([todo("u")], [A], R, runs3, NOW + 86400 + LIFE + 1)
assert W._read(runs3 / W.FILE) == {}
# an issue of another repo that can no longer be read: its life starts at the first failed read, and a good read clears that
W._write(runs3 / W.FILE, {"g": {"issue": 77, "repo": "o/game"}})
gone = [todo("g", None, "o/game")]
def nothing(rp, n): return None
def down(rp, n): raise RuntimeError("offline")
W.update(gone, [], R, runs3, NOW, lambda rp, n: {"state": "open", "title": "t", "body": ""} if n == 77 else None)
assert "failed" not in W._read(runs3 / W.FILE)["g"], "a good read"
W.update(gone, [], R, runs3, NOW + 100, lambda rp, n: {"state": "open", "title": "t", "body": ""}); assert W._read(runs3 / W.FILE)["g"].get("failed") is None, "a good read: no failure"
W.update(gone, [], R, runs3, NOW + 200, down)
assert W._read(runs3 / W.FILE)["g"]["failed"] == NOW + 200, "an issue read once and then not readable: the failing streak starts at the first failed read (the old copy only serves the display)"
assert W.compute(gone, [], CACHE, EVENTS, W._read(runs3 / W.FILE), NOW + 250, R, lambda rp, n: {"state": "open", "title": "t", "body": ""})["g"], "still waiting inside MAX_LIFE"
W.update(gone, [], R, runs3, NOW + 5000, down); assert W._read(runs3 / W.FILE)["g"]["failed"] == NOW + 200, "a later failed read does not move the start"
W.update(gone, [], R, runs3, NOW + 200 + LIFE, down); assert "g" in W._read(runs3 / W.FILE), "exactly MAX_LIFE: still waiting"
rows = W.update(gone, [], R, runs3, NOW + 201 + LIFE, down)
assert W._read(runs3 / W.FILE) == {} and "g" not in rows, "read once, then unreadable for more than MAX_LIFE: over, the item counts again (the old open copy no longer keeps it alive)"
# a good read in between clears the streak
W._write(runs3 / W.FILE, {"g": {"issue": 77, "repo": "o/game"}}); (runs3 / W.SEEN).unlink(missing_ok=True)
ok = lambda rp, n: {"state": "open", "title": "t", "body": ""}
W.update(gone, [], R, runs3, NOW, ok); W.update(gone, [], R, runs3, NOW + 10, down)
assert W._read(runs3 / W.FILE)["g"]["failed"] == NOW + 10
W.update(gone, [], R, runs3, NOW + 20, ok); assert "failed" not in W._read(runs3 / W.FILE)["g"], "a good read ends the streak"
W.update(gone, [], R, runs3, NOW + 30, down); assert W._read(runs3 / W.FILE)["g"]["failed"] == NOW + 30, "a new streak starts at its own first failure"
# an issue never read: the same rule (first failed read starts the life)
W._write(runs3 / W.FILE, {"g": {"issue": 78, "repo": "o/game"}}); (runs3 / W.SEEN).unlink(missing_ok=True)
W.update(gone, [], R, runs3, NOW + 300, down)
assert W._read(runs3 / W.FILE)["g"]["failed"] == NOW + 300, "first failed read is noted"
W.update(gone, [], R, runs3, NOW + 300 + LIFE, down); assert "g" in W._read(runs3 / W.FILE)
W.update(gone, [], R, runs3, NOW + 301 + LIFE, down); assert W._read(runs3 / W.FILE) == {}, "unreadable for MAX_LIFE: over, the item counts again"
# the card list unknown: its last rows stay; no readable cache: the last list stays (nothing turns "new")
W.update([], [B], R, runs, NOW); assert list(W.update([], None, R, runs, NOW)) == [B]
(runs / "gh_cache.json").write_text("{broken", encoding="utf-8")
assert list(W.update([todo("held", 1)], [], R, runs, NOW)) == [B]
# a step of another repo: its own issue is read; a card of another repo keeps its repo
GAME = {("o/game", 1): {"state": "open", "body": "Blocked by: #2", "title": "g"}, ("o/game", 2): {"state": "open", "title": "game blocker", "body": ""}}
look = lambda rp, n: GAME.get((rp, n))
got = W.compute([todo("gm", 1, "o/game")], [], CACHE, EVENTS, {}, NOW, R, look)["gm"]
assert got == {"repo": "o/game", "on": "game blocker (#2)", "when": W.OTHER_HE}, got
assert W.compute([todo("gm", 1, "o/game")], [], CACHE, EVENTS, {}, NOW, R, lambda rp, n: None, {"gm": got}) == {"gm": got}, "unreadable: kept"
assert W.compute([], [{"key": C, "repo": "o/game"}], CACHE, EVENTS, {C: {"on": "x", "unknown": "y"}}, NOW, R)[C]["repo"] == "o/game"
assert W.when_issue(2, W.issues_of(CACHE), EVENTS, NOW, None).split(" (")[0].endswith(":00"), "no estimate by the minute"

# ---- more other-repo issues than one pass reads: each is still read in turn, a later change shows, a later explicit wait ends ----
many = {("o/game", n): {"state": "open", "title": f"g{n}", "body": "Blocked by: #100"} for n in range(1, 13)}
many[("o/game", 100)] = {"state": "open", "title": "the game blocker", "body": ""}
many[("o/game", 200)] = {"state": "open", "title": "waited for", "body": ""}
runs2 = Path(tempfile.mkdtemp(prefix="ow2-")); (runs2 / "gh_cache.json").write_text(json.dumps(CACHE), encoding="utf-8")
steps = [todo(f"g{n}", n, "o/game") for n in range(1, 13)] + [todo("x", None, "o/game")]
W._write(runs2 / W.FILE, {"x": {"issue": 200, "repo": "o/game"}})
asked = []
def look2(rp, n): asked.append(n); return many[(rp, n)]
def passes(k, start):
    for p in range(k):
        before = len(asked); got = W.update(steps, [], R, runs2, start + p * 120, look2); assert len(asked) - before <= W.LOOKUPS
    return got
got = passes(3, NOW)
assert sorted(got) == sorted(s["key"] for s in steps) and got["g12"]["on"] == "the game blocker (#100)", got
many[("o/game", 100)]["state"] = "closed"; many[("o/game", 200)]["state"] = "closed"
assert passes(3, NOW + 1000) == {} and W._read(runs2 / W.FILE) == {}, "every one is read again: nothing stays hidden"
assert "o/game#200" not in W.issues_seen(runs2), "what is no longer asked for is dropped"
# a failed read keeps what was known (same text, no extra send)
many[("o/game", 100)]["state"] = "open"; got = passes(3, NOW + 2000)
def down(rp, n): raise RuntimeError("offline")
assert W.update(steps, [], R, runs2, NOW + 3000, down) == got

# ---- the tick: a waiting item is not counted or pinged, the console gets the whole list, and it pings when it stops waiting ----
class Fake:
    def __init__(s): s.rows, s.waits = {}, []
    def http(s, method, url, key, body=None):
        p = url.split("/api/console")[1].split("?")[0]
        if p == "/todos": return 200, {"todos": [r for r in s.rows.values() if r["status"] == "open"]}
        if p == "/todo": s.rows[body["key"]] = dict(body, status="open", created_at=NOW * 1000); return 200, {}
        if p == "/waits": s.waits.append(body["waits"]); return 200, {}
        if p == "/notices": return 200, {"notices": []}
        return 404, {}
fk = Fake(); CM.http = fk.http
conf = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
CM.R.RUNS, CM.R.REPO = runs, R
T.STATE, T.SEED = runs / "owner_todo.json", runs / "seed.json"; T.SEED.write_text("[]", encoding="utf-8")
T.merge_ok_items = lambda project=None: []
CM.listed_snapshot = lambda now, st=None: []
(runs / "gh_cache.json").write_text(json.dumps(CACHE), encoding="utf-8"); (runs / W.FILE).write_text("{}", encoding="utf-8"); (runs / W.OUT).write_text("{}", encoding="utf-8")
ctx = T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=NOW, cfg={})
sent = []
def add(slug, n):
    it = T.build("infra", R, n, slug, "x", "", "step", slug, no_check_why="test", keep="account-click", waits_for="a task"); T.push(conf, it); return it["key"]
T._save({"seen": [], "daily": NOW, "seed_at": NOW})
held, free = add("held", 1), add("free", None)
T.tick(now=NOW, send=sent.append, ctx=ctx, c=conf)
assert sent == ["➕ מחכה לך (1)"], sent
assert [r["key"] for r in fk.waits[-1]] == [held] and fk.waits[-1][0]["on"] and fk.waits[-1][0]["when"] and fk.waits[-1][0]["repo"] == R, fk.waits
assert list(T.waiting_now()) == [held]
assert [x["key"] for x in T._st()["later"]] == [held] and T._st()["later"][0]["on"] and T._st()["later"][0]["when"] and T._st()["later_at"] == NOW, "#3954: the tick keeps the folded Later list with what it waits for"
assert [i["key"] for i in T._st()["open"]] == [free], "...and the open list has only what he can act on"
sent.clear(); T.tick(now=NOW + 120, send=sent.append, ctx=ctx, c=conf)
assert sent == [] and len(fk.waits) == 1, "unchanged list: not sent again, no ping"
# #5818 only an estimate moved ("when"): sent at most every 30 min (each send is D1 row writes); a new, gone or other wait goes at once
_up0, est = W.update, {"when": "היום 21:00", "on": "x"}
W.update = lambda *a, **k: {held: {"repo": R, **est}}
T.tick(now=NOW + 180, send=sent.append, ctx=ctx, c=conf); k0 = len(fk.waits); assert fk.waits[-1][0]["on"] == "x", "what it waits for changed: sent at once"
est["when"] = "היום 22:00"; T.tick(now=NOW + 240, send=sent.append, ctx=ctx, c=conf); assert len(fk.waits) == k0, "only the estimate moved: not yet"
T.tick(now=NOW + 180 + 1800, send=sent.append, ctx=ctx, c=conf); assert len(fk.waits) == k0 + 1 and fk.waits[-1][0]["when"] == "היום 22:00", "sent after 30 min"
W.update = _up0; T._save({**T._st(), "waits_sent": {}}); T.tick(now=NOW + 170, send=sent.append, ctx=ctx, c=conf); sent.clear()
_up = W.update
def broken(*a, **k): raise RuntimeError("boom")
W.update = broken; sent.clear(); T.tick(now=NOW + 180, send=sent.append, ctx=ctx, c=conf); W.update = _up
assert sent == [] and list(T.waiting_now()) == [held], "a failed pass keeps the last list: no ping"
CACHE["open"][1]["state"] = "closed"; CACHE["closed"].append(CACHE["open"].pop(1))
(runs / "gh_cache.json").write_text(json.dumps(CACHE), encoding="utf-8")
T.tick(now=NOW + 240, send=sent.append, ctx=ctx, c=conf)
assert sent == ["➕ מחכה לך (2)"] and fk.waits[-1] == [], (sent, fk.waits)

# ---- a send that fails stops nothing: the pass still saves what it did ----
_http = CM.http
def boom(method, url, key, body=None):
    if url.endswith("/api/console/waits"): raise KeyError("push_key")
    return _http(method, url, key, body)
CM.http = boom; T._save({**T._st(), "waits_sent": {}})
assert T.tick(now=NOW + 360, send=sent.append, ctx=ctx, c=conf) is False and T._st()["open_at"] == NOW + 360, "the pass went on and saved"
CM.http = _http

# ---- #5017 a send the console refuses (e.g. 400 for a list over its cap) leaves a log line with the status, so a lasting refusal is visible ----
def refuse(method, url, key, body=None):
    if url.endswith("/api/console/waits"): return 400, {"error": "bad request"}
    return _http(method, url, key, body)
_log, logged = T.log, []
CM.http, T.log = refuse, logged.append; T._save({**T._st(), "waits_sent": {}})
T.tick(now=NOW + 420, send=sent.append, ctx=ctx, c=conf)
CM.http, T.log = _http, _log
assert any("waits not taken" in m and "400" in m for m in logged), logged
assert "rows" not in (T._st().get("waits_sent") or {}), "a refused list is tried again next tick"

# ---- the CLI: set and clear by the short key; an unknown key changes nothing ----
_conf = CM.conf; CM.conf = lambda: conf
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert T.main(["wait", "free", "--on", "Roy", "--unknown", "no date"]) == 0 and W._read(runs / W.FILE)[free]["on"] == "Roy"
    assert T.main(["wait", "free", "--on", "Roy"]) == 1, "never a bare wait"
    assert T.main(["wait", "nothing-here", "--issue", "2"]) == 1
    assert T.main(["wait", "free", "--issue", "999"]) == 1, "an unknown number is refused"
    (runs / "gh_cache.json").write_text(json.dumps({**CACHE, "prs": [{"number": 5059, "state": "OPEN", "title": "p", "statusCheckRollup": [{"state": "FAILURE"}]}]}), encoding="utf-8")
    assert T.main(["wait", "free", "--issue", "5059"]) == 0 and W._read(runs / W.FILE)[free]["pr"] == 5059, "#5060: the wait command accepts a PR number"
    assert free not in [i["key"] for i in T._st()["open"]], "#5060: it leaves the saved needs-you list at once"
    T.push(conf, T.build("data", R, 9, "twin", "x", "", "step", "free", no_check_why="test", keep="account-click")); assert T.main(["wait", "free", "--unknown", "x", "--on", "y"]) == 1, "an ambiguous short key is refused"
    fk.rows.pop(T.make_key("data", R, "free"))
    assert T.main(["wait", "free", "--clear"]) == 0 and W._read(runs / W.FILE) == {}
CM.conf = _conf
print("ok")
