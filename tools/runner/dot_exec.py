#!/usr/bin/env python3
"""#2034 The factory runs the ChatGPT dot's requests itself (the dot stays the dot; no AI brain here, only code).
`ROY REQUEST <id> ASK <question>`, `... STATUS`, `... ADD TASK <text>` -> dot_ops.py ops (allow-list, hard stops, audit are there) -> one line of answer for the bridge to post in the thread.
  execute(body) -> None (not one of the three verbs: the inspector decides, as before) | ('ok', text) | ('no', reason)
 - ASK / STATUS: the answer is the script output of the `snapshot` op (cached files, #2279), never free text; the legacy `status` op (short deadline) only when the snapshot fails.
 - ADD TASK: the `add_task` op (tools/file.py: duplicate check, label needs-triage, never owner-order); the answer is its link.
 - a hard stop (money, secrets, force push, merge, gate records, settings...) is refused with the reason, in code (dot_ops.hard_stop) and alarms the inspector once.
 - no owner word: nothing here carries a sender id, so no owner answer or order can come from a dot request."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_ops as D

# #2356: an ADD TASK that names the owner, a priority, an approval or a decision is not a plain track-this ask: the inspector must see it (it is still filed).
OWNER_WORDS = re.compile(r"\b(owner|priority|prioriti[sz]e|urgent|P[0-3]|approv\w*|decision|decide|decid\w*)\b", re.I)
VERB = re.compile(r"(ASK|STATUS|ADD TASK)(?:\s+(\S.*))?", re.S)
ANSWER_MAX = 500          # the snapshot text is a few short parts, #2279

def _line(s): return " ".join(str(s).split())[:ANSWER_MAX]

def execute(body, call=None, alarm=None, rid=None, home=None):
    m = VERB.fullmatch((body or "").strip())
    if not m: return None
    verb, text = m[1], " ".join((m[2] or "").split())
    if verb == "ASK" and not text or verb == "ADD TASK" and not text: return None
    if verb == "ASK":                                           # #2356: free text (analysis, why, plans) is never answered by the script: only the hard-stop refusal is; the rest goes to the inspector
        kind = D.hard_stop("status", {"question": text})
        if not kind: return None
        (alarm or (lambda msg: D._run(["hc", "send", "inspector", msg])))(f"DOT REQUEST DENIED (#2034): ASK hits hard stop {kind}")
        return "no", _line(D.DENIED_MSG.format(kind=kind))
    call = call or D.call
    alarm = alarm or (lambda msg: D._run(["hc", "send", "inspector", msg]))
    if verb == "ADD TASK":
        if OWNER_WORDS.search(text) and not D.hard_stop("add_task", {"title": text[:80], "body": text}):
            r0 = call("add_task", {"title": text[:80], "body": text})   # filed as needs-triage (never owner-order) ...
            try:
                if r0["ok"]: import intake_trace as IT; IT.record(rid, r0["out"], "needs-triage", home)      # #2354 the chain is recorded here too
            except Exception as e: (alarm)(f"INTAKE RECORD FAILED (#2354): {type(e).__name__}")      # flagged, never silent
            return None                                          # ... and the inspector still gets the request (#2356)
        r = call("add_task", {"title": text[:80], "body": text})
    else:
        kind = D.hard_stop("status", {"question": text}) if text else None
        if kind:
            alarm(f"DOT REQUEST DENIED (#2034): ASK hits hard stop {kind}")
            return "no", _line(D.DENIED_MSG.format(kind=kind))
        r = call("snapshot", {})                                # #2279 the snapshot op (local files, no gh); the legacy status only when it fails
        if not r["ok"] or not (r["out"] or "").strip(): r = call("status", {})
    if r["ok"] and verb == "ADD TASK":
        try: import dot_reminder; dot_reminder.record(r["out"])      # #2195 remember it for the 4 h reminder
        except Exception: pass
        try:                                                         # #2354 request id -> issue -> label state, and the receipt line for the sender
            import intake_trace as IT; n = IT.record(rid, r["out"], "needs-triage", home)
            if n: return "ok", _line(r["out"] or "done")[:ANSWER_MAX - 80].rstrip() + " | " + IT.receipt(rid, n, "needs-triage")
        except Exception as e: (alarm)(f"INTAKE RECORD FAILED (#2354): {type(e).__name__}")      # flagged, never silent
    if r["ok"]: return "ok", _line(r["out"] or "done")
    return "no", _line(r["out"] or r["reason"])
