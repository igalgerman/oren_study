"""#1667: a merged PR whose issue leaves a step only the owner can do becomes a card in the owner to-do list + ONE notice.
Marker (any one): a line `OWNER-ACTION: <plain words>` in the PR body or the linked issue body/comments (optional line `OWNER-SCRIPT: <path>`),
or the label `owner-action` (title = the issue title). No marker = no card. The key is per issue (`oa-<issue>`), so a second merge event,
a re-scan or a duplicate PR for the same step never makes a second card or a second notice (#1664).
CLI: python tools/runner/owner_action.py scan [--days N]   (N=2 back-checks the last two days)"""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import owner_todo as OT, console_mirror as CM

MARK = re.compile(r"^\s*OWNER-ACTION:\s*(.+?)\s*$", re.M)
SCRIPT = re.compile(r"^\s*OWNER-SCRIPT:\s*(\S+)\s*$", re.M)
LABEL = "owner-action"
REF = re.compile(r"(?:fixes|closes|resolves)\s+(?:[\w.-]+/[\w.-]+)?#(\d+)", re.I)

def marker(texts, labels=(), fallback_title=""):
    """-> (words, script) or None. texts = PR body, issue body, issue comments (data only: just the two marker lines are read)."""
    words = script = None
    for t in texts:
        m = MARK.search(t or "")
        if m and not words: words = m.group(1)
        s = SCRIPT.search(t or "")
        if s and not script: script = s.group(1)
    if not words and LABEL in labels: words = fallback_title or "צעד שרק הבעלים יכול לעשות"
    return (words, script) if words else None

def card(project, repo, issue, words, script=None):
    steps = [words] + ([f"להריץ את הסקריפט: {script}"] if script else [])
    return OT.build(project, repo, issue, words, steps, kind="step", slug=f"oa-{issue}")

def scan(c, repo, project, ctx_gh, since_days=1, send=None, now=None):
    """Merged PRs of the last since_days -> cards. -> {'added': n, 'exists': n, 'none': n}. One notice per NEW card."""
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d", time.gmtime(now - since_days * 86400))
    rc, d = ctx_gh(f"search/issues?q=repo:{repo}+is:pr+is:merged+merged:>={day}&per_page=100")
    n = {"added": 0, "exists": 0, "none": 0}
    if rc or not isinstance(d, dict): return n
    for pr in d.get("items", []):
        issues = {int(x) for x in REF.findall(pr.get("body") or "")}
        texts, labels, title, issue = [pr.get("body") or ""], [l.get("name") for l in pr.get("labels") or []], pr.get("title") or "", None
        for i in sorted(issues)[:1]:
            rc2, iss = ctx_gh(f"repos/{repo}/issues/{i}")
            if not rc2 and isinstance(iss, dict):
                issue = i; texts.append(iss.get("body") or ""); labels += [l.get("name") for l in iss.get("labels") or []]; title = iss.get("title") or title
                rc3, cm = ctx_gh(f"repos/{repo}/issues/{i}/comments?per_page=100")
                if not rc3 and isinstance(cm, list): texts += [x.get("body") or "" for x in cm]
        mk = marker(texts, labels, title)
        if not mk: n["none"] += 1; continue
        it = card(project, repo, issue or pr.get("number"), *mk)
        r = OT.add(c, it, OT.Ctx(gh=ctx_gh))
        if r == "added":
            n["added"] += 1
            if send: send("➕ צעד שמחכה לך אחרי מיזוג: " + it["title_he"])
        else: n["exists"] += 1
    return n

def tick(c=None, send=None, now=None):
    """Watchdog hook. -> True when something failed. Never raises."""
    try:
        c = c or CM.conf()
        if not c: return False
        if send is None:
            import owner_push; send = owner_push.send
        for project, repos in OT.projects().items():
            for repo in repos[:1]: scan(c, repo, project, OT._gh, send=send, now=now)
        return False
    except Exception as e:
        CM.log(f"owner_action failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    c = CM.conf()
    if not c: sys.exit("no ~/.oren/console.json")
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 1
    for project, repos in OT.projects().items():
        for repo in repos[:1]: print(project, repo, scan(c, repo, project, OT._gh, since_days=days))
