#!/usr/bin/env python3
"""#4162 The spam rule (#2885: wake an agent only if it must act or answer now), enforced in ONE gate. Every automatic message to an agent
(runner.hc("send", ...), so msg.py, the watchdog, runner loops, dot_inbox/slack bridge; and the direct `hc send` of dot_exec/dot_ops/dot_do through `send_via`) passes `check`.
FAIL OPEN (owner, 14 Dec): a message is dropped ONLY when it is (a) the exact same text to the same agent already sent within DUP_S, or (b) a plain
no-action note (explicit "no action needed" / FYI / ACK wording) with nothing in it that asks, orders, reports a failure or comes from the owner.
Anything unsure, any error in the gate, any message that holds an action word, a question (even without a "?"), an owner word, or a head of ASK/TASK/RESULT/ALARM/ANSWER
with a changed text is DELIVERED. A dropped message is written to .runs/spam_dropped.jsonl (id, ts, to, reason, text; local, never GitHub) and can be listed and re-sent:
  python3 tools/runner/spam_gate.py list | resend <id> | replay <to> <file>
Dropping happens before the send (nothing is queued), so a real message is never behind a dropped one. Under OREN_TEST the log goes to RUNNER_RUNS."""
import atomic_io as AW
import json, os, re, sys, time, hashlib
from pathlib import Path
HERE = Path(__file__).resolve().parent
DUP_S = 4 * 3600
SEEN, LOG = "spam_seen.json", "spam_dropped.jsonl"
KEEP_SEEN = 400

# anything that needs action or an answer: never dropped. Broad on purpose (fail open); Hebrew text always counts as a real message.
NEEDS = re.compile(r"\?|[֐-׿]|\b(owner|sos|question|ask|task|result|alarm|error|fail(ed|s|ing|ure|ures)?|stuck|blocked|broken|crash(ed)?|down|red|timeout|timed out|"
                   r"please|pls|need(s|ed)?|must|should|can you|could you|would you|do|run|fix|check|merge|approve|deploy|push|delete|remove|set|change|update|create|open|start|stop|restart|"
                   r"not|never|waiting|wait|cannot|unable|wrong|broke|broken|missing|lost|refused|denied|rejected|answer|reply|respond|decide|decision|confirm|review|retry|handoff|handover|hand over|handing over|hand(s|ed)? off|take over|takes over|plan|plans|next steps?|your turn|you own|assigned|todo|to-do|key|token|secret|password|login|why|what|when|where|how|which|who|is it|are you|will you|did you|have you|any)\b", re.I)
KIND_HEAD = re.compile(r"^\s*\[[^\]>]+>[^\]\s]+\s+(ASK|TASK|ANSWER|RESULT|ALARM)\b")
# explicit "nothing to do" wording; only these may be dropped as a no-action note
NO_ACTION = re.compile(r"(?i)\bno action (needed|required)\b|\bnothing (to do|needed|for you)\b|\bfyi\b|\bfor your information\b|\binfo only\b|\bno reply (needed|required)\b|\bROY ACK\b|\bFACTORY ACK\b|\bDOT ACK\b")

# an alarm ABOUT a missing acknowledgement ("DOT NO ROY ACK", "no ack after 30 min") holds the ACK wording but is never an acknowledgement
MISSING_ACK = re.compile(r"(?i)\bno\b(\s+\w+){0,3}\s+ack\b|\b(missing|without|lacks?|lacking|overdue|not|never|unanswered)\b(\s+\w+){0,2}\s+ack(nowledg\w*)?\b|\back(nowledg\w*)?\s+(missing|overdue|timeout|not\b)|\bunack|\bnot acknowledged\b|\balarm\b")

# #2885 news and progress ("started, result follows", "blocked by the lane cap, will be retried at 22:40") wakes nobody. Dropped ONLY with this wording AND nothing that asks,
# orders, fails or comes from the owner, and never under an ASK/TASK/ANSWER/ALARM head. A real RESULT ("DONE <url>") has no such wording and is delivered.
PROGRESS = re.compile(r"(?i)\bresult follows\b|\bwill (be )?retr(y|ied) (at|in) \d|\bretry (at|in) \d|\bstill (running|working)\b|\bprogress (update|note)\b")
PROGRESS_HARD = re.compile(r"\?|[֐-׿]|\b(owner|sos|question|ask|task|alarm|error|fail(ed|s|ing|ure|ures)?|stuck|broken|crash(ed)?|red|timeout|timed out|please|pls|need(s|ed)?|must|should|"
                           r"can you|could you|would you|decide|decision|confirm|approve|answer|reply|respond|didn't|did not|cannot|unable|refused|denied|rejected)\b|n't\b", re.I)
KIND_HEAD_ACT = re.compile(r"^\s*\[[^\]>]+>[^\]\s]+\s+(ASK|TASK|ANSWER|ALARM)\b")

def _runs(runs=None): return Path(runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _norm(t): return re.sub(r"\s+", " ", re.sub(r"\[[^\]]*>[^\]]*\]", "", str(t or ""))).strip()      # the [from>to KIND id] head holds a fresh id: ignore it
def _key(to, t): return hashlib.sha1((str(to) + "\0" + _norm(t)).encode("utf-8", "replace")).hexdigest()[:16]

def classify(to, text):
    """-> ('send', why) or ('drop', why), without state. Unsure = send."""
    t = str(text or "")
    if not t.strip(): return "send", "empty"
    rest = _norm(NO_ACTION.sub(" ", t))
    if PROGRESS.search(t) and not KIND_HEAD_ACT.match(t) and not PROGRESS_HARD.search(_norm(t)): return "drop", "progress note (no action, no answer needed)"
    if KIND_HEAD.match(t): return "send", "kinded message (ASK/TASK/ANSWER/RESULT/ALARM) is never dropped by wording"
    if re.search(r"n't\b", rest, re.I): return "send", "failure or negation"
    if NEEDS.search(rest): return "send", "needs action"
    if MISSING_ACK.search(t): return "send", "missing-ACK alarm is never an acknowledgement"
    if NO_ACTION.search(t):      # the no-action wording itself ("no action needed") must not count as an action word: test the rest
        return "drop", "no-action note"
    return "send", "unsure"

def _load(p):
    try: d = json.loads(p.read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def check(to, text, runs=None, now=None):
    """-> (deliver: bool, reason). Never raises (any error = deliver). Records what was delivered so an identical text is not sent again within DUP_S;
    a dropped message is logged (not sent). Only a list or alarm/status line repeated unchanged inside DUP_S is dropped as a duplicate;
    a message that asks, orders or comes from the owner is delivered every time."""
    try:
        now = time.time() if now is None else now; r = _runs(runs); r.mkdir(parents=True, exist_ok=True)
        verdict, why = classify(to, text); k = _key(to, text); sp = r / SEEN; seen = _load(sp)
        if verdict == "send":
            last = seen.get(k)
            # exact repeat of an already-sent text: only a list/alarm repeat is dropped. An ASK/TASK/RESULT/ANSWER head or any owner/question text is NEVER dropped as a repeat.
            if last and now - last < DUP_S and _repeatable_noise(text): verdict, why = "drop", "duplicate of a message sent " + str(int((now - last) // 60)) + " min ago"
        if verdict == "drop": _log(r, to, text, why, now); return False, why
        return True, why
    except Exception as e: return True, f"gate error, delivered: {e!r}"[:120]

def delivered(to, text, runs=None, now=None):
    """Record a text as sent. Call it ONLY after the send returned rc 0: a failed send is retried and must not count as a repeat. Never raises."""
    try:
        now = time.time() if now is None else now; r = _runs(runs); r.mkdir(parents=True, exist_ok=True); sp = r / SEEN; seen = _load(sp); seen[_key(to, text)] = now
        if len(seen) > KEEP_SEEN: seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-KEEP_SEEN // 2:])
        AW.write_text(sp, json.dumps(seen))
    except Exception: pass

# a repeat is "noise" when it is a list or an alarm/status line, never a message that asks something of the agent or comes from the owner
HARD = re.compile(r"\?|[֐-׿]|\b(owner|question|ask|task|answer|reply|please|pls|can you|could you|sos|decision|approve)\b|^\s*\[[^\]>]+>[^\]\s]+\s+(ASK|TASK|ANSWER|RESULT)\b", re.I)
LISTISH = re.compile(r"^\s*(\[watchdog>[^\]]*ALARM[^\]]*\]\s*)?(IDLE|STALE|UNANSWERED|NO ANSWER|DOT NO ACK|DOT NO ROY ACK|DOT MESSAGE UNANSWERED|ROY REQUEST UNANSWERED|DOT LINK NOT DELIVERED|DIGEST)\b")      # an automatic alarm that STARTS with its label; anything else repeated is delivered
def _repeatable_noise(text):
    t = str(text or "")
    if re.search(r"\bon demand\b", t, re.I): return False      # asked for now (DotInbox.resend, #4159): every repeat goes out
    if re.match(r"\s*(\[[^\]]*\]\s*)?INBOX IDEAS\b", t): return True      # the ideas list: unchanged = not sent again, whatever its lines say
    return bool(LISTISH.search(t)) and not HARD.search(t)

def _log(r, to, text, why, now):
    rec = {"id": "d" + hashlib.sha1(f"{now}{to}{text}".encode("utf-8", "replace")).hexdigest()[:6], "ts": now, "to": str(to), "reason": why, "text": str(text)}
    with open(r / LOG, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec

def dropped(runs=None):
    p = _runs(runs) / LOG; out = []
    try:
        for l in p.read_text(encoding="utf-8").splitlines():
            try: out.append(json.loads(l))
            except ValueError: pass
    except OSError: pass
    return out

def resend(did, runs=None, hc=None):
    """Re-send one dropped message (the gate is skipped for it). -> rc, or None when the id is unknown."""
    for rec in dropped(runs):
        if rec.get("id") == did:
            if hc is None:
                sys.path.insert(0, str(HERE)); import runner; hc = runner.hc_raw
            rc = hc("send", rec["to"], rec["text"], timeout=30)[0]
            if rc == 0: delivered(rec["to"], rec["text"], runs)
            return rc
    return None

def send_via(run, to, text, runs=None):
    """For a Dot-side send (dot_exec, dot_ops, dot_do): `run` is the caller's command runner; it gets a seam argv (term_adapter.CMD, #4995) that
    dot_ops._run hands to runner.hc_raw. -> (rc, out); (0, "dropped: ...") when the gate drops it."""
    ok, why = check(to, text, runs)
    if not ok: return 0, "dropped by the spam gate: " + why
    import term_adapter as TA
    res = run([TA.CMD, "send", to, text if re.match(r"\s*\[[^\]>]+>", str(text)) else f"[dot>{to}] {text}"])      # #3310: every raw send carries its [from>to] head
    if res and res[0] == 0: delivered(to, text, runs)
    return res

def main(argv):
    if argv[:1] == ["list"] and len(argv) == 1:
        for r in dropped(): print(f"{r['id']} {time.strftime('%m-%d %H:%M', time.localtime(r['ts']))} to={r['to']} why={r['reason']} :: {r['text'][:100]}")
        return 0
    if len(argv) == 3 and argv[0] == "replay":      # review aid: `replay <to> <file>`, one message per line (or per blank-line block); prints what the gate WOULD drop; sends and logs nothing
        txt = Path(argv[2]).read_text(encoding="utf-8"); msgs = [m for m in (txt.split("\n\n") if "\n\n" in txt else txt.splitlines()) if m.strip()]
        d = [m for m in msgs if classify(argv[1], m)[0] == "drop"]
        for m in d: print("WOULD DROP:", m[:120].replace("\n", " "))
        print(f"{len(d)} of {len(msgs)} would be dropped"); return 0
    if len(argv) == 2 and argv[0] == "resend":
        rc = resend(argv[1]); print("unknown id" if rc is None else f"rc={rc}"); return 2 if rc is None else (0 if rc == 0 else 1)
    print("usage: spam_gate.py list | resend <id> | replay <to> <file>", file=sys.stderr); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
