"""#684 parent digest with a fixture day and a fake send. Run: python3 tools/runner/test_parent_digest.py"""
import os, sys, tempfile
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="digest-test-")
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import parent_digest as D

DAY = "2026-11-27"
PLAY = [{"k": "mis", "m": "chess"}, {"k": "mdone", "m": "chess"}, {"k": "mis", "m": "chess"}, {"k": "mdone", "m": "chess"},
        {"k": "mis", "m": "read"}, {"k": "mskip", "m": "read"}, {"k": "q"}, {"k": "ans", "ok": True}, {"k": "ans", "ok": False}]

def getter(ev): return lambda q: {"ev": ev, "next": None}
sent = []
def send(t): sent.append(t); return 7

l = D.digest(PLAY)
assert len(l) == 3 and "chess" in l[0] and "read" in l[1] and "read" in l[2], l
assert D.digest([{"k": "ss"}, {"k": "scr"}]) is None and D.digest([]) is None       # no play -> no message

assert D.run(DAY, getter([]), send) == "no-play" and not sent                        # nothing sent on a day without play
assert not D.marker(DAY).exists()
assert D.run(DAY, getter(PLAY), lambda t: 0) == "delivery failed" and not D.marker(DAY).exists()   # channel down: retry later
assert D.run(DAY, getter(PLAY), send) == "sent" and len(sent) == 1 and sent[0].count("\n") == 2
assert D.run(DAY, getter(PLAY), send) == "already" and len(sent) == 1                # once per day

# #1455 automated sessions (session-start with auto:1) are left out of the parent's message
DAY2, DAY3 = "2026-11-28", "2026-11-29"
BOT = [{"sid": "b", "k": "ss", "auto": 1}, {"sid": "b", "k": "mis", "m": "maze"}, {"sid": "b", "k": "mdone", "m": "maze"},
       {"sid": "b", "k": "mis", "m": "maze"}, {"sid": "b", "k": "mdone", "m": "maze"}, {"sid": "b", "k": "mis", "m": "maze"},
       {"sid": "b", "k": "mdone", "m": "maze"}, {"sid": "b", "k": "q"}, {"sid": "b", "k": "ans", "ok": False},
       {"sid": "b", "k": "ans", "ok": False}]
sent.clear()
assert D.run(DAY2, getter(BOT), send) == "no-play" and not sent                     # only an automated session -> no message
KID = [{"sid": "k", "k": "ss"}, {"sid": "k", "k": "mis", "m": "chess"}, {"sid": "k", "k": "mdone", "m": "chess"},
       {"sid": "k", "k": "q"}, {"sid": "k", "k": "ans", "ok": True}, {"sid": "k", "k": "ans", "ok": False}]
assert D.run(DAY3, getter(BOT + KID), send) == "sent" and len(sent) == 1
assert sent[0] == "\n".join(D.digest(KID)) and "maze" not in sent[0] and "1 " in sent[0].split("\n")[0], sent[0]  # real session only
# #896: the default delivery is the private data folder (no Telegram): written once, marker set
assert not hasattr(D, "TG") and D.run("2026-11-30", getter(KID), None) == "sent"
assert (D.HOME / "digest" / "2026-11-30.txt").read_text(encoding="utf-8").strip() == "\n".join(D.digest(KID)) and D.marker("2026-11-30").exists()
assert D.run("2026-11-30", getter(KID), None) == "already"
# #6441: a failed run says which step failed: no key, read failed, delivery failed
import contextlib, io
def down(q): raise OSError("Zorblat")
assert D.run("2026-12-01", down, send) == "read failed"
real = D.PL.read_token; D.PL.read_token = lambda: ""
assert D.run("2026-12-01", None, send) == "no key"; D.PL.read_token = real
for result, code in (("no key", 1), ("read failed", 1), ("delivery failed", 1), ("sent", 0), ("no-play", 0)):
    real_run, D.run = D.run, lambda day: result; out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): assert D.main(["day", DAY]) == code, result
    D.run = real_run
    assert err.getvalue() == (f"play-data-reason: {result}\n" if code else ""), (result, err.getvalue())
print("ok")
