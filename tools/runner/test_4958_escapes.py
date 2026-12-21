"""#4958: the escape proxy (a merge followed within 24 h by a new start / review_fix / resolve on the same issue, or by a revert commit that names it),
the 7-day rate next to the send-back rate with the 9-15 Dec baseline, and the plain line "no further review cut" when the rate is above it.
Run: python3 tools/runner/test_4958_escapes.py"""
import os, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import causes as CA

H = 3600; T = 1_000_000
ev = [
    {"event": "merged", "issue": 1, "ts": T}, {"event": "start", "issue": 1, "ts": T - 2 * H},       # 1: clean merge (the start is BEFORE the merge)
    {"event": "merged", "issue": 2, "ts": T + H}, {"event": "start", "issue": 2, "ts": T + 5 * H},    # 2: escape by a restart 4 h later
    {"event": "merged", "issue": 3, "ts": T + 2 * H},                                                  # 3: escape by a revert commit that names it
    {"event": "merged", "issue": 4, "ts": T + 3 * H}, {"event": "review_fix", "issue": 4, "ts": T + 3 * H + 25 * H},   # 4: fix only after 25 h: clean
    {"event": "merged", "issue": 5, "ts": T + 4 * H}, {"event": "worker_done", "issue": 5, "ts": T + 5 * H},          # 5: other events do not count
    {"event": "merged", "issue": 6, "ts": T + 6 * H}, {"event": "resolve", "issue": 6, "ts": T + 7 * H},              # 6: escape by a resolve
    {"event": "merged", "issue": 7, "ts": T + 100 * H},                                                                # 7: outside the window
]
rv = [{"ts": T + 2 * H + 600, "subject": 'Revert "Fix the thing #3 (#4999)"'},
      {"ts": T + 3 * H + 600, "subject": "Not a revert: fix #5"},                # no Revert prefix: ignored
      {"ts": T + 4 * H + 600, "subject": 'Revert "Other #7 (#5000)"'}]           # names 7, but 7 merges later (and outside the window)
r = CA.escapes(ev, T, T + 50 * H, rv)
assert (r["count"], r["total"], r["rate"], r["prs"]) == (3, 6, 50.0, [2, 3, 6]), r
r0 = CA.escapes(ev, T, T + 50 * H)            # no revert list given: the revert escape (3) is not seen
assert r0["prs"] == [2, 6] and r0["total"] == 6, r0
assert CA.escapes([], 0, 10) == {"count": 0, "total": 0, "rate": None, "prs": []}
n = CA.escapes_now(ev, T + 123 * H, rv)      # until = now-24h = T+99h: merge 7 (T+100h) has not had its 24 h yet
assert n["total"] == 6, n

# the report text: rate and baseline always; the rule line only above the baseline
hi = CA.escape_text(r)
assert "escapes 7 d: 3 of 6 merges (50.0%), baseline 9-15 Dec 10.7%" in hi and hi.endswith("no further review cut while the escape rate is above the baseline"), hi
lo = CA.escape_text({"count": 12, "total": 150, "rate": 8.0, "prs": []})
assert "8.0%" in lo and "10.7%" in lo and "no further review cut" not in lo, lo
assert "no further review cut" not in CA.escape_text({"count": 16, "total": 150, "rate": 10.7, "prs": []}), "at the baseline is not above it"
assert "no merges to count" in CA.escape_text(CA.escapes([], 0, 1)) and "not measured" not in CA.escape_text(None)

# next to the send-back rate
t = CA.sent_text(1, 2, CA.sent_split([]), skips=CA.skip_split([]), esc=r)
assert t.startswith("sent back 1 of 2 (") and "reviews skipped 0" in t and "escapes 7 d: 3 of 6 merges" in t, t
assert "escapes" not in CA.sent_text(1, 2, CA.sent_split([])), "no esc argument: the old line"
print("OK")
