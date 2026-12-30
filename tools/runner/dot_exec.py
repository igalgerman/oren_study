#!/usr/bin/env python3
"""#2034 The factory runs the ChatGPT dot's requests itself (the dot stays the dot; no AI brain here, only code).
`ROY REQUEST <id> ASK <question>`, `... STATUS`, `... ADD TASK <text>` -> dot_ops.py ops (allow-list, hard stops, audit are there) -> one line of answer for the bridge to post in the thread.
  execute(body) -> None (not one of the three verbs: the inspector decides, as before) | ('ok', text) | ('no', reason)
 - ASK / STATUS: the answer is the script output of the `snapshot` op (cached files, #2279), never free text; the legacy `status` op (short deadline) only when the snapshot fails.
 - ADD TASK: the `add_task` op (tools/file.py: duplicate check, label needs-triage, never owner-order); the answer is its link.
 - a hard stop (money, secrets, force push, merge, gate records, settings...) is refused with the reason, in code (dot_ops.hard_stop) and alarms the inspector once.
 - DO <task> "<owner words>" (#3715): dot_do.py, an owner worker, only while the owner's private switch dot/relay_owner_order is on and under its daily cap.
 - no owner word (except that switch): nothing here carries a sender id, so no owner answer or order can come from a dot request."""
import json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_ops as D
import spam_gate as SG

# #2356: an ADD TASK that names the owner, a priority, an approval or a decision is not a plain track-this ask: the inspector must see it (it is still filed).
OWNER_WORDS = re.compile(r"\b(owner|priority|prioriti[sz]e|urgent|P[0-3]|approv\w*|decision|decide|decid\w*)\b", re.I)
VERB = re.compile(r"(ASK|STATUS|ADD TASK)(?:\s+(\S.*))?", re.S)
# #3352 typed verbs: each runs the matching dot_ops op, the answer is FACTORY OK|NO, no inspector turn. Text: (op, usage, parser of the text -> args | None)
UNTRUSTED = "(untrusted text from the Dot) "
def _num(t): return int(t) if t.isdigit() else None
def _issue_text(t):
    p = t.split(None, 1); return {"number": _num(p[0]), "text": UNTRUSTED + p[1]} if len(p) == 2 and _num(p[0]) is not None else None
def _issue_label(t):
    p = t.split(); return {"number": _num(p[0]), "label": p[1]} if len(p) == 2 and _num(p[0]) is not None else None
def _tell(t): return {"text": UNTRUSTED + t} if t else None
def _ask_owner(t):
    p = [x.strip() for x in t.split("|")]; head = p[0].split() if p else []      # #3737: <window> <keep> | <title> | <reco> | <why> | <yes> | <no> | <question>
    return {"window": head[0], "keep": head[1], "title": p[1], "reco": p[2], "why": p[3], "yes": p[4], "no": p[5], "question": p[6]} if len(p) == 7 and len(head) == 2 and all(p[1:]) else None
def _todo(t):
    p = [x.strip() for x in t.split("|")]
    head = p[0].split()      # #5668: <project> <keep>
    if not 3 <= len(p) <= 6 or not all(p[:3]) or len(head) != 2: return None
    a = {"project": head[0], "keep": head[1], "title": p[1], "steps": p[2]}
    if len(p) > 3 and p[3]: a["why"] = p[3]
    if len(p) > 4 and p[4]: a["why_you"] = p[4]
    if len(p) > 5 and p[5]: a["waits"] = p[5]      # #6733: what waits for the step; without it the card is listed as waiting
    return a
def _none(t): return {} if not t else None
def _card(t): return {"number": _num(t)} if _num(t) is not None else None
def _ci(t): return {} if not t else {"number": _num(t)} if _num(t) is not None else None
TYPED = {"COMMENT": ("issue_comment", "COMMENT <issue> <text>", _issue_text), "LABEL": ("issue_label", "LABEL <issue> <label>", _issue_label),
         "UNLABEL": ("issue_unlabel", "UNLABEL <issue> <label>", _issue_label), "TELL ORCHESTRATOR": ("task_orchestrator", "TELL ORCHESTRATOR <text>", _tell),
         "TELL EXECUTOR": ("task_executor", "TELL EXECUTOR <text>", _tell), "ASK OWNER": ("ask_owner", "ASK OWNER <window> <keep> | <title> | <reco> | <why> | <yes> | <no> | <question>", _ask_owner),
         "TODO ADD": ("owner_todo_add", "TODO ADD <project> <keep> | <title> | <steps> [| <why> [| <why_you> [| <waits>]]]", _todo),
         "CI": ("ci_state", "CI [<pr>]", _ci), "CARD": ("task_card", "CARD <issue>", _card), "BUGS": ("open_bugs", "BUGS", _none),
         "QUESTIONS": ("owner_questions_open", "QUESTIONS", _none), "USAGE": ("usage_line", "USAGE", _none), "THROUGHPUT": ("throughput", "THROUGHPUT", _none),
         "CUTOVER": ("cutover_state", "CUTOVER", _none)}
TYPED_RE = re.compile("(" + "|".join(sorted((re.escape(k) for k in TYPED), key=len, reverse=True)) + r")(?:\s+(\S.*))?", re.S)
ALARM_EVERY = 3600       # one inspector alarm per refusal kind and hour

def _alarm_once(kind, alarm, home, now):
    import tiers as TI
    p = TI.home(home) / "audit" / "dot_exec_alarm.json"
    try: seen = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): seen = {}
    if not isinstance(seen, dict): seen = {}
    if now - seen.get(kind, 0) < ALARM_EVERY: return False
    seen[kind] = now
    try: p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(seen), encoding="utf-8")
    except OSError: pass
    alarm(f"DOT REQUEST REFUSED (#3352): a typed verb hit {kind}; see the private audit log"); return True

def typed(m, call, alarm, home, clock):
    """-> ('ok'|'no', text). The refusals (wrong arguments, hard stop) are one audit line each, never the text."""
    verb, text = m[1], " ".join((m[2] or "").split()); op, usage, parse = TYPED[verb]
    args = parse(text)
    if args is None:
        D._audit(op, {}, "refused", "wrong arguments", home, clock()); _alarm_once("wrong_arguments", alarm, home, clock())
        return "no", _line("wrong arguments: use " + usage)
    kind = D.hard_stop(op, args)
    if kind:
        D._audit(op, args, "denied", "hard stop " + kind, home, clock()); _alarm_once(kind, alarm, home, clock())
        return "no", _line(D.DENIED_MSG.format(kind=kind))
    r = call(op, args)
    return ("ok", _line(r["out"] or "done")) if r["ok"] else ("no", _line(r["out"] or r["reason"]))

ANSWER_MAX = 500          # the snapshot text is a few short parts, #2279

def _line(s): return " ".join(str(s).split())[:ANSWER_MAX]

DO_RE = re.compile(r"DO(?:\s+(\S.*))?", re.S)      # #3715 DO <task> "<owner words>": an owner worker, behind the owner's private switch (dot_do.py)

def wants_answerer(body):
    """#3354 True for a request the answerer run (dot_answerer.py) may take: `ASK <text>` and any text that is no verb at all, with no hard stop in it.
    Never DO, a typed verb, ADD TASK (it is filed and the inspector sees it), STATUS or an empty ASK. The bridge asks this AFTER the code-answered status check."""
    b = (body or "").strip()
    if not b or DO_RE.fullmatch(b) or TYPED_RE.fullmatch(b): return False
    m = VERB.fullmatch(b)
    if m:
        if m[1] != "ASK" or not " ".join((m[2] or "").split()): return False
        b = " ".join(m[2].split())
    return not D.hard_stop("status", {"question": b})

APPROVE_RE = re.compile(r"APPROVE\s+(\S+)\s+(?:\"([^\"]+)\"|\u201c([^\u201d]+)\u201d)", re.S)      # #4713 APPROVE <PR|card key|all> "<owner words>"

_YES = r"(?:approved?|yes|ok|okay|כן|אשר|אשרי|תאשר|תאשרי|מאשר|מאשרת|מאושר|אישור)"
_ALL = r"(?:all|everything|הכל|הכול|כולם)"

def bound(ref, quote):
    """#5925 '' when the owner's words are, as a whole, a yes to THIS ref: yes word(s), an optional את / PR / #, then the PR number, the card key or 'all'. An allow list: any other word
    (a negation in any spelling, a condition, a question) is not a yes. Else why not."""
    pr = re.search(r"/pull/(\d+)", ref) or re.fullmatch(r"(\d+)", ref)
    want = _ALL if ref.lower() == "all" else r"(?:https://\S+/pull/)?" + pr[1] if pr else "(?-i:" + re.escape(ref) + ")"
    ok = re.fullmatch(_YES + r"(?:[\s,]+" + _YES + r")*[\s,]+(?:את\s+)?(?:ה-?)?(?:PR\s*)?#?\s*" + want + r"\s*[.!]*", D._plain(quote).strip(), re.I)
    return "" if ok else "the owner's words are not a plain yes that names what is approved (like: approve " + ref + ")"

def approve(m, owner_said, home=None, clock=time.time):
    """#4713 the Dot passes the owner's approval to the ONE answer function: only when the bridge found the owner's own typed message with these words (owner_said), never the Dot's text."""
    ref, quote = m[1], (m[2] or m[3]).strip()
    if not owner_said or not owner_said(quote): return "no", "not verified: the owner's own message with these words was not found in the last 10 minutes"
    import qwin, dot_do as DO
    ref = qwin.norm_ref(ref)
    why = bound(ref, quote)
    if why: return "no", "refused: " + why
    used, now = f"approve {ref.lower()}: {quote}", clock()
    with DO._lock(home):      # #5925 the same words approve the same ref once
        if DO.quote_used(home, used, now): return "no", "refused: these words were already used for this approval"
        rc, msg = qwin.owner_answer("dot", ref, "approve", quote, verified=True)
        if rc == 0: DO._spend_quote(home, used, now)
    return ("ok" if rc == 0 else "no"), _line(msg)

def execute(body, call=None, alarm=None, rid=None, home=None, clock=time.time, sender=None, channel=None, thread=None, run=None, owner_said=None):
    d = DO_RE.fullmatch((body or "").strip())
    if d:
        import dot_do
        r = dot_do.do(d[1], rid=rid, sender=sender, channel=channel, thread=thread, home=home, clock=clock, alarm=alarm, run=run, owner_said=owner_said)
        return r[0], _line(r[1])
    ap = APPROVE_RE.fullmatch((body or "").strip())
    if ap: return approve(ap, owner_said, home, clock)
    t = TYPED_RE.fullmatch((body or "").strip())
    if t: return typed(t, call or D.call, alarm or (lambda msg: SG.send_via(D._run, "inspector", "[dot>inspector] " + msg)), home, clock)      # #3352
    m = VERB.fullmatch((body or "").strip())
    if not m: return None
    verb, text = m[1], " ".join((m[2] or "").split())
    if verb == "ASK" and not text or verb == "ADD TASK" and not text: return None
    if verb == "ASK":                                           # #2356: free text (analysis, why, plans) is never answered by the script: only the hard-stop refusal is; the rest goes to the inspector
        kind = D.hard_stop("status", {"question": text})
        if not kind: return None
        (alarm or (lambda msg: SG.send_via(D._run, "inspector", "[dot>inspector] " + msg)))(f"DOT REQUEST DENIED (#2034): ASK hits hard stop {kind}")
        return "no", _line(D.DENIED_MSG.format(kind=kind))
    call = call or D.call
    alarm = alarm or (lambda msg: SG.send_via(D._run, "inspector", "[dot>inspector] " + msg))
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
