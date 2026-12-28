"""#5475: which commit did a PR comment review? One rule for runner.head_verdict and hand_review (pure, never raises)."""
import re

_SHA = r"((?=[0-9a-f]*[0-9])[0-9a-f]{7,40})\b"
_OPENING = re.compile(r"^[\s>#*_-]*(?:re-?)?review\b([^.\n]*?)\bat\s+(?:(?:head|sha|commit)\s+)?[`*_]*" + _SHA, re.I | re.M)      # "Re-review of #N (issue #M) at <sha>"
_MENTION = re.compile(r"\b(?:head|sha|commit)\b\W{0,3}" + _SHA, re.I)
_EARLIER = r"\b(?:last|previous(?:ly)?|prior|earlier|older|old)(?:[\s-]+(?:[a-z]+-)?reviewed)?"
_LABEL = re.compile(_EARLIER + r"[\s*_`-]*$", re.I)                             # right before "head": "last reviewed head", "previous head"
_POINTS_BACK = re.compile(_EARLIER + r"[\s-]+(?:head|sha|commit)\b", re.I)      # inside an opening: "... since the last reviewed head at <sha>"
_EARLIER_SHA = re.compile(_EARLIER + r"(?:[\s-]+(?:head|sha|commit))?(?:\s+(?:was|at))?\W{0,3}" + _SHA, re.I)      # "the last reviewed commit was <sha>": an earlier head too

def reviewed_head(body):
    """The sha (lower case, maybe short) of the head the comment reviewed; '' = it names only earlier heads (it counts for no newer one);
    None = it names no sha (the caller falls back to the comment's time). The "Review ... at <sha>" opening wins over any other mention."""
    body = body or ""
    for m in _OPENING.finditer(body):
        if not _POINTS_BACK.search(m.group(1)): return m.group(2).lower()
    mentions = list(_MENTION.finditer(body))
    for m in mentions:
        if not _LABEL.search(body[max(0, m.start() - 40):m.start()]): return m.group(1).lower()
    return "" if mentions or _EARLIER_SHA.search(body) else None
