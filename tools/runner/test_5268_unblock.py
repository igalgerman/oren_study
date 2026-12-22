"""#5268: the one-time cleanup removes only the `Blocked by` numbers the filing tool added for a shared file or title; hand-written ones stay.
Run: python3 tools/runner/test_5268_unblock.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unblock_overlap as U

def I(n, body, title=None): return {"number": n, "title": title or f"task {n}", "body": body}
F = "edit tools/x.py"
issues = [I(1, F), I(2, "edit tools/y.py"),
    I(10, f"Blocked by: #1\n\n{F}"),                                    # tool-written
    I(11, f"Blocked by: #1, #2\n\n{F}"),                                # #2 shares nothing: that number stays
    I(12, f"{F}\n\nBlocked by: #1"),                                    # not the top line: by hand
    I(13, f"Blocked by: #1 (needs its new field)\n\n{F}"),              # words on the line: by hand
    I(14, f"Blocked by: #2, #1\n\n{F}"),                                # not ascending: by hand
    I(15, f"Blocked by: #1\n\n{F}\nBuilds on #1."),                     # the body names it again: a real dependency
    I(16, f"Blocked by: #1\n\n{F}"),                                    # a comment confirms the dependency
    I(17, "Blocked by: #999\n\n" + F),                                  # a closed number is not ours (blocker hygiene)
    I(18, "Blocked by: #20\n\nnothing", "Rocket mission sound louder"), I(20, "nothing", "Rocket mission sound louder"),      # title words only
]
comments = {10: ["Runner: started (pack lane)."], 16: ["This really depends on #1: it needs the new table."]}
got = U.added_for_overlap(issues, lambda n: comments.get(n, []))
assert got == {10: [1], 11: [1], 18: [20]}, got

# apply: the live body is read again, only those numbers leave, one note per issue
writes, notes = {}, []
live = {10: f"Blocked by: #1\n\n{F}", 11: f"Blocked by: #1, #2\n\n{F}", 18: "Blocked by: #20\n\nnothing"}
done = U.apply(got, live.get, lambda n, b: writes.update({n: b}) or True, lambda n, t: notes.append(n))
assert done == [10, 11, 18] and writes[10].strip() == F and writes[11].startswith("Blocked by: #2\n") and notes == [10, 11, 18], (done, writes, notes)
print("ok")
