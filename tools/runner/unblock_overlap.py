"""#5268, one time: take back the `Blocked by` numbers the filing tool added only because two issues shared a file or title words.
  python3 tools/runner/unblock_overlap.py           dry run: lists them, changes nothing
  python3 tools/runner/unblock_overlap.py --apply   removes them, one short note per issue (the note names the numbers, so it can be undone)
A number is taken back only when the line has the tool's exact shape (top line of the body, numbers ascending, nothing else, then a blank line),
the two issues share a file or title words, and neither the rest of the body nor a comment speaks of it as a dependency."""
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import churn, blocker_hygiene as BH

TOOL_LINE = re.compile(r"\ABlocked by: (#\d+(?:, #\d+)*)\r?\n\r?\n")      # what with_blocked_by (#2052) wrote
DEPENDS = re.compile(r"block|depend|needs?\b|waits?\b|after\b|before\b|first\b|builds? on|תלוי|אחרי", re.I)

def tool_numbers(body):
    m = TOOL_LINE.match(body or "")
    nums = [int(x) for x in re.findall(r"\d+", m[1])] if m else []
    return nums if nums == sorted(set(nums)) else []

def spoken_of(n, b, body, comments):
    ref = re.compile(rf"(?:#|\bissue ){b}\b")
    rest = TOOL_LINE.sub("", body or "", count=1)
    return bool(ref.search(rest)) or any(ref.search(l) and DEPENDS.search(l) and not l.startswith("Runner:") for c in comments for l in (c or "").splitlines())

def added_for_overlap(open_issues, comments_of):
    """-> {issue: [numbers to take back]}; open_issues = dicts number/title/body, comments_of(n) -> [comment texts]."""
    by = {i["number"]: i for i in open_issues}; out = {}
    for n, i in sorted(by.items()):
        body = i.get("body") or ""
        nums = [b for b in tool_numbers(body) if b in by and b != n]
        if not nums: continue
        near = set(churn.overlaps(i.get("title", ""), TOOL_LINE.sub("", body, count=1), [by[b] for b in nums]))
        cs = comments_of(n) if near else []
        got = [b for b in nums if b in near and not spoken_of(n, b, body, cs)]
        if got: out[n] = got
    return out

def apply(found, read_body, write_body, note):
    """read_body(n) -> the LIVE body; only the found numbers leave it. -> the issues changed."""
    done = []
    for n, nums in sorted(found.items()):
        body = read_body(n)
        new, gone = BH.strip_closed(body, set(nums) & set(tool_numbers(body)))
        if not gone or not write_body(n, new.lstrip("\r\n")): continue
        note(n, f"Removed {', '.join(f'#{b}' for b in gone)} from the 'Blocked by' line: it was added only for a shared file or title; two tasks on one file still never run at once (#5268). To undo, add the line back.")
        done.append(n)
    return done

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False); ap.add_argument("--apply", action="store_true")
    o = ap.parse_args(argv)
    import file as F, projects
    repo = projects.get(projects.load()["default"])["repo"]
    def api(*args):
        r = F.gh(["api", *args], capture_output=True, text=True)
        if r.returncode: raise SystemExit(f"gh api failed: {(r.stderr or '').strip()[:200]}")
        return json.loads(r.stdout or "null")
    def pages(path):
        out, p = [], 1
        while True:
            got = api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={p}"); out += got; p += 1
            if len(got) < 100: return out
    opn = [i for i in pages(f"repos/{repo}/issues?state=open") if "pull_request" not in i]
    found = added_for_overlap(opn, lambda n: [c.get("body") or "" for c in pages(f"repos/{repo}/issues/{n}/comments")])
    for n, nums in found.items(): print(f"#{n}: {', '.join(f'#{b}' for b in nums)}")
    print(f"{len(found)} issues, {sum(map(len, found.values()))} numbers" + ("" if o.apply else " (dry run, nothing changed)"))
    if o.apply:
        done = apply(found, lambda n: api(f"repos/{repo}/issues/{n}").get("body"), lambda n, b: bool(api("-X", "PATCH", f"repos/{repo}/issues/{n}", "-f", f"body={b}")),
                     lambda n, t: api("-X", "POST", f"repos/{repo}/issues/{n}/comments", "-f", f"body={t}"))
        print(f"changed {len(done)}: {done}")
    return 0

if __name__ == "__main__": sys.exit(main())
