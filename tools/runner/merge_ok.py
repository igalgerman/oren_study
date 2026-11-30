"""#904 merge-OK for Tier R PRs (labels `no-automerge` / `owner-merge`): one owner-card item instead of the owner hunting for the PR on GitHub.
Flow: independent Opus review PASS on the head + green `tests` -> ONE owner question (card item, kind merge-ok) with the options
'מאשר מיזוג' / 'לא עכשיו'. His tap goes through the normal answer path (App only, #800): qwin.answer writes the owner-answer record on the
PR's issues. The merge (runner.merge_block, tools/runner/merge.py) lets such a PR through ONLY when an owner-answer record with the
answer 'מאשר מיזוג' exists for a merge-ok question of THIS head sha; a new head is a new question, so the gate closes again.
The labels never come off by any other path. Review and CI stay required: this only changes where the owner clicks.
Pure functions here; runner.py wires them in (merge_block, ci_integrate); qwin.py keeps these questions off pages / pushes / reminders."""
import re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

PREFIX = "אישור מיזוג"                      # the first words of every merge-ok question (qwin.is_merge_ok keys on it)
OK = "מאשר מיזוג"
LATER = "לא עכשיו"
OWNER_LABELS = ("no-automerge", "owner-merge")
MARK_RE = re.compile(r"merge-ok PR #(\d+) head ([0-9a-f]{40})")

def owner_labels(labels):
    """Pure: the Tier R labels among `labels` (names or {name:} dicts)."""
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    return [n for n in names if n in OWNER_LABELS]

def is_merge_ok(text):
    return (text or "").lstrip().startswith(PREFIX)

def question(pr, head, title, verdict, repo):
    """The question text: ONE Hebrew line (what it changes, the reviewer's verdict, the options), then the link and the machine marker of the head."""
    v = re.sub(r"^VERDICT:\s*", "", verdict or "PASS").strip()[:120]
    t = re.sub(r"\s+", " ", title or "").strip()[:100]
    return (f"{PREFIX}: PR #{pr} - {t}. בדיקה עצמאית: {v}. 1) {OK} 2) {LATER}\n"
            f"https://github.com/{repo}/pull/{pr}\nmerge-ok PR #{pr} head {head}")

CHAT_SUFFIX = " (inspector chat)"           # owner_q.gate reads a chat answer back with this suffix (#803); qwin.chat_answer allows only the two options here

def plain_answer(a):
    """Pure (#1299): an answer without the read-back suffix of the inspector chat, so a chat OK equals OK."""
    return a[:-len(CHAT_SUFFIX)] if a.endswith(CHAT_SUFFIX) else a

def gate_open(pr, head, issues, ics_by_issue, qcs, answers):
    """Pure: True when EVERY issue of the PR has the owner's answer 'מאשר מיזוג' to a merge-ok question of exactly this head.
    ics_by_issue {n: comments of issue n}; qcs = the question comments; answers(n, ics, qcs) -> owner_q.gate (the answers to the questions about n)."""
    if not issues or not re.fullmatch(r"[0-9a-f]{40}", head or ""): return False
    mine = [c for c in qcs or [] if (m := MARK_RE.search(c.get("body") or "")) and m[1] == str(pr) and m[2] == head]
    if not mine: return False
    return all(OK in [plain_answer(a) for a in answers(n, ics_by_issue.get(n), mine)] for n in issues)

def gate_state(pr, head, issues, read=None):
    """'open' | 'closed' | 'error' (unreadable): reads the questions issue and each issue of the PR (owner_q, retried like every gate read)."""
    import owner_q as OQ
    read = read or OQ.gate_read
    ics, qcs = {}, None
    for n in issues:
        i, q = read(n)
        if i is None or q is None: return "error"
        ics[n], qcs = i, q
    return "open" if gate_open(pr, head, issues, ics, qcs, OQ.gate) else "closed"

def ensure_item(pr, issues, head, title, verdict, repo, post=None):
    """Post the merge-ok question once per (issue, head). The caller calls this ONLY with a review PASS on `head` and green tests.
    owner_q.post de-duplicates by window+question and the head is in the question, so a second call adds nothing."""
    import owner_q as OQ
    if not issues: return None
    return (post or OQ.post)(f"#{issues[0]}", question(pr, head, title, verdict, repo), gates=tuple(issues))
