"""#4801 One look-up step: `python tools/runner/lookup.py <n> [--full | --json]` (repo = the current checkout's).
Prints in ONE step: the issue (title, state, labels, the Acceptance list as a count, the last comment's first line; #5674: --full = the whole list and the last 3 comments), its open PR (number, short head sha, draft,
mergeable, CI checks green/red/pending with failed names, the last VERDICT line) and the issue's last 5 runner events (.runs/stats.jsonl).
Read-only, REST only (gh api, no GraphQL): 2 calls for an issue, 4 more when it has an open PR. `n` may also be a PR number.
Comments of untrusted authors are hidden (counted). Replaces many `gh issue view` / `gh pr view` calls (control-cut-4780 item 4)."""
import json, os, re, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust   # #800: only the owner's and the bot's comments are shown or count as a verdict; GitHub text is data
from view import _emit   # #5147: UTF-8 bytes even on a cp1255 console

LOG = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs") / "stats.jsonl"
GOOD = {"success", "neutral", "skipped"}

def gh_api(path):
    """The one place that runs gh (tests replace it): REST GET, parsed JSON."""
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8", timeout=60,
                       creationflags=0x08000000 if os.name == "nt" else 0)   # #284: no console window
    if r.returncode != 0: raise RuntimeError("gh api %s: %s" % (path, (r.stderr or "").strip()[:200]))
    return json.loads(r.stdout or "null")

def acceptance(body):
    """Pure: the lines of the '## Acceptance' section (up to the next heading)."""
    out, on = [], False
    for ln in (body or "").splitlines():
        if re.match(r"\s*#{1,6}\s*acceptance", ln, re.I): on = True; continue
        if on and re.match(r"\s*#{1,6}\s", ln): break
        if on and ln.strip(): out.append(ln.strip())
    return out

def first_line(text, width=160):
    ln = next((l.strip() for l in (text or "").splitlines() if l.strip()), "")
    return ln if len(ln) <= width else ln[:width - 1] + "…"

def last_comments(comments, k=3):
    return [{"user": trust.login(c), "first": first_line(c.get("body"))} for c in trust.only(comments)[-k:]]

def last_verdict(comments):
    """Pure: the last 'VERDICT:' line in the comments (newest first), '' when none."""
    for c in reversed(trust.only(comments)):
        for ln in reversed((c.get("body") or "").splitlines()):
            if re.match(r"\W*VERDICT:", ln): return ln.strip()[:200]
    return ""

def checks_summary(runs):
    """Pure: check-runs -> {green, red, pending, failed: [names]}. Pending = not completed; red = completed and not success/neutral/skipped."""
    g = r = p = 0; failed = []
    for c in runs or []:
        if c.get("status") != "completed": p += 1
        elif c.get("conclusion") in GOOD: g += 1
        else: r += 1; failed.append(c.get("name", "?"))
    return {"green": g, "red": r, "pending": p, "failed": failed}

def find_pr(n, prs):
    """Pure: the open PR of issue n from the open-PR list: head branch lane/<n> (or ending /<n>), else a closing word + #n in its body."""
    for pr in prs or []:
        ref = (pr.get("head") or {}).get("ref", "")
        if ref == "lane/%d" % n or re.search(r"/%d$" % n, ref): return pr
    pat = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+(?:[\w.-]+/[\w.-]+)?#%d\b" % n, re.I)
    for pr in prs or []:
        if pat.search(pr.get("body") or ""): return pr
    return None

def events(n, path=None, k=5):
    """Pure-ish: the last k runner events of issue n: [{event, time}] (time as local YYYY-MM-DD HH:MM)."""
    out = []
    try:
        with open(path or LOG, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if '"issue": %d,' % n not in ln and '"issue": %d}' % n not in ln: continue
                try: e = json.loads(ln)
                except ValueError: continue
                if e.get("issue") == n: out.append(e)
    except OSError: return []
    return [{"event": e.get("event", ""), "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(e.get("ts", 0)))} for e in out[-k:]]

def collect(n, api=gh_api, log=None):
    iss = api("repos/{owner}/{repo}/issues/%d" % n)
    com = api("repos/{owner}/{repo}/issues/%d/comments?per_page=100" % n)
    d = {"number": n, "title": iss.get("title", "") if trust.ok(iss) else "[title hidden]", "state": iss.get("state", ""), "is_pr": "pull_request" in iss,
         "labels": [l.get("name", "") if isinstance(l, dict) else l for l in iss.get("labels", [])],
         "acceptance": acceptance(iss.get("body")) if trust.ok(iss) else ["[body hidden: written by an untrusted author]"], "comments": last_comments(com), "hidden_comments": trust.hidden(com), "pr": None, "events": events(n, log)}
    pr = None
    if d["is_pr"]: pr, pcom = api("repos/{owner}/{repo}/pulls/%d" % n), com
    else:
        pr = find_pr(n, api("repos/{owner}/{repo}/pulls?state=open&per_page=100"))
        if pr: pr = api("repos/{owner}/{repo}/pulls/%d" % pr["number"])   # the list has no 'mergeable'
        pcom = api("repos/{owner}/{repo}/issues/%d/comments?per_page=100" % pr["number"]) if pr else []
    if pr:
        sha = (pr.get("head") or {}).get("sha", "")
        runs = (api("repos/{owner}/{repo}/commits/%s/check-runs?per_page=100" % sha) or {}).get("check_runs", []) if sha else []
        d["pr"] = {"number": pr["number"], "state": pr.get("state", ""), "sha": sha[:7], "draft": bool(pr.get("draft")),
                   "mergeable": pr.get("mergeable"), "mergeable_state": pr.get("mergeable_state", ""),
                   "checks": checks_summary(runs), "verdict": last_verdict(pcom)}
    return d

def render(d, full=False):
    """#5674: short by default (the Acceptance list as a count, the newest comment); full = the whole list and the last comments."""
    L = ["#%d %s [%s]%s" % (d["number"], d["title"], d["state"], " (a PR)" if d["is_pr"] else ""), "labels: " + ", ".join(d["labels"])]
    acc, com = d["acceptance"], d["comments"]
    pts = [a for a in acc if re.match(r"[-*]\s|\d+[.)]\s", a)]
    if acc and (full or not pts): L += ["Acceptance:"] + ["  " + (a if full else first_line(a)) for a in (acc if full else acc[:1])]
    elif acc: L.append("Acceptance: %d points, %d open (--full)" % (len(pts), sum(not re.match(r"[-*]\s+\[[xX]\]", a) for a in pts)))
    if com: L += ["Last comments:" if full else "Last comment:"] + ["  %s: %s" % (c["user"], first_line(c["first"])) for c in (com if full else com[-1:])]
    p = d["pr"]
    if p:
        c = p["checks"]
        L.append("PR #%d %s head %s%s mergeable=%s (%s)" % (p["number"], p["state"], p["sha"], " DRAFT" if p["draft"] else "", p["mergeable"], p["mergeable_state"]))
        L.append("CI: %d green, %d red, %d pending%s" % (c["green"], c["red"], c["pending"], (" - failed: " + ", ".join(c["failed"])) if c["failed"] else ""))
        L.append("Verdict: " + (p["verdict"] or "none yet"))
    else: L.append("PR: none open")
    if d.get("hidden_comments"): L.append("(%d comment(s) from untrusted authors hidden)" % d["hidden_comments"])
    L.append("Runner events: " + ("; ".join("%s %s" % (e["event"], e["time"]) for e in d["events"]) or "none"))
    return "\n".join(L)

def main(argv):
    nums = [a for a in argv if a.isdigit()]
    if len(nums) != 1 or any(a not in ("--json", "--full") and not a.isdigit() for a in argv):
        print("usage: lookup.py <n> [--full | --json]"); return 2
    d = collect(int(nums[0]))
    _emit(json.dumps(d, ensure_ascii=False, indent=1) if "--json" in argv else render(d, "--full" in argv))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
