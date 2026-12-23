"""#5060: a NEW merge-OK card is on the needs-you list within 2 minutes of its record (fresh_pass, once a minute, before the mirror pass has pushed it); a merged PR's card leaves at once;
a card the mirror lists by itself is not doubled. Run: python3 tools/runner/test_fresh_card_5060.py"""
import json, os, sys, tempfile, time
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Qqdummyname"
from pathlib import Path
sys.argv.append("--dry-run")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, console_mirror as CM, owner_q as OQ, modcache as MC, ghcache
NOW = time.time(); HEAD = "a" * 40
iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - s))
card = lambda k, pr: {"key": k, "text": f"אישור מיזוג: PR #{pr} https://github.com/{R.REPO}/pull/{pr}\n<!-- merge-ok PR #{pr} head {HEAD} -->", "en": "", "window": f"#{pr}", "url": "u", "at": iso(30), "gates": []}
OQ.answered_elsewhere = lambda k: False; OQ.queued_keys = lambda: set()
CM._save({"listed": MC.qs_of([card("old", 1)]), "listed_at": NOW})
OQ.open_list = lambda: [card("old", 1), card("new", 5062), {"key": "q", "text": "a question", "en": "", "window": "#2", "url": "u", "at": iso(5), "gates": []}]
assert CM.fresh_pass(NOW) is True
assert [q["key"] for q in CM.listed_snapshot(NOW + 10)] == ["old", "new"], "the new merge card is listed 10 s later, a plain question waits for the mirror pass"
assert CM.fresh_pass(NOW + 30) is False, "at most once a minute"
# the mirror pass lists it: no double
CM._save({"listed": MC.qs_of([card("old", 1), card("new", 5062)]), "listed_at": NOW + 100})
assert [q["key"] for q in CM.listed_snapshot(NOW + 110)] == ["old", "new"]
# a kept card is dropped after FRESH_KEEP_S; a merged PR's card leaves at once
CM._save({"listed": MC.qs_of([card("old", 1)]), "listed_at": NOW + 290})
assert [q["key"] for q in CM.listed_snapshot(NOW + CM.FRESH_KEEP_S + 20)] == ["old"]
CM._save({"listed": MC.qs_of([card("old", 1)]), "listed_at": NOW})
ghcache.CACHE.parent.mkdir(parents=True, exist_ok=True); ghcache.CACHE.write_text(json.dumps({"ts": NOW, "prs": [{"number": 5062, "state": "MERGED", "headRefOid": HEAD}]}), encoding="utf-8")
assert [q["key"] for q in CM.listed_snapshot(NOW + 10)] == ["old"], "the PR merged: its card is gone before it was ever mirrored"
# an unreadable list reads nothing and breaks nothing
OQ.open_list = lambda: None; CM.FRESH_FILE.unlink(); assert CM.fresh_pass(NOW + 400) is False
tries = []; OQ.open_list = lambda: tries.append(1); assert CM.fresh_pass(NOW + 430) is False and not tries, "GitHub failed 30 s ago: no new try yet"
assert CM.fresh_pass(NOW + 400 + CM.FRESH_EVERY_S) is False and tries == [1], "one failed read is tried again after 1 minute (the card still shows within 2)"
assert CM.fresh_pass(NOW + 460 + CM.FRESH_EVERY_S) is False and tries == [1], "two failed reads in a row wait 5 minutes"
assert CM.fresh_pass(NOW + 460 + CM.FRESH_FAIL_S) is False and tries == [1, 1]
OQ.open_list = lambda: []; assert CM.fresh_pass(NOW + 1100) is True
OQ.open_list = lambda: None; assert CM.fresh_pass(NOW + 1200) is False
OQ.open_list = lambda: []; assert CM.fresh_pass(NOW + 1200 + CM.FRESH_EVERY_S) is True, "a good read forgets the failures"
CM.FRESH_FILE.write_text("null", encoding="utf-8"); assert CM.fresh_cards([], NOW) == [], "a file that is not a dict is no list"
print("ok")
