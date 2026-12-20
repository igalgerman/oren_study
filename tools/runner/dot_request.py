#!/usr/bin/env python3
"""#1961 The console is the owner's place for dot questions. One call for a dot request that needs the owner (merge-OK, hard stop, free question):
  1. the console owner-question card (owner_q.post: one card per ref+text, so one per PR head; the key is the request key), plain words + a recommendation;
  2. the same text to Slack (queued as the `approval_expect` op: dot channel post; the bridge dedupes per key and ref).
Answering on the console card is the owner answer (owner_q path). A Slack answer or `ROY ACK` never counts (dot_approve.py, unchanged).
This is the only place that joins owner_q and the Slack queue: the bridge itself imports no owner_q (a test checks).
#2087 with --action "<exact action>" (class A only) the bridge also posts a one-time code for it to the private owner channel; the owner approves in his dot chat with that code (dot_approve.py).
#3553 merge-OK cards use this route again (replaces #3114/#3125): `--kind merge_ok --ref <pr-head> --action "merge PR <n> head <head>"`, class A only; the console card is made first. The owner's plain yes through the Dot counts for that exact head only (dot_approve.py).
#2197 --kind keep_question|design_override (plain decisions: a code per exact action; keep_question takes up to 4 --option "<answer>", one code each) or a hard-stop kind
  (secret|key|login|money|delete|permission|settings: the console card is made, the dot gets ONE refusal line, no code).
Usage: python3 tools/runner/dot_request.py <key> <A|B> "<plain words with a recommendation>" [--ref <pr-head>] [--action "<exact action, e.g. merge PR 123 head abc>"] [--kind <kind>] [--option "<answer>" ...]   (inspector only)"""
import argparse, hashlib, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))      # #1968 tools/ holds name_guard.py
import owner_q, slack_io, slack_bridge
import runner as R
import dot_approve

SEEN = R.RUNS / "dot_request_seen.json"      # #1968 the refs that already have a console card (one card per PR head)
LOG = R.RUNS / "dot_request.log"
DUP_S = dot_approve.APPROVE_S; NOW = time.time      # (= the approval life: after it the owner is asked again, so a re-send is no copy)      # #4331 the same text under another key (or no ref) within this window is a copy: no second card, nothing more to the Dot

def _names():
    """The kid's names from the private file / PRIVATE_NAMES and the KID_NAME secret; never from the repo."""
    out = []
    try: import scrub; out += scrub.names()
    except Exception: pass
    try:
        import name_guard
        k = name_guard.known_forms()
        if k: out += list(k[0]) + list(k[1])
    except Exception as e: R.log_to(LOG, f"names: KID_NAME source failed ({type(e).__name__})")      # visible, never a silent allow
    return out

def _load_seen():
    try: return json.loads(SEEN.read_text(encoding="utf-8"))
    except Exception: return {}

def _save_seen(d):
    try: R.RUNS.mkdir(parents=True, exist_ok=True); SEEN.write_text(json.dumps(dict(list(d.items())[-500:])), encoding="utf-8")
    except OSError: pass

def _journal(key, cls, kind, result):
    """#2895: the dot request in the factory journal (key, class, kind, result; never the text). Never raises."""
    try: import journal_events; journal_events.on_dot_request(R.RUNS, key, cls, kind, result)
    except Exception: pass

def request(key, cls, text, ref="", post=None, queue=None, seen=None, names=None, log=None, action="", kind="", options=()):
    """#2895: every dot request (ok, refused, blocked) is one `dot_request` event of the factory journal; see _request for the rules."""
    r = _request(key, cls, text, ref, post, queue, seen, names, log, action, kind, options)
    _journal(key if re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") else "bad", cls if cls in ("A", "B") else "bad", kind, r)
    return r

KEEP_OF = {"secret": "secret", "key": "secret", "login": "secret", "money": "money", "delete": "delete", "permission": "account-click", "settings": "account-click"}      # #3399 dot kind -> KEEP kind (plain kinds: judgment)
DOT_WHY = "בקשה מהדוט שמחכה להחלטה שלך"

def _request(key, cls, text, ref="", post=None, queue=None, seen=None, names=None, log=None, action="", kind="", options=()):
    """-> 'ok' (card + Slack queued), 'duplicate' (#4331: same text already forwarded within the approval life (2 h): nothing posted), 'refused' (bad key/class/empty text), 'blocked' (#1968: the text has a secret, the name or play data: nothing posted, nothing queued, the log has the kind only). A card that could not be posted now is queued by owner_q (never lost);
    the Slack side still goes, so the owner has one route at least."""
    text = " ".join((text or "").split())
    if cls not in ("A", "B") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") or not text: return "refused"
    if kind and kind not in dot_approve.PLAIN_KINDS + dot_approve.HARD_KINDS: return "refused"      # #2197 an unknown kind never makes a card
    if kind in dot_approve.PLAIN_KINDS and cls != "A": return "refused"                              # a plain decision is class A
    why = slack_bridge.scan(text, _names() if names is None else names)      # #1968 BEFORE anything reaches GitHub
    if why:
        (log or (lambda m: R.log_to(LOG, m)))(f"blocked key={key} kind={why}"); return "blocked"
    window = f"dot-{ref or key}"; own = seen is None; seen = _load_seen() if own else seen
    tk = "txt:" + hashlib.sha1(f"{ref}|{kind}|{action}|{text}".encode("utf-8")).hexdigest()[:16]      # #4331 cause of the repeat cards: dedupe was per ref/key only, so one text re-sent under a new key made a new card AND a new Dot post
    if NOW() - seen.get(tk, 0) < DUP_S:
        (log or (lambda m: R.log_to(LOG, m)))(f"duplicate key={key} (same text already forwarded under key={seen.get('key:' + tk, '?')}: use that approval)"); return "duplicate"
    if window not in seen:      # #1968 one card per ref (a new text for the same head makes no second card; a moved head is a new ref)
        (post or owner_q.post)(window, text, why=DOT_WHY, keep=KEEP_OF.get(kind, "judgment"), card=owner_q.worker_card(window)); seen[window] = 1
        if own: _save_seen(seen)
    if dot_approve.CARDS_TO_DOT: (queue or (lambda i: slack_io.queue_as(i, "inspector")))({"op": "approval_expect", "key": key, "cls": cls, "text": text, "ref": ref, "qkey": owner_q.key_of(window, text),      # #3553 the console card's key: its tap reaches the approval
         **({"action": action} if action else {}), **({"kind": kind} if kind else {}), **({"options": list(options)} if options else {})})
    seen[tk] = NOW(); seen["key:" + tk] = key      # #4655: the earlier key, so the caller knows which live approval to use; after the post and the queue: a failed post is retried, not called a duplicate
    if own: _save_seen(seen)
    return "ok"

def main(argv):
    ap = argparse.ArgumentParser(); ap.add_argument("key"); ap.add_argument("cls", choices=("A", "B")); ap.add_argument("text"); ap.add_argument("--ref", default=""); ap.add_argument("--action", default="")
    ap.add_argument("--kind", default=""); ap.add_argument("--option", action="append", default=[])
    a = ap.parse_args(argv); r = request(a.key, a.cls, a.text, a.ref, action=a.action, kind=a.kind, options=a.option); print(r); return 0 if r == "ok" else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
