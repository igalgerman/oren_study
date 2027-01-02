#!/usr/bin/env python3
"""#4340 (factory 10x step 5a): the split rule at plan or filing time. A task whose estimated change is above about MAX_LINES (150, #6814; was 200) changed lines is split into
ceil(est / 150) issues of at most about 150 lines each, in order: its Acceptance points are dealt out in their own order, part k says `Blocked by: #<part k-1>`.
With `--after-first` (#6814) every later part waits only for part 1, the shared part, so the rest runs in parallel. Every part gets the line `Size: ~N lines`, the estimate batch_plan.py packs by.
A task expected to change more than MAX_FILES (10)
files is split the same way (ceil(files / 10), `--files N`; #5282).
A task that cannot be split files as one issue with ONE line `Cannot split: <why>`. Why 150 (#6814): of 183 small tasks merged 27-31 Dec 2026, 24% went back for a fix under 50 lines, 28% at 50-150, 49% at 150-400, 83% above. Before that, 200: first-pass rate by PR size was 72% under 50 lines, 57% for 50-150,
56% for 150-300, 41% for 300-600 and 0 of 3 above 600 (reports/factory-10x-analysis.md, change 4). The written rule: docs/agents/models.md "Size rule".
Pure code, no AI. Measure (after 14 days): `python3 tools/runner/split_plan.py measure [--days 14]` prints the first-pass rate by size bucket and the share of
worker PRs above MAX_LINES lines, read from the journal (work_merged `lines` = the size field; the first review verdict of the task). The quality guard (weighted M per
merged feature must not rise) is the KPI of step 1, not repeated here.
Plan: `python3 tools/runner/split_plan.py plan --title T --est 450 [--files 14] [--after-first] --point "..." [--point ...] [--cannot-split "why"] [--file]` prints the parts; --file files them
in order through tools/file.py (each one's number goes into the next one's Blocked by line); if file.py refuses a later part, it prints the numbers already filed
(#4950) so they are not orphaned, and exits 1."""
import argparse, json, math, os, re, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent

MAX_LINES = 150     # #6814 (was 200); batch_plan.py joins small tasks up to the same number
SIZE_LINE = re.compile(r"(?im)^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?Size:(?:\*\*)?[ \t]*(?:about[ \t]+)?~?[ \t]*(?:\d[\d,]*[ \t]*(?:-|to)[ \t]*~?)?(\d[\d,]{0,6})[ \t]+(?:changed[ \t]+)?lines\b")   # a range counts as its upper end
MAX_FILES = 10      # #5282: the same number the pre-check counts (precheck.MAX_FILES)
BUCKETS = ((50, "<50"), (150, "50-150"), (300, "150-300"), (600, "300-600"), (None, ">600"))
FIRST_PASS = {"pass", "notes", "purple", "approve"}   # #4950: PURPLE = an owner question, nothing wrong in the code

def size_line(est): return f"Size: ~{int(est)} lines"

def est_of(body):
    """Pure (#6814): the estimate of the task's own `Size: ~N lines` line (the last one counts), None without one."""
    got = SIZE_LINE.findall(body or "")
    return int(got[-1].replace(",", "")) if got else None

def merged_est(n, items):
    """Pure (#6814): {"est": N} for the merged event, from the already cached issue list (no read); {} when the task or its line is not there. Never raises."""
    try: est = next((est_of(i.get("body")) for i in items or [] if i.get("number") == n), None)
    except Exception: est = None
    return {} if est is None else {"est": est}

def split(title, points, est_lines, cannot_split=None, max_lines=MAX_LINES, est_files=0, after_first=False):
    """-> [{title, acceptance, est_lines, blocked_by (index of the part before, 1-based; None for the first; after_first: always 1)}, ...]. cannot_split = the one-line reason to keep it whole."""
    pts = [str(p).strip() for p in points or [] if str(p).strip()]
    est = max(0, int(est_lines or 0))
    files = max(0, int(est_files or 0))
    k = max(1, math.ceil(est / max_lines), math.ceil(files / MAX_FILES))
    if cannot_split is not None:
        why = str(cannot_split).strip()
        if not why or "\n" in why: raise ValueError("Cannot split: the reason must be one non-empty line")
        return [{"title": title, "acceptance": pts, "est_lines": est, "blocked_by": None, "cannot_split": why}]
    if k == 1: return [{"title": title, "acceptance": pts, "est_lines": est, "blocked_by": None}]
    if len(pts) < k:
        raise ValueError(f"{est} lines and {files} files need {k} parts but there are {len(pts)} Acceptance points: split the points, or give a one-line reason (Cannot split: ...)")
    per, extra = divmod(len(pts), k)
    lines_per, lines_extra = divmod(est, k)
    out, i = [], 0
    for j in range(k):
        n = per + (1 if j < extra else 0)
        out.append({"title": f"{title} (part {j + 1} of {k})", "acceptance": pts[i:i + n], "est_lines": lines_per + (1 if j < lines_extra else 0),
                    "blocked_by": (1 if after_first else j) if j else None, **({"est_files": files // k + (j < files % k)} if files else {})})
        i += n
    return out

def body_of(part, k, total, blocked_num=None, intro=""):
    """The issue body of one part. blocked_num = the real number of the part it waits for."""
    b = (intro.strip() + "\n\n") if intro and intro.strip() else ""
    if total > 1: b += f"Part {k} of {total} (split rule #4340: at most about {MAX_LINES} changed lines and {MAX_FILES} files each; estimate {part['est_lines']}).\n\n"
    if part.get("cannot_split"): b += f"Cannot split: {part['cannot_split']}\n\n"
    b += "## Acceptance\n" + "\n".join(f"- {a}" for a in part["acceptance"]) + "\n"
    if part["est_lines"]: b += f"\n{size_line(part['est_lines'])}\n"
    if blocked_num: b += f"\nBlocked by: #{blocked_num}\n"
    return b

class PartialFiling(Exception):
    """#4950: a later part was refused; .filed = the numbers already filed, .part = the 1-based part that failed."""
    def __init__(self, filed, part, total, cause):
        self.filed, self.part = filed, part
        done = " ".join(f"#{n}" for n in filed) or "none"
        super().__init__(f"filing stopped at part {part} of {total} ({cause}); already filed: {done}")

def file_parts(parts, file_fn, intro=""):
    """File the parts in order with file_fn(title, body) -> issue number; each part's Blocked by line names the number of the part it waits for. -> the numbers.
    A part that fails raises PartialFiling naming the numbers filed before it."""
    nums = []
    for k, p in enumerate(parts, 1):
        prev = nums[p["blocked_by"] - 1] if p.get("blocked_by") else None
        try: nums.append(file_fn(p["title"], body_of(p, k, len(parts), prev, intro)))
        except (Exception, SystemExit) as e: raise PartialFiling(list(nums), k, len(parts), str(e).strip()[-300:]) from e
    return nums

# ---------- the measure ----------
def bucket(lines):
    for top, name in BUCKETS:
        if top is None or lines < top: return name

def _task(e):
    t = e.get("task")
    try: return int(t)
    except (TypeError, ValueError): return None

def measure(events):
    """events: journal events (oldest first). -> {prs, above, share_above, est_n, est_ratio (#6814: median of real lines / estimate), buckets: {name: {n, first_pass}}}. A task without a size, or without a first review, is left out of that count.
    Backfilled review_done events (journal_merges.backfill_reviews: review_log rows have a pr, no task) carry no task, so they are left out too (#4950)."""
    size, first, est = {}, {}, {}
    for e in events:
        n, d = _task(e), e.get("detail") or {}
        if n is None: continue
        if e.get("event") == "work_merged" and isinstance(d.get("lines"), int) and not isinstance(d.get("lines"), bool): size[n] = d["lines"]
        if e.get("event") == "work_merged" and n in size and isinstance(d.get("est"), int) and d["est"] > 0: est[n] = size[n] / d["est"]
        if e.get("event") == "work_merged": continue
        if e.get("event") == "review_done" and d.get("kind", "review") == "review" and n not in first: first[n] = d.get("verdict") in FIRST_PASS
    b = {name: {"n": 0, "first_pass": 0} for _, name in BUCKETS}
    for n, lines in size.items():
        if n not in first: continue
        x = b[bucket(lines)]; x["n"] += 1; x["first_pass"] += int(first[n])
    above = sum(1 for v in size.values() if v > MAX_LINES)
    return {"prs": len(size), "above": above, "share_above": round(above / len(size), 3) if size else None, "est_n": len(est), "est_ratio": round(sorted(est.values())[len(est) // 2], 2) if est else None, "buckets": {k: v for k, v in b.items() if v["n"]}}

def measure_line(m):
    parts = [f"{k} {round(100 * v['first_pass'] / v['n'])}% (n={v['n']})" for k, v in m["buckets"].items()]
    share = "n/a" if m["share_above"] is None else f"{round(100 * m['share_above'])}%"
    return f"SPLIT #4340: first-pass by size: {', '.join(parts) or 'no data'}; PRs above {MAX_LINES}: {share} ({m['above']} of {m['prs']})" + (f"; real size / estimate, median {m['est_ratio']} (n={m['est_n']})" if m.get("est_n") else "")

def _file_via_tool(title, body):
    r = subprocess.run([sys.executable, str(HERE.parent / "file.py"), "issue", "--title", title, "--body", body, "--creator", "groomer", "--wait"], capture_output=True, text=True, encoding="utf-8",
                       creationflags=0x08000000 if os.name == "nt" else 0)   # #1861: no console window
    m = re.search(r"/issues/(\d+)", r.stdout or "")
    if r.returncode or not m: raise RuntimeError(f"filing failed: {(r.stderr or r.stdout)[-300:]}")
    return int(m.group(1))

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--title", required=True); p.add_argument("--est", type=int, required=True); p.add_argument("--files", type=int, default=0)
    p.add_argument("--point", action="append", default=[]); p.add_argument("--cannot-split"); p.add_argument("--after-first", action="store_true"); p.add_argument("--intro", default=""); p.add_argument("--file", action="store_true")
    q = sub.add_parser("measure"); q.add_argument("--days", type=float, default=14)
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        try: parts = split(a.title, a.point, a.est, a.cannot_split, est_files=a.files, after_first=a.after_first)
        except ValueError as e: print(e, file=sys.stderr); return 2
        if not a.file: print(json.dumps(parts, ensure_ascii=False, indent=1)); return 0
        try: nums = file_parts(parts, _file_via_tool, a.intro)
        except PartialFiling as e: print(e, file=sys.stderr); return 1
        print(" ".join(f"#{n}" for n in nums)); return 0
    import factory_journal as J
    since = time.time() - a.days * 86400
    ev = [e for e in J.read(since=since) if e.get("event") in ("work_merged", "review_done")]
    print(measure_line(measure(sorted(ev, key=lambda e: e.get("ts", 0))))); return 0

if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    sys.exit(main())
