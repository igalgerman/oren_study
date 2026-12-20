#!/usr/bin/env python3
"""#2396: per-role, per-model tokens kept for 7 days, with cache reads and cache-hit share; shown in the usage report in one line. Synthetic rows only."""
import os
os.environ["OREN_TEST"] = "1"
import json, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_entities as U, usage_roles as UR, usage_report as UREP

# usage -> cache parts: reads, prompt = fresh input + cache writes + cache reads
assert U.cache_parts({"input_tokens": 100, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 800, "output_tokens": 50}) == (800, 1000)
assert U.cache_parts(None) == (0, 0) and U.cache_parts({"cache_read_input_tokens": "x"}) == (0, 0)

# transcript rows carry the cache numbers
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "s1.jsonl"
    f.write_text(json.dumps({"type": "assistant", "timestamp": 1000.0, "message": {"id": "m1", "model": "sonnet", "usage":
        {"input_tokens": 10, "cache_creation_input_tokens": 90, "cache_read_input_tokens": 900, "output_tokens": 5}}}) + "\n", encoding="utf-8")
    _, rows = U.parse_transcript(f)
    assert rows[0]["cache_read"] == 900 and rows[0]["prompt"] == 1000, rows

rows = [{"entity": "#12 worker", "model": "sonnet", "tokens": 1000, "cache_read": 800, "prompt": 1000},
        {"entity": "#13 worker", "model": "opus", "tokens": 500, "cache_read": 100, "prompt": 500},
        {"entity": "inspector/sub:x", "model": "sonnet", "tokens": 300, "cache_read": 0, "prompt": 300},
        {"entity": "inspector", "model": "sonnet", "tokens": 100, "cache_read": 50, "prompt": 100},
        {"entity": "#9 worker", "model": "sonnet", "tokens": 0, "proxy": True, "minutes": 12}]       # cloud proxy row: no tokens, skipped
r = UR.by_role(rows)
assert r == {"worker": {"sonnet": {"tokens": 1000, "cache_read": 800, "prompt": 1000}, "opus": {"tokens": 500, "cache_read": 100, "prompt": 500}},
             "inspector": {"sonnet": {"tokens": 400, "cache_read": 50, "prompt": 400}}}, r

with tempfile.TemporaryDirectory() as d:
    runs = Path(d)
    assert UR.load(runs) == {"days": {}} and UR.line(UR.load(runs)) == ""
    for i in range(9):      # 9 days saved: only the last 7 stay
        UR.save_day("2026-12-%02d" % (i + 1), r, runs)
    st = UR.load(runs)
    assert sorted(st["days"]) == ["2026-12-%02d" % n for n in range(3, 10)], sorted(st["days"])
    # a day is replaced, not added to (the usage tick recomputes the last 24 h every time)
    UR.save_day("2026-12-09", {"worker": {"sonnet": {"tokens": 7, "cache_read": 0, "prompt": 7}}}, runs)
    assert UR.load(runs)["days"]["2026-12-09"]["worker"]["sonnet"]["tokens"] == 7
    w = UR.week(UR.load(runs))
    assert w["worker"]["models"]["sonnet"] == 6 * 1000 + 7 and w["worker"]["models"]["opus"] == 6 * 500, w
    assert round(w["inspector"]["hit"]) == 12 and w["worker"]["cache_read"] == 6 * 900, w
    one = UR.line(UR.load(runs))
    assert "\n" not in one and one.startswith("ROLES 7d tokens (cache-hit share): worker ") and "inspector 2k (12%)" in one and "$" not in one, one
    # a corrupt or old-format file reads as empty
    (runs / UR.NAME).write_text("[1, 2]", encoding="utf-8"); assert UR.load(runs) == {"days": {}}
    (runs / UR.NAME).write_text("{bad", encoding="utf-8"); assert UR.load(runs) == {"days": {}}

# the daily usage line shows it
with tempfile.TemporaryDirectory() as d:
    runs = Path(d); UR.save_day("2026-12-05", r, runs)
    old = UREP.RUNS; UREP.RUNS = runs; told = []
    try:
        text = UREP.tick(told.append, now=time.time())
    finally: UREP.RUNS = old
    assert text and "ROLES 1d tokens" in text and told == [text] and "worker" in text, text
print("test_usage_roles OK")

# #4829: approver estimate rows are ONE role
assert UR.role_of("PR7 approver") == "approver" and UR.role_of("#7 worker") == "worker" and UR.role_of("owner-session") == "owner-session"
print("usage_roles 4829 ok")
