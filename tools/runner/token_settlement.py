"""Reconcile late cloud token receipts without rewriting the shared stats log."""
import json
import time
from uuid import uuid4

RECEIPT = "TOKEN-RUN: "
SETTLED = "tokens_settled"
RETRY_SECONDS = 24 * 3600      # the window ZERO-TOKEN-RUNS counts: a refused read is tried again as long as the row counts
TICK_SECONDS = 1800            # watchdog.usage_tick
NEXT_SESSION = ("start", "review_fix", "test_fail", "resolve")      # after these another session posts RESULT comments on the issue

# Shared by the active lanes and any live-reloaded copy of runner.py.
TOKENS = globals().get("TOKENS", {})
WHO = globals().get("WHO", {})
NOCALL = globals().get("NOCALL", set())
VIA = globals().get("VIA", {})
PENDING = globals().get("PENDING", {})


def stat_fields(n, event, extra):
    """Consume pending usage once when the matching run end is written."""
    from usage_monitor import NO_MODEL_VIA, RUN_ROLE, run_fields

    if event == "start":
        for state in (TOKENS, PENDING):
            for key in list(state):
                if key[0] == n:
                    state.pop(key, None)
        VIA.pop(n, None)
        NOCALL.difference_update(key for key in NOCALL.copy() if key[0] == n)
    key = (n, RUN_ROLE.get(event))
    tokens = TOKENS.pop(key, None)
    if key in NOCALL:
        NOCALL.discard(key)
        if not tokens:
            extra = {"via": "none", **extra}
    if event in ("review_pass", "review_fix") and n in VIA:
        extra = {"via": VIA.pop(n), **extra}
    extra = {**run_fields(event, tokens), **extra}
    marker = PENDING.pop(key, None)
    if marker and not tokens and extra.get("via") not in NO_MODEL_VIA:
        extra["token_receipt"] = marker
    return extra


def receipt():
    marker = RECEIPT + uuid4().hex
    return marker, f" Include this exact line in the same comment as your TOKENS line: {marker}\n"


def track(n, role, read):
    """A new receipt for the run that starts now -> (its status reader, the line for its prompt)."""
    marker, note = receipt()
    PENDING[n, role] = marker
    return scoped_status(read, marker), note


def scoped_status(read, marker):
    """Keep earlier untagged reports readable while rejecting another run's receipt."""
    def status():
        st = read()
        if not st.get("comments"):
            return st
        comments = []
        for body in st["comments"]:
            markers = [line for line in body.splitlines() if line.startswith(RECEIPT)]
            if not markers or marker in markers:
                comments.append(body)
        return {**st, "comments": comments}
    return status


def apply_receipts(events):
    """Expose one run row with its original timestamp, including any late usage."""
    settled = {e["token_receipt"]: e["fields"] for e in events
               if isinstance(e, dict) and e.get("event") == SETTLED}
    if not settled:
        return events
    return [
        {**e, **settled[e["token_receipt"]]}
        if isinstance(e, dict) and e.get("token_receipt") in settled else e
        for e in events if not isinstance(e, dict) or e.get("event") != SETTLED
    ]


def issue_comments(n):
    """The trusted comments of issue n. A refused or failed read raises: it is not an issue without comments."""
    from issue_rest import comments
    from remote import REPO, sh
    from trust import only

    result = comments(sh, REPO, n)
    if not result or result[0] != 0:
        raise OSError(str(result[1] if result else "not a comment list").strip()[:200])
    return only(result[1])


def reports(row, events, comments):
    """The comment bodies that report this run: those with its receipt. A worker that left the receipt line out (#6576) is known by its
    RESULT comment posted between the start of its run and the next session on the issue; a comment with another run's receipt never counts."""
    from stats import _epoch

    marker, n = row["token_receipt"], row["issue"]
    tagged = [c["body"] for c in comments if marker in c["body"].splitlines()]
    if tagged or row["event"] != "worker_done":
        return tagged
    mine = [e for e in events if isinstance(e, dict) and e.get("issue") == n]
    at = next(i for i, e in enumerate(mine) if e.get("token_receipt") == marker)
    began = next((e["ts"] for e in reversed(mine[:at]) if e.get("event") == "start"), row["ts"])
    ended = next((e["ts"] for e in mine[at + 1:] if e.get("event") in NEXT_SESSION), float("inf"))
    return [c["body"] for c in comments
            if began <= _epoch(c.get("createdAt")) < ended and RECEIPT not in c["body"]
            and any(line.startswith("RESULT:") for line in c["body"].splitlines())]


def settle(runs, comments=issue_comments, now=None):
    """The usage tick rereads recent missing receipts from trusted issue comments. -> one log line, '' when no run line is open."""
    from stats import read_events
    from usage_monitor import TOK_FIELDS, parse_tokens, run_fields

    now = time.time() if now is None else now
    path = runs / "stats.jsonl"
    events = read_events(path)
    open_rows = {}
    for row in events:
        if (isinstance(row, dict) and row.get("token_receipt") and row["ts"] >= now - RETRY_SECONDS
                and row.get("where") != "local" and not any(row.get(k) for k in TOK_FIELDS)):
            open_rows.setdefault(row["issue"], []).append(row)
    if not open_rows:
        return ""
    # With a low GitHub budget only the first read of a tick gets through: each tick starts at another issue.
    issues = sorted(open_rows)
    turn = int(now // TICK_SECONDS) % len(issues)
    booked, unread, why = 0, 0, ""
    for n in issues[turn:] + issues[:turn]:
        try:
            posted = comments(n)
        except Exception as e:
            unread, why = unread + len(open_rows[n]), str(e)
            continue
        for row in open_rows[n]:
            if tokens := parse_tokens(reports(row, events, posted)):
                correction = {"ts": int(now), "issue": n, "event": SETTLED,
                              "token_receipt": row["token_receipt"], "fields": run_fields(row["event"], tokens)}
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(correction) + "\n")
                booked += 1
    total = sum(map(len, open_rows.values()))
    return (f"token settlement: {booked} of {total} late runs booked, {unread} not read, {total - booked - unread} with no report yet"
            + (f" ({why})" if why else ""))
