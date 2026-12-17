"""#3335 (epic 3309 topic 3): ONE open issue per alarm cause. The alarm kinds that open issues (deploy failed, live tour failed after deploy, canary step
broken, watchdog step crashing) share these rules; the main-red alarm (#3227) has its own reuse in main_red.py and is not touched.
 - an open issue of the same cause is reused: the new commit / time is a COMMENT on it (never a second issue);
 - at most one comment per hour per issue (may_comment; the time lives in the caller's state dict, key `_comment_at`);
 - a new streak after the issue was closed opens a new issue that names the old one (follow_line; the caller keeps the last number per cause in `_last`).
Pure functions, no GitHub calls: the caller does the reads and writes."""

COMMENT_GAP_S = 3600

def may_comment(st, num, now, gap=COMMENT_GAP_S):
    """True (and the time is remembered in st) when the last comment on issue `num` is at least `gap` s old; False = hold this one (the next failure comments)."""
    c = st.setdefault("_comment_at", {})
    if now - c.get(str(num), -gap) < gap: return False
    c[str(num)] = now
    return True

def open_number(rows, title=None, prefix=None):
    """The number (str) of the first OPEN issue row whose title is `title` or starts with `prefix`, else ''. rows = [{number, title}] (never a PR)."""
    for i in rows or []:
        if "pull_request" in i: continue
        t = str(i.get("title", ""))
        if (title is not None and t == title) or (prefix is not None and t.startswith(prefix)): return str(i["number"])
    return ""

def last_issue(st, cause): return (st.get("_last") or {}).get(cause)

def remember(st, cause, num):
    """Keep the number of the issue just opened for this cause: the next new streak names it."""
    if num: st.setdefault("_last", {})[cause] = int(num)

def follow_line(old):
    """The line a new streak's issue starts with when the cause's earlier issue #old was closed ('' when there was none)."""
    return f"Follows #{old} (closed): the same cause came back as a new streak.\n\n" if old else ""
