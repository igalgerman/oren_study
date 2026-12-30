"""Reconcile late cloud token receipts without rewriting the shared stats log."""
import json
import time
from uuid import uuid4

RECEIPT = "TOKEN-RUN: "
SETTLED = "tokens_settled"
RETRY_SECONDS = 3 * 3600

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
    from issue_rest import comments
    from remote import REPO, sh
    from trust import only

    result = comments(sh, REPO, n)
    return [c.get("body", "") for c in only(result[1])] if result and result[0] == 0 else []


def settle(runs, comments=issue_comments, now=None):
    """The usage tick rereads recent missing receipts from trusted issue comments."""
    from stats import read_events
    from usage_monitor import TOK_FIELDS, parse_tokens, run_fields

    now = time.time() if now is None else now
    path = runs / "stats.jsonl"
    by_issue = {}
    for row in read_events(path):
        if not isinstance(row, dict): continue
        marker = row.get("token_receipt")
        if not marker or row["ts"] < now - RETRY_SECONDS or any(row.get(k) for k in TOK_FIELDS):
            continue
        n = row["issue"]
        if n not in by_issue:
            by_issue[n] = comments(n)
        matched = [body for body in by_issue[n] if marker in body.splitlines()]
        if tokens := parse_tokens(matched):
            correction = {"ts": int(now), "issue": n, "event": SETTLED,
                          "token_receipt": marker, "fields": run_fields(row["event"], tokens)}
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(correction) + "\n")
