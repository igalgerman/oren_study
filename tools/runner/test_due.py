"""#241 durable 'Due:' reminders. Run: python3 tools/runner/test_due.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325
import json, sys, time
sys.argv.append("--dry-run")
import due as D

local = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))   # Due times are the owner's local clock
now = local("2026-11-28 18:00")

# --- parsing: one 'Due: YYYY-MM-DD HH:MM' line; a bad date is ignored ---
assert D.due_of("x\nDue: 2026-11-28 17:30\ny") == ("2026-11-28 17:30", local("2026-11-28 17:30"))
assert D.due_of("Due: 2026-11-28 17:30 (Israel time), 30 min after the reset.\nOwner...")[0] == "2026-11-28 17:30"   # #240's real line
assert D.due_of("**Due:** 2026-11-28 9:05") == ("2026-11-28 9:05", local("2026-11-28 09:05"))
assert D.due_of("Due: 2026-13-40 25:00") is None          # bad date
assert D.due_of("Due: tomorrow") is None and D.due_of("") is None and D.due_of(None) is None
assert D.due_of("Later until: 2026-11-20") is None        # parked.py's date lines are not reminders
assert D.due_of("it is due 2026-11-20 10:00 maybe") is None   # only a line that starts with 'Due:'

# --- which issues are due: open, time passed, not yet reminded ---
I = lambda n, body, labels=(), st="OPEN": {"author": {"login": "igalgerman"}, "number": n, "title": f"t{n}", "state": st, "labels": list(labels), "body": body}
issues = [I(240, "Due: 2026-11-28 17:30", ["owner"]),           # passed -> remind
          I(242, "Due: 2026-11-28 19:00"),                       # future -> no
          I(243, "Due: 2026-11-27 08:00"),                       # passed, already commented -> no
          I(244, "Due: 2026-02-30 10:00"),                       # bad date -> ignored
          I(245, "Due: 2026-11-01 10:00", st="CLOSED"),          # closed -> no
          I(246, "no due line")]
assert [i["number"] for i in D.candidates(issues, now)] == [240, 243], D.candidates(issues, now)
done = [{"body": D.comment_text("2026-11-27 08:00")}]
assert D.reminded("2026-11-27 08:00", done) and not D.reminded("2026-11-28 17:30", done)
assert not D.reminded("2026-11-27 08:00", [{"body": "Due reached? not yet"}])

# --- the tick with a fake gh: one reminder, tells the orchestrator, owner popup only for label owner ---
calls, told, asked = [], [], []
def fake_gh(*a):
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues])
    if a[:2] == ("issue", "view"):
        return 0, json.dumps({"comments": done if a[2] == "243" else []})
    return 0, ""
st = {}
out = D.tick(fake_gh, told.append, lambda s: None, now=now, ask=lambda w, q: asked.append((w, q)) or "url", st=st)
assert out == [240], out
coms = [a for a in calls if a[:2] == ("issue", "comment")]
assert len(coms) == 1 and coms[0][2] == "240" and "Due reached" in coms[0][4], coms
assert len(told) == 1 and "#240" in told[0] and "t240" in told[0], told
assert len(asked) == 1 and asked[0][0] == "#240" and asked[0][1].startswith("QUESTION:"), asked

# owner popup only when labelled owner
issues[0]["labels"] = []
calls.clear(); told.clear(); asked.clear()
assert D.tick(fake_gh, told.append, lambda s: None, now=now + 700, ask=lambda w, q: asked.append(w), st=st) == [240]
assert asked == [] and len(told) == 1

# at most once per 10 minutes (cheap)
calls.clear(); told.clear()
assert D.tick(fake_gh, told.append, lambda s: None, now=now + 800, st=st) is None and calls == [] and told == []

# already commented (state lives on GitHub, so a restart does not fire it again) -> none
done.append({"body": D.comment_text("2026-11-28 17:30")})
fake_view = lambda *a: (0, json.dumps({"comments": done})) if a[:2] == ("issue", "view") else fake_gh(*a)
calls.clear(); told.clear()
assert D.tick(fake_view, told.append, lambda s: None, now=now + 2000, st={}) == [] and told == []
assert not [a for a in calls if a[:2] == ("issue", "comment")]

# comment fails -> nobody is told (next pass retries); gh list error -> nothing
told.clear()
fail_comment = lambda *a: (1, "boom") if a[:2] == ("issue", "comment") else fake_gh(*a)
issues[0]["labels"] = ["owner"]; done.pop()
assert D.tick(fail_comment, told.append, lambda s: None, now=now, ask=lambda w, q: asked.append(w), st={}) == [] and told == []
assert D.tick(lambda *a: (1, "boom"), told.append, lambda s: None, now=now, st={}) is None and told == []
print("due tests OK")

# --- #2894: a future Due where due_of does not look (comment, mid-line, second body line) -> ONE warning ---
F = "2026-12-20 10:00"
assert D.ignored_due("x", [], now) == []
assert D.ignored_due("Due: 2026-12-20 10:00", [], now) == []                       # the one due.py reads
assert D.ignored_due("see Due: 2026-12-20 10:00 ok", [], now) == [F]               # mid-line
assert D.ignored_due("Due: 2026-12-19 09:00\nDue: 2026-12-20 10:00", [], now) == [F]   # second body line
assert D.ignored_due("x", [{"body": "reminder\nDue: 2026-12-20 10:00"}], now) == [F]   # comment
assert D.ignored_due("x", [{"body": "Due: 2026-11-01 10:00"}], now) == []          # past: nothing to warn
assert D.ignored_due("x", [{"body": D.warn_text([F])}], now) == []                 # our own warning is not a Due
W = lambda n, body, c=(): {**I(n, body), "comments": [{"author": {"login": "oren-study-bot"}, **x} for x in c]}
def gh2(*a):
    calls.append(a)
    if a[:2] == ("issue", "list"): return 0, json.dumps(wissues)
    return 0, ""
wissues = [W(1, "hi", [{"body": "Due: 2026-12-20 10:00"}]), W(2, "Due: 2026-12-20 10:00"), W(3, "a Due: 2026-12-20 10:00 b")]
calls.clear(); told.clear()
assert D.tick(gh2, told.append, lambda s: None, now=now, st={}) == []
wc = [a for a in calls if a[:2] == ("issue", "comment")]
assert sorted(a[2] for a in wc) == ["1", "3"] and len(told) == 2 and "#1" in told[0], (wc, told)
wissues[0]["comments"].append({"author": {"login": "oren-study-bot"}, "body": D.warn_text([F])})                          # already warned -> silent
calls.clear(); told.clear()
D.tick(gh2, told.append, lambda s: None, now=now, st={})
assert not any(a[2] == "1" for a in calls if a[:2] == ("issue", "comment")), calls
# #2930: a comment repeating the body's time -> no warning; a different time -> one; a new lost time warns once, the old one not again
assert D.ignored_due("Due: 2026-12-20 10:00", [{"body": "again Due: 2026-12-20 10:00"}], now) == []
assert D.ignored_due("Due: 2026-12-20 10:00", [{"body": "Due: 2026-12-25 10:00"}], now) == ["2026-12-25 10:00"]
assert D.ignored_due("x", [{"body": "Due: 2026-12-20 10:00"}, {"body": "Due: 2026-12-25 10:00"}, {"body": D.warn_text([F])}], now) == ["2026-12-25 10:00"]
wissues[:] = [W(5, "Due: 2026-12-20 10:00", [{"body": "Due: 2026-12-20 10:00"}]), W(6, "Due: 2026-12-20 10:00", [{"body": "Due: 2026-12-25 10:00"}]),
              W(7, "x", [{"body": "Due: 2026-12-20 10:00"}, {"body": D.warn_text([F])}, {"body": "Due: 2026-12-25 10:00"}])]
calls.clear(); told.clear()
D.tick(gh2, told.append, lambda s: None, now=now, st={})
wc = [a for a in calls if a[:2] == ("issue", "comment")]
assert sorted(a[2] for a in wc) == ["6", "7"] and "2026-12-25 10:00" in wc[-1][4] and F not in wc[-1][4], wc
print("test_due #2894 ok")

# --- review 5859 finding 1 ---
def gh3(*a):
    calls.append(a)
    if a[:2] == ("issue", "list"):
        assert "author" in a[-1].split(","), a
        return 0, json.dumps(wissues)
    if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": []})
    return 0, ""
X = {"login": "someone-else"}
wissues[:] = [{**I(30, "Due: 2026-11-28 17:30", ["owner"]), "author": X, "comments": []},          # reminder
              {**I(31, "a Due: 2026-12-20 10:00 b"), "author": X, "comments": []},                 # ignored-Due warning, body
              {**I(32, "x"), "comments": [{"author": X, "body": "Due: 2026-12-20 10:00"}]}]      # ignored-Due warning, stranger's comment
calls.clear(); told.clear(); asked.clear()
assert D.tick(gh3, told.append, lambda s: None, now=now, ask=lambda w, q: asked.append(w), st={}) == []
assert told == [] and asked == [] and [a[1] for a in calls] == ["list"], (told, asked, calls)
print("test_due authors ok")

# --- #6537: GitHub cuts the answer with comments -> the same list without comments, and the pass runs ---
def cut(how, view=lambda n: (0, json.dumps({"comments": done if n == "243" else []}))):
    """A gh whose list WITH comments fails: how = (rc, output) of that read; `view` answers `issue view <n>`."""
    def g(*a):
        calls.append(a)
        if a[:2] == ("issue", "list"):
            if "comments" in a[-1].split(","): return how
            return 0, json.dumps([{k: v for k, v in i.items() if k != "comments"} for i in wissues])
        if a[:2] == ("issue", "view"): return view(a[2])
        return 0, ""
    return g
EOF_ERR = (1, "unexpected end of JSON input")
done = [{"body": D.comment_text("2026-11-27 08:00")}]
wissues[:] = [I(240, "Due: 2026-11-28 17:30"), I(243, "Due: 2026-11-27 08:00"), I(3, "a Due: 2026-12-20 10:00 b")]
for how in (EOF_ERR, (0, '[{"number": 240, "comm')):          # gh fails, or hands back half an answer
    calls.clear()
    got = D.read_open(cut(how))
    assert [i["number"] for i in got] == [240, 243, 3] and not any("comments" in i for i in got), got
    assert len(calls) == 2 and "author" in calls[1][-1].split(","), calls
assert D.read_open(lambda *a: EOF_ERR) is None                 # both reads fail: unreadable, as before
# the due pass runs: the due one goes out, the one already reminded stays quiet; the warning step needs the comments: it says so and is skipped
logs = []; calls.clear(); told.clear()
assert D.tick(cut(EOF_ERR), told.append, logs.append, now=now, st={}) == [240]
assert [a[2] for a in calls if a[:2] == ("issue", "comment")] == ["240"], calls
assert len(told) == 1 and "#240" in told[0], told
assert any("#2894" in l and "comments" in l and "skipped" in l for l in logs), logs
# one issue whose comments cannot be read is skipped alone (and said), the others still go out
wissues[:] = [I(240, "Due: 2026-11-28 17:30"), I(241, "Due: 2026-11-28 17:30"), I(242, "Due: 2026-11-28 17:30")]
bad = {"240": EOF_ERR, "241": (0, '{"comm')}
logs = []; calls.clear(); told.clear()
assert D.tick(cut(EOF_ERR, lambda n: bad.get(n, (0, '{"comments": []}'))), told.append, logs.append, now=now, st={}) == [242]
for n in (240, 241): assert any(f"#{n}" in l and "comments" in l and "skipped" in l for l in logs), logs
print("test_due cut read ok")
