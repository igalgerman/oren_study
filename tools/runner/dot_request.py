#!/usr/bin/env python3
"""#1961 The console is the owner's place for dot questions. One call for a dot request that needs the owner (merge-OK, hard stop, free question):
  1. the console owner-question card (owner_q.post: one card per ref+text, so one per PR head; the key is the request key), plain words + a recommendation;
  2. the same text to Slack (queued as the `approval_expect` op: dot channel post; the bridge dedupes per key and ref).
Answering on the console card is the owner answer (owner_q path). A Slack answer or `ROY ACK` never counts (dot_approve.py, unchanged).
This is the only place that joins owner_q and the Slack queue: the bridge itself imports no owner_q (slack_e2e checks).
#2087 with --action "<exact action>" (class A only) the bridge also posts a one-time code for it to the private owner channel; the owner approves in his dot chat with that code (dot_approve.py).
Usage: python3 tools/runner/dot_request.py <key> <A|B> "<plain words with a recommendation>" [--ref <pr-head>] [--action "<exact action, e.g. merge PR 123 head abc>"]   (inspector only)"""
import argparse, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_q, slack_io

def request(key, cls, text, ref="", post=None, queue=None, action=""):
    """-> 'ok' (card + Slack queued), 'refused' (bad key/class/empty text). A card that could not be posted now is queued by owner_q (never lost);
    the Slack side still goes, so the owner has one route at least."""
    text = " ".join((text or "").split())
    if cls not in ("A", "B") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") or not text: return "refused"
    (post or owner_q.post)(f"dot-{ref or key}", text)
    (queue or (lambda i: slack_io.queue_as(i, "inspector")))({"op": "approval_expect", "key": key, "cls": cls, "text": text, "ref": ref, **({"action": action} if action else {})})
    return "ok"

def main(argv):
    ap = argparse.ArgumentParser(); ap.add_argument("key"); ap.add_argument("cls", choices=("A", "B")); ap.add_argument("text"); ap.add_argument("--ref", default=""); ap.add_argument("--action", default="")
    a = ap.parse_args(argv); r = request(a.key, a.cls, a.text, a.ref, action=a.action); print(r); return 0 if r == "ok" else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
