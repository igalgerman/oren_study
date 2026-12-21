#!/usr/bin/env python3
"""#2641 Dot traffic must not flood the inspector chat. Pure rules, state in a plain dict (the bridge state), no Slack, no network.
 1. Filter (`Noise.admit`): Dot ACK, NACK on duplicates, an already-handled RESULT, and a second line of one request id go to the log, not to the chat. One request id = one chat
    line at most; the suppressed count is kept (`note`) and shown in the daily line. Owner answers, SOS and anything that needs a decision (a dot QUESTION/NEED, an alarm) are never suppressed.
 2. Short posts: `cap_post` splits (never cuts) a Dot post over DOT_CAP characters into numbered parts (dot_protocol.split_parts); the read-back of every part is dot_protocol.verify.
 3. `card_gate`: a routine question is no owner card (goes to the orchestrator); only a real owner decision is. Uses owner_q.non_decision (empty fix-round prompts are #2618 / #1997).
 4. Batch: non-urgent news waits and goes out as ONE summary every BATCH_S; urgent (SOS, decision, alarm) is immediate.
 5. Daily suppressed/delivered count: `daily_line` (health report).
 6. Send queue: `queue_status` (length, oldest age) and `queue_alarm` (oldest > 60 s or length > 40 of 50) with one alarm per gap.
 7. `expects_ack`: a status post (UPDATE/STATUS kind, no question) expects no ROY ACK (no DOT NO ROY ACK alarm)."""
import re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

DOT_CAP, MAX_PARTS, BATCH_S, KEEP_DAYS, KEEP_IDS = 200, 15, 3 * 3600, 14, 500      # DOT_CAP: Dot post cap after the REQ id
IDLE_MERGE_S = 1800      # #2743 the same idle/stale alarm text is sent once per this window
QUEUE_WAIT_S, QUEUE_WARN, QUEUE_MAX, ALARM_GAP_S = 60, 40, 50, 600
NEVER = re.compile(r"(?i)\bSOS\b|SLACK-OWNER-TEXT|owner (reaction|answer)|DOT APPROVAL COUNTS|\bQUESTION\b|dot question|DOT (NO|MESSAGE)|UNANSWERED|STALE|IDLE|ALARM")      # never suppressed
DOT_SRC = re.compile(r"\bROY (ACK|NACK|RESULT)\b|\[dot (acked|refused|result)|FACTORY ACK")
DUP_WORDS = re.compile(r"(?i)duplicat|same card|twice|already (handled|done|fixed)")
ID_RE = re.compile(r"\b((?:dt|dq|sy|r)-[A-Za-z0-9_-]{3,36})\b")
STATUS_RE = re.compile(r"^\s*(?:REQ [A-Za-z0-9_-]+:?\s*)?(?:UPDATE|STATUS)\b")

# #2885: the Dot "nothing came back" alarms are read from ONE digest every BATCH_S, not one wake each (the first look at them is the digest, a real answer still goes at once)
# #5038 bridge alarms with no inspector step now (logged in slack_flags.log, retried by the sender, or the owner is asked again) go there too
DIGEST_ALARM = re.compile(r"DOT NO ACK|DOT NO ROY ACK|ROY REQUEST UNANSWERED|DOT MESSAGE UNANSWERED|DOT LINK NOT DELIVERED"
                          r"|SLACK DROP:|SLACK TOPIC POST FAILED|SLACK QUEUE ALARM|SLACK instant post to the dot REFUSED|DOT APPROVAL DOES NOT COUNT")

IDLE_RE = re.compile(r"\bIDLE\b|\bSTALE\b|NO ANSWER|UNANSWERED")      # #2743 repeating alarms; an SOS or a question is never merged
def idle_key(text): return re.sub(r"\s+", " ", str(text or "")).strip()[:300]
def is_status_post(text): return bool(STATUS_RE.match(text or "")) and "?" not in (text or "")
def expects_ack(text): return not is_status_post(text)      # 7: a status post (UPDATE kind, no question) expects no ACK

def cap_post(text, rid=""):
    """2: -> the lines to post: one if it fits, else numbered parts under DOT_CAP (`REQ id: (i/n) ...`), never cut silently."""
    import dot_protocol as P
    head = f"REQ {rid}:" if rid else ""
    return P.split_parts(f"{head} {text}".strip() if head else text, cap=len(head) + 1 + 8 + DOT_CAP, head=head, max_parts=MAX_PARTS)

def card_gate(question, window=""):
    """3: -> ('card', '') for a real owner decision, ('orchestrator', why) for a routine / empty question."""
    import owner_q
    why = owner_q.non_decision(question, window)
    if not why and not owner_q._bare(question): why = "no question text"
    return ("orchestrator", why) if why else ("card", "")

def day_of(now): return time.strftime("%Y-%m-%d", time.gmtime(now))

class Noise:
    def __init__(self, st, clock=time.time, log=lambda line: None):
        self.suffix = ""
        self.st, self.clock, self.log = st.setdefault("dot_noise", {}), clock, log
        for k, v in (("ids", {}), ("handled", []), ("daily", {}), ("batch", []), ("batch_at", 0), ("q_alarm_at", 0)): self.st.setdefault(k, v)
    def _count(self, key):
        d = self.st["daily"].setdefault(day_of(self.clock()), {"suppressed": 0, "delivered": 0}); d[key] += 1
        for old in sorted(self.st["daily"])[:-KEEP_DAYS]: del self.st["daily"][old]
    def hold_alarm(self, text):
        """#2885 (#5038): True = a Dot no-ack / no-answer / not-delivered (or a no-action bridge) alarm was kept for the digest (nothing is sent now)."""
        if not DIGEST_ALARM.search(str(text or "")): return False
        h = self.st.setdefault("alarm_hold", {"first": 0, "items": []})
        if not h["items"]: h["first"] = self.clock()
        t = str(text)[:300]
        if t not in h["items"]: h["items"].append(t)
        self._count("suppressed"); self.log("noise held a dot alarm for the digest"); return True
    def alarm_digest_due(self, stale=None):
        """#2885: -> ONE digest text once BATCH_S passed since the first held alarm, else ''.
        #4362 stale(text) -> True drops an alarm whose state changed since it was raised (answered by now); all dropped = no digest."""
        h = self.st.get("alarm_hold") or {}
        if not h.get("items") or self.clock() - h.get("first", 0) < BATCH_S: return ""
        items, self.st["alarm_hold"] = h["items"], {"first": 0, "items": []}
        if stale:
            items = [t for t in items if not stale(t)]
            if not items: return ""
        self._count("delivered"); return f"DOT ALARM DIGEST ({len(items)}, #2885):\n- " + "\n- ".join(items)
    def classify(self, text):
        """-> 'real' | 'ack' | 'nack-dup' | 'handled' | 'dup-id' | 'never'. Never suppresses an owner answer, SOS, a question or an alarm."""
        t = str(text or "")
        if NEVER.search(t): return "never"
        if not DOT_SRC.search(t): return "real"
        m = ID_RE.search(t); rid = m.group(1) if m else ""
        if re.search(r"ROY ACK|FACTORY ACK|\[dot acked", t): return "ack"
        if re.search(r"NACK|\[dot refused", t) and DUP_WORDS.search(t): return "nack-dup"
        if rid and rid in self.st["handled"]: return "handled"
        if rid and rid in self.st["ids"]: return "dup-id"
        return "real"
    def handled(self, rid):
        """A request that is done: later RESULT lines for it are noise."""
        if rid not in self.st["handled"]: self.st["handled"] = (self.st["handled"] + [rid])[-KEEP_IDS:]
    def admit(self, text):
        """-> True: deliver to the inspector chat; False: logged only (count kept). One request id = at most one chat line."""
        k = self.classify(text)
        t0 = str(text or "")
        if k == "never" and IDLE_RE.search(t0) and not re.search(r"\bSOS\b|\bQUESTION\b", t0):      # #2743 merge a repeated idle alarm with the same content inside the window
            now, key = self.clock(), idle_key(t0)
            seen, reps = self.st.setdefault("idle_seen", {}), self.st.setdefault("idle_repeats", {})
            for o in [x for x, t in seen.items() if now - t >= IDLE_MERGE_S and x != key]: seen.pop(o, None); reps.pop(o, None)
            if key in seen and now - seen[key] < IDLE_MERGE_S:
                reps[key] = reps.get(key, 0) + 1; self._count("suppressed"); self.log(f"noise suppressed idle repeat n={reps[key]}"); return False
            self.suffix = f" (+{reps.pop(key)} repeats merged)" if reps.get(key) else ""; seen[key] = now      # the sender appends it to the message that ends the window
        if k in ("real", "never"):
            m = ID_RE.search(str(text or "")) if k == "real" and DOT_SRC.search(str(text or "")) else None
            if m: self.st["ids"].setdefault(m.group(1), 0); self.st["ids"] = dict(list(self.st["ids"].items())[-KEEP_IDS:])
            self._count("delivered"); return True
        m = ID_RE.search(str(text or "")); rid = m.group(1) if m else ""
        if rid: self.st["ids"][rid] = self.st["ids"].get(rid, 0) + 1
        self._count("suppressed"); self.log(f"noise suppressed {k} id={rid or '-'} n={self.st['ids'].get(rid, 1)}")
        return False
    def note(self, rid): return f" (+{self.st['ids'][rid]} suppressed)" if self.st["ids"].get(rid) else ""
    # 4: batch
    def news(self, text, urgent=False):
        """-> 'now' (urgent: SOS, decision, alarm: deliver at once) | 'batched' (waits for batch_due)."""
        if urgent or NEVER.search(str(text or "")): self._count("delivered"); return "now"
        if text and text not in self.st["batch"]: self.st["batch"].append(str(text)[:DOT_CAP])
        return "batched"
    def batch_due(self):
        """-> ONE summary text when BATCH_S passed and news waits, else ''."""
        now = self.clock()
        if not self.st["batch"] or now - self.st["batch_at"] < BATCH_S: return ""
        items, self.st["batch"], self.st["batch_at"] = self.st["batch"], [], now
        self._count("delivered"); return f"News summary ({len(items)}): " + " | ".join(items[:10]) + (f" | +{len(items) - 10} more" if len(items) > 10 else "")

def daily_line(st, now=None, day=None):
    """5: the health report line. -> text (always one line, zeros when nothing happened)."""
    d = (st.get("dot_noise") or {}).get("daily", {}).get(day or day_of(now or time.time()), {})
    return f"Dot chat today: {d.get('delivered', 0)} delivered, {d.get('suppressed', 0)} suppressed"

# 6: send queue
def queue_status(rt, now):
    """-> {'len', 'oldest_s', 'text'} from the bridge's rt state; items carry their queued time as the 5th field (older items: now)."""
    q = (rt or {}).get("queue") or []
    ages = [max(0, now - (i[4] if len(i) > 4 else now)) for i in q]
    n, old = len(q), int(max(ages)) if ages else 0
    return {"len": n, "oldest_s": old, "text": f"send queue {n} of {QUEUE_MAX}, oldest {old} s"}
def queue_alarm(rt, st, now):
    """-> alarm text or '': oldest waiting post over QUEUE_WAIT_S, or the queue past QUEUE_WARN of QUEUE_MAX. One alarm per ALARM_GAP_S."""
    s = queue_status(rt, now)
    if not (s["oldest_s"] > QUEUE_WAIT_S or s["len"] > QUEUE_WARN) or now - st.get("q_alarm_at", 0) < ALARM_GAP_S: return ""
    st["q_alarm_at"] = now
    return f"SLACK QUEUE ALARM (#2641): {s['text']}; last send {int(now - st.get('last_out', now))} s ago. Waiting posts are retried, none is dropped."
