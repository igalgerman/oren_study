"""#3359: `file.py issue --owner-order A|B|C --quote ...` files the order with its lane labels, runs eta and posts the one triage message (fake gh, fake eta)."""
import io, json, os, subprocess, sys, tempfile, contextlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(); os.environ["OREN_TEST"] = "1"
import file as F

BODY = "## Acceptance\n- b"      # #3845: the filer refuses an issue without the Acceptance heading

def run(argv, eta_line="#77: today ~21:00 (3 ahead, 4.0 merges/h, 0 blocker(s) open + itself x cycle 2.0 h)"):
    calls = []
    def gh(args, **kw):
        calls.append(args); a = " ".join(args)
        if "issues?state=" in a: return subprocess.CompletedProcess(args, 0, "[]", "")
        if "/issues" in a and "POST" in a and "/comments" not in a and "/labels" not in a:
            return subprocess.CompletedProcess(args, 0, json.dumps({"number": 77, "html_url": "https://x/77"}), "")
        return subprocess.CompletedProcess(args, 0, "{}", "")
    F.gh = gh; F.eta_line = lambda n: eta_line
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = F.main(argv)
    return rc, calls, out.getvalue(), err.getvalue()

def create(calls): return next(c for c in calls if "POST" in c and any(x.endswith("/issues") for x in c))
def labels(c): return sorted(x.split("=", 1)[1] for x in c if x.startswith("labels[]="))
def comment(calls): return next(c for c in calls if any(x.endswith("/issues/77/comments") for x in c))

for lane, extra in (("A", "review"), ("B", "manual"), ("C", "pack")):
    rc, calls, out, err = run(["issue", "--owner-order", lane, "--quote", "check the voice", "--title", f"Order {lane}", "--body", BODY])
    assert rc == 0, (lane, rc, err)
    L = labels(create(calls)); assert "owner-order" in L and extra in L, (lane, L)
    assert "check the voice" in " ".join(create(calls)), "quote is in the body"
    body = " ".join(comment(calls))
    assert body.count("OWNER ORDER #77 -> lane " + lane) == 1 and "ETA today ~21:00" in body and "basis: 3 ahead" in body, body
assert "manual" not in labels(create(run(["issue", "--owner-order", "C", "--quote", "q", "--title", "T C", "--body", BODY])[1]))

# no ETA data: still one message, it says so
rc, calls, *_ = run(["issue", "--owner-order", "C", "--quote", "q", "--title", "T nodata", "--body", BODY], "#77: no data (no merged issue of this kind yet) -> no time given [0 ahead, 0.0 merges/h]")
assert rc == 0 and "ETA no time given (basis: no merged issue" in " ".join(comment(calls))

# refused: no quote, bad lane, flag on pr/question, dry run files nothing
for argv in (["issue", "--owner-order", "C", "--title", "T", "--body", BODY], ["issue", "--quote", "q", "--title", "T", "--body", BODY],
             ["pr", "--owner-order", "C", "--quote", "q", "--title", "T", "--head", "h"]):
    assert run(argv)[0] == 2, argv
try: run(["issue", "--owner-order", "D", "--quote", "q", "--title", "T", "--body", BODY])
except SystemExit as e: assert e.code == 2
rc, calls, out, _ = run(["issue", "--owner-order", "B", "--quote", "q", "--title", "T dry", "--body", BODY, "--dry-run"])
assert rc == 0 and not any("POST" in c for c in calls) and "owner-order" in out
print("OK")
