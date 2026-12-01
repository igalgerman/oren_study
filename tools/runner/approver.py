"""#1607 agent merge approval: a SEPARATE Opus run (the approver, not the reviewer) approves a Tier R / owner-merge PR instead of the owner,
UNLESS the PR is one the owner still decides (`needs_owner`). Owner decision 1 Dec 2026 (option 1 of 3); he accepted that a bad change to
checks or deploy could merge without him seeing it.
THE RULE (deterministic, from the PR's files/labels/patches, NEVER from a comment): the owner still decides when ANY of
  - the PR touches the approval rules themselves (APPROVAL_PATHS: merge guard, approver, merge-OK, owner questions and answer recording, the Tier R list),
  - it touches secrets, keys, logins, money / paid limits, the kid's privacy or data, or an irreversible delete (KEEP_WORDS in a path, or a deleted file),
  - it changes a workflow in a way that touches secrets, permissions or the merge gate (`workflow_sensitive`), or the workflow patch is unreadable,
  - it carries the label `keep-owner`, or its file list / patches cannot be read, or it has no file at all (unknown -> owner).
Otherwise the approver may approve. The approval is a PR comment `approver PR #n head <40 hex> APPROVE` from a trusted author; it counts only for
EXACTLY that head, so any new commit voids it. A change to the approval rules can never be approved by an agent: `needs_owner` says so from the
file list, whatever the comment says. Pure functions; runner.merge_block / merge_ok_wait wire them in."""
import re

APPROVAL_PATHS = ("tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/approver.py", "tools/runner/test_approver.py",
                  "tools/runner/test_merge_ok.py", "tools/runner/owner_q.py", "tools/runner/qwin.py", "tools/runner/trust.py",
                  "tools/runner/console_mirror.py", "tools/console/console_part.js", "tools/runner/runner.py", "tools/runner/ghauth.py",
                  "tools/split/guards.py", "CLAUDE.md", "FLOW.md", ".claude/hooks/")
KEEP_WORDS = ("secret", "token", "credential", "login", "password", "api_credit", "credit_", "budget", "paid", "billing",
              "playlog", "privacy", "kid_name", "kidname")
WORKFLOW_SENSITIVE = re.compile(r"secrets\.|permissions\s*:|pull_request_target|id-token|GITHUB_TOKEN|gh\s+pr\s+merge|auto_merge|automerge|branch.protection|merge", re.I)
RE_APPROVE = re.compile(r"approver PR #(\d+) head ([0-9a-f]{40}) (APPROVE|REJECT)\b")

def _p(path): return (path or "").replace("\\", "/")

def approval_path(path):
    p = _p(path); return p.startswith(APPROVAL_PATHS)

def keep_word_path(path):
    p = _p(path).lower(); return any(w in p for w in KEEP_WORDS)

def workflow_sensitive(patch):
    """Pure: a workflow patch (None / '' = unreadable) that touches secrets, permissions or the merge gate."""
    if not patch: return True
    return any(WORKFLOW_SENSITIVE.search(l[1:]) for l in patch.splitlines() if l[:1] in "+-" and l[:3] not in ("+++", "---"))

def needs_owner(files, labels=(), patches=None):
    """-> '' when an agent may approve, else the plain reason the owner decides. files = [{path, status?}], patches = {path: patch text}."""
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    if "keep-owner" in names: return "labelled keep-owner"
    if not files: return "no readable file list"
    patches = patches or {}
    for f in files:
        p = _p(f.get("path") if isinstance(f, dict) else f)
        if not p: return "unreadable file list"
        if approval_path(p): return f"changes the approval rules ({p})"
        if keep_word_path(p): return f"touches secrets, money or the kid's privacy ({p})"
        if isinstance(f, dict) and f.get("status") in ("removed", "deleted") and not p.endswith(".md") and "/tests/" not in p and not p.startswith("tests/"):
            return f"deletes a file ({p})"
        if p.startswith(".github/workflows/") and workflow_sensitive(patches.get(p)): return f"changes a workflow's secrets, permissions or merge gate ({p})"
    return ""

def approval_state(pr, head, comments, trusted=lambda c: True):
    """Pure: 'approved' | 'rejected' | 'none' for EXACTLY this head: the LAST approver comment naming this PR and head."""
    if not re.fullmatch(r"[0-9a-f]{40}", head or ""): return "none"
    last = "none"
    for c in comments or []:
        if not trusted(c): continue
        for m in RE_APPROVE.finditer(c.get("body") or ""):
            if m[1] == str(pr) and m[2] == head: last = "approved" if m[3] == "APPROVE" else "rejected"
    return last

def allowed(pr, head, files, labels, patches, comments, trusted=lambda c: True):
    """Pure: True only when no owner reason exists AND the approver approved exactly this head."""
    return not needs_owner(files, labels, patches) and approval_state(pr, head, comments, trusted) == "approved"

def prompt(n, pr, head, repo):
    """The task of the separate approver session (Opus, medium or higher): independent of the reviewer, read-only."""
    return (f"You are the merge APPROVER for PR #{pr} (issue #{n}) in {repo}, a separate Opus run, NOT the reviewer. Read-only: change no files, push nothing, merge nothing. "
            f"Read CLAUDE.md, FLOW.md, the issue (`python3 tools/runner/view.py issue {n}`) and the diff (`gh pr diff {pr}`), and form your own view: does it do what the issue asks and "
            "nothing else, is it safe to go live, are the tests real? You approve ONLY head " + head + ". If anything is unclear or risky, REJECT. Never approve a change to the approval rules, "
            "secrets, money, the kid's privacy or a workflow's permissions (the runner refuses those anyway). Post ONE PR comment: two plain sentences for the owner saying what the PR changes, then on its own line exactly "
            f"`approver PR #{pr} head {head} APPROVE` or `approver PR #{pr} head {head} REJECT`. Never write 'approved' on the owner's behalf in any other form.")

def digest_line(pr, title, head):
    """Pure: ONE short plain line for the owner's list of what was approved for him."""
    t = re.sub(r"\s+", " ", title or "").strip()[:100]
    return f"אושר בשבילך: PR #{pr} - {t} (head {head[:7]})"

def digest(prs, comments_of):
    """Pure: the owner's short list of what an agent approved for him. prs = [{number, title, headRefOid}], comments_of(n) -> comments."""
    return [digest_line(p["number"], p.get("title"), p["headRefOid"]) for p in prs
            if approval_state(p["number"], p["headRefOid"], comments_of(p["number"])) == "approved"]

if __name__ == "__main__":      # `python3 tools/runner/approver.py digest`: merged PRs of the last days that an agent approved
    import json, subprocess, sys
    if sys.argv[1:] == ["digest"]:
        sh = lambda *a: subprocess.run(["gh", *a], capture_output=True, text=True).stdout
        prs = json.loads(sh("pr", "list", "--state", "merged", "--limit", "30", "--json", "number,title,headRefOid") or "[]")
        cm = lambda n: json.loads(sh("pr", "view", str(n), "--json", "comments") or "{}").get("comments", [])
        print("\n".join(digest(prs, cm)) or "nothing was approved for the owner")
