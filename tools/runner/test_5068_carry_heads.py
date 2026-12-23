"""#5068 (pure): the watchdog's main-only carry step remembers each PR head at once, so a pass that is cut off never starts over, and never marks a head it could not ask.
Run: python3 tools/runner/test_5068_carry_heads.py"""
import os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-test-"))
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_cut as RC

PRS = [{"number": n, "headRefOid": f"{n:040x}"} for n in range(1, 11)] + [{"number": 11, "headRefOid": "d" * 40, "isDraft": True}, {"number": 12, "headRefOid": ""}]
disk, asked, cut = {}, [], {"at": None}
def save(s): disk.clear(); disk.update(s)
def cancelled(): return cut["at"] is not None and len(asked) >= cut["at"]
def skip(n, sha): asked.append(n); return "" if cancelled() else ("main-merge" if n == 3 else "")
def one(limit=6, prs=PRS): return RC.carry_new_heads(prs, dict(disk), skip, save, cancelled, lines.append, limit)

lines = []
assert one() == [1, 2, 3, 4, 5, 6] and len(disk) == 6 and len(lines) == 1 and "PR #3" in lines[0], (disk, lines)      # at most 6 a pass
assert one() == [7, 8, 9, 10] and one() == [], asked                                                                    # the rest, then nothing: each head once; a draft and a PR with no head never
assert asked == list(range(1, 11)), asked
disk.clear(); asked.clear(); cut["at"] = 3                                                                               # cut off while head 3 is asked: 1 and 2 are kept, 3 is NOT marked
assert one() == [1, 2] and set(disk) == {"1", "2"}, disk
cut["at"] = None; asked.clear(); assert one() == [3, 4, 5, 6, 7, 8], asked                                                # the next pass goes on where it stopped
new = [{**PRS[0], "headRefOid": "f" * 40}, *PRS[1:9]]; one(prs=new); asked.clear()
assert disk["1"] == "f" * 40 and "10" not in disk and one(prs=new) == [] and not asked, disk                             # a new head is asked again; a PR that is gone is forgotten
print("ok #5068 carry heads: each head once, saved at once, a cut pass goes on where it stopped")
