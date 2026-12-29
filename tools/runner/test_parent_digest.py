"""#684 parent digest with a fixture day and a fake send. Run: python3 tools/runner/test_parent_digest.py"""
import contextlib
import io
import json
import os, sys, tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="digest-test-")
os.environ["OREN_ENV"] = os.path.join(os.environ["OREN_HOME"], ".env")
os.environ.pop("LOG_READ_KEY", None)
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
def down(q): raise OSError("Zorblat")
assert D.run("2026-12-01", down, send) == "read failed"
for result, code in (("no key", 1), ("read failed", 1), ("delivery failed", 1), ("sent", 0), ("no-play", 0)):
    real_run, D.run = D.run, lambda day: result; out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): assert D.main(["day", DAY]) == code, result
    D.run = real_run
    assert err.getvalue() == (f"play-data-reason: {result}\n" if code else ""), (result, err.getvalue())

# #6507: exercise the default CLI path and intercept only the network request.
PARENT_KEY = "fixture-parent-key-marker"


def check_key(day, expected_key, result="sent"):
    out, err = io.StringIO(), io.StringIO()
    requests = []

    def fetch(request, timeout):
        requests.append(request.get_header("X-admin-key"))
        if result == "read failed":
            raise OSError(f"failed request with {expected_key}")
        return io.BytesIO(json.dumps({"ev": KID, "next": None}).encode("utf-8"))

    with patch("urllib.request.urlopen", fetch), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = D.main(["day", day])

    assert out.getvalue().splitlines()[-1] == result
    assert code == (0 if result == "sent" else 1)
    assert err.getvalue() == ("" if code == 0 else f"play-data-reason: {result}\n")
    assert requests == ([expected_key] if expected_key else [])
    for key in (PARENT_KEY, expected_key):
        if key:
            assert key not in out.getvalue() and key not in err.getvalue()
    path = D.HOME / "digest" / f"{day}.txt"
    if result == "sent":
        assert path.read_text(encoding="utf-8") == "\n".join(D.digest(KID)) + "\n"
    else:
        assert not path.exists()


check_key("2026-12-02", None, "no key")
(D.HOME / "diag.key").write_text(PARENT_KEY + "\n", encoding="utf-8")
check_key("2026-12-03", PARENT_KEY)
check_key("2026-12-04", PARENT_KEY, "read failed")
Path(os.environ["OREN_ENV"]).write_text("LOG_READ_KEY=fixture-dotenv-key\n", encoding="utf-8")
check_key("2026-12-05", "fixture-dotenv-key")
with patch.dict(os.environ, {"LOG_READ_KEY": "fixture-env-key"}):
    check_key("2026-12-06", "fixture-env-key")
print("ok")
