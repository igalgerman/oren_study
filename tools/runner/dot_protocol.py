#!/usr/bin/env python3
"""#2076 Dot protocol, Factory side (page: docs/agents/dot-protocol.md). Every Roy request gets, in order: a quick receipt `FACTORY ACK <id>`, then ONE substantive answer
(`FACTORY OK|NO <id> <text>`), or `FACTORY ETA <id> <reason, time>`, or `FACTORY BLOCKED <id> <reason>`. A receipt alone never closes a request.
State per request id (rec["state"] in the bridge's roy_req record): received -> answered | eta-given | blocked.
 - 10 min with no substantive answer: the bridge posts the ETA line itself and raises ONE alarm per hour with a count.
 - A nudge from Roy's id in the request's thread ("nudge", "follow-up", "cannot find") reopens it; the next tick answers (status-type: built from startup.py state, no human).
 - Our own requests (FACTORY TASK, dq-): no ROY ACK/NACK in 15 min = ONE alarm. A NACK keeps its reason on the record.
 - Read after write: every reply/post is read back (conversations.history|replies): `FOUND k of n` or `NOT VERIFIED (reason)` is kept on the record and in the log.
 - A long text is split into numbered parts `(1/3)` under POST_CAP, each part read back; above MAX_PARTS the last part says so (never a silent cut)."""
import html, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import israel_time
import dot_latency as _L      # #2739

POST_CAP, MAX_PARTS = 900, 6        # characters per Slack post (the bridge cap is 1000), parts per message
ETA_AFTER_S, OWN_ACK_S, ALARM_GAP_S = 10 * 60, 15 * 60, 3600
OWN_STALE_S = 6 * 3600      # #2117 a dq- request with no ACK after 6 h is dropped from the own/alarm set (one log line), never counted again. "Older than its run" means exactly this: an id 1-6 h old from an earlier run still counts (and can alarm) once until it is 6 h old
MIG_HISTORY_TRIES = 3       # note of PR #2130: a refused history read is flagged once and given up after this many ticks
POSTED_RE = re.compile(r"(?:FACTORY )?(?:ANSWER|CONFIRM|STATUS|INFO) ([A-Za-z0-9_-]{4,40})\b")      # #2117 a post in the dot channel that starts with this closes the roy_req of that id
NUDGE_RE = re.compile(r"(?i)\b(nudge|follow[- ]?up|cannot find|can'?t find|still waiting|any update|no answer|did not get|didn'?t get)\b")
STATUS_RE = re.compile(r"(?i)\s*(?:please\s+)?(?:status|what(?:'s| is| are)\s+(?:running|in progress|going on|active)|how(?:'s| is) it going)(?:\s+please)?\W*")      # the WHOLE request is a status question (fullmatch): "change the status of issue 5" is a real request
HEAD_RE = re.compile(r"FACTORY (?:OK|NO|ACK|INFO|ETA|BLOCKED) [A-Za-z0-9_-]{4,40}")
is_status = lambda body: bool(STATUS_RE.fullmatch(body or ""))

def tidy(text):
    """Control characters out, runs of spaces folded; NO cut (the cut is split_parts' job)."""
    import slack_bridge as B
    return B.clean(text, cap=None)

def split_parts(text, cap=POST_CAP, head="", max_parts=MAX_PARTS):
    """-> list of posts, each <= cap characters. A text that fits is ONE post, unchanged. Else `(i/n) ` numbers every part (after `head`, so each part keeps its verb and id);
    more than max_parts: the last part ends with `…[cut, N chars more]`."""
    text = str(text or "").strip()
    if len(text) <= cap: return [text]
    body = text[len(head):].strip() if head and text.startswith(head) else text
    pre = lambda i, n: (head + " " if head else "") + f"({i}/{n}) "
    def pack(n):
        room, chunks, cur = cap - len(pre(n, n)), [], ""
        for word in body.split(" "):
            while len(word) > room:      # one word longer than a post: hard slices
                if cur: chunks.append(cur); cur = ""
                chunks.append(word[:room]); word = word[room:]
            if cur and len(cur) + 1 + len(word) > room: chunks.append(cur); cur = word
            else: cur = f"{cur} {word}" if cur else word
        if cur: chunks.append(cur)
        return chunks
    for n in range(2, max_parts + 1):
        chunks = pack(n)
        if len(chunks) <= n: return [pre(i + 1, len(chunks)) + c for i, c in enumerate(chunks)]
    chunks = pack(max_parts); kept = chunks[:max_parts]
    note = f" …[cut, {len(' '.join(chunks[max_parts:]))} chars more]"
    kept[-1] = kept[-1][:cap - len(pre(max_parts, max_parts)) - len(note)] + note
    return [pre(i + 1, max_parts) + c for i, c in enumerate(kept)]

def head_of(line):
    m = HEAD_RE.match(line or ""); return m.group(0) if m else ""

_LINK_RE = re.compile(r"<((?:https?|mailto):[^<>|\s]+)(?:\|([^<>]*))?>")
def _unlink(t):
    """#2974 Slack wraps a bare domain as <http://d.com|d.com> (or <url>): back to the posted text. Run BEFORE html.unescape (a posted literal <x> comes back as &lt;x&gt;)."""
    return _LINK_RE.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), t)

def verify(br, channel, tss, lines, thread=None):
    """Read every posted line back. -> '' (read-back not configured) | 'FOUND k of n' | 'NOT VERIFIED (reason)'. A failed read is NOT VERIFIED with its reason (the post happened: never reposted)."""
    rb = getattr(br, "readback", None)
    if rb is None or not tss or not all(tss): return ""
    found, why = 0, ""
    for i, (ts, line) in enumerate(zip(tss, lines), 1):
        try: got = rb(channel, ts, thread)
        except Exception as e: return f"NOT VERIFIED (read failed: {str(e)[:60]})"
        if isinstance(got, list): got = next((m.get("text") for m in got if isinstance(m, dict) and str(m.get("ts")) == str(ts)), None)      # #2074 read() returns the message dicts
        if got is not None and " ".join(html.unescape(_unlink(str(got))).split()) == " ".join(line.split()): found += 1      # Slack sends & < > back as &amp; &lt; &gt;
        elif not why: why = f"message not found, part {i}" if got is None else f"text differs, part {i}"      # #2872 which part, never its text
    return f"FOUND {found} of {len(lines)}" if found == len(lines) else f"NOT VERIFIED ({why}, {found} of {len(lines)} found)"

def post_lines(br, channel, thread, lines, rec=None):
    """Post each line in the thread (from rec['posted_n'] on, so a retry never repeats a part), then read all back. -> the verify verdict."""
    start = (rec or {}).get("posted_n", 0) if rec is not None else 0
    tss = list((rec or {}).get("posted_ts", [])) if rec is not None else []
    for i in range(start, len(lines)):
        ts = br.reply(channel, thread, lines[i]); tss.append(ts)
        if rec is not None: rec["posted_n"], rec["posted_ts"] = i + 1, tss
    br.stats["last_out"] = br.clock()
    v = verify(br, channel, tss[-len(lines):], lines, thread if thread != tss[-1] else None)
    if v: br.outlog(f"out reply {v} ts={tss[-1] if tss else ''}")
    if v.startswith("NOT VERIFIED"): br.flag("out:not-verified")
    return v

def status_text(raw, now=None):
    """The one-line status for a status-type request, built from the lines of `startup.py state`: active PRs, lanes, blockers."""
    L = [l.rstrip() for l in str(raw or "").splitlines() if l.strip()]
    prs = [l.strip() for l in L if l.startswith("  #")]
    top = {l.split(":", 1)[0]: l.split(":", 1)[1].strip() for l in L if not l.startswith(" ") and ":" in l}
    pr_n = top.get("open PRs", "unknown"); iss = top.get("open issues", "unknown")
    m = re.search(r"\bblocked (\d+)", iss); blocked = m.group(1) if m else "0"
    gov = top.get("governor", "unknown").replace("lanes=", "lanes ").replace("stop=", "stop ").replace("pct=", "used % ")
    freeze = top.get("freeze", "unknown")
    parts = [f"STATUS {israel_time.fmt(now)} Israel time", f"lanes: {gov}", f"active PRs: {pr_n}" + (": " + "; ".join(prs[:8]) if prs else ""),
             f"blockers: blocked {blocked}" + (", factory FROZEN" if freeze.upper() == "FROZEN" else ""), f"issues: {iss}"]
    return " | ".join(parts)

class RoyProtocol:
    def __init__(self, br, status_fn=None):
        self.br, self.status_fn, self.board_fn = br, status_fn, None
        self.st = br.state.setdefault("roy_proto", {"alarm_at": 0, "ids": [], "own": {}, "own_alarm_at": 0, "own_ids": [], "ver_alarm": []})
    def now(self): return self.br.clock()

    # ---- receipt, answers ----
    def received(self, rid, body):
        r = self.br.roy[rid]; r["state"], r["state_at"], r["body"] = "received", self.now(), " ".join(str(body).split())[:200]
        r["verified"] = self._post(rid, [f"FACTORY ACK {rid}"])
    def answered(self, rid, verdict, text):
        """Called by Bridge.answer: ok with text, no, eta, blocked move the state; ok with no text is only a receipt (the request stays open)."""
        r = self.br.roy[rid]; now = self.now()
        if verdict == "ok" and not text: _L.stamp(r, "assigned", now); return      # #2739 a receipt: someone owns it, not an answer
        _L.stamp(r, "assigned" if verdict in ("eta", "blocked") else "answered", now)
        r["state"], r["state_at"] = {"ok": "answered", "no": "answered", "eta": "eta-given", "blocked": "blocked"}[verdict], now
        if verdict == "ok": r["detail"] = text
        r["nudged"] = False; self.br.noise.handled(rid)      # #2641 later dot lines for this id are noise
    def _post(self, rid, lines):
        r = self.br.roy[rid]
        try: return post_lines(self.br, r["channel"], r["ts"], lines)
        except Exception: self.br.flag("out:post-failed"); return "NOT VERIFIED (post failed)"

    # ---- status-type requests: answered by code from the live state ----
    def auto_status(self, rid):
        """-> True when a status answer was posted (no human). No live state: False, the request goes on as before (never an invented answer)."""
        if self.status_fn is None or not is_status(self.br.roy[rid].get("body")): return False
        try: raw = self.status_fn()
        except Exception: self.br.flag("out:status-failed"); return False
        if not raw or "unknown" in raw.splitlines()[0] and len(raw.splitlines()) < 2: return False
        return self.br.answer(rid, "ok", detail=status_text(raw, self.now()), by="script") == "answered"

    # ---- #2117 a real answer posted in the dot channel closes the request; one-time cleanup ----
    def posted(self, text):
        """A bridge-visible post in the dot channel. If it STARTS with [FACTORY ]ANSWER|CONFIRM|STATUS|INFO <id> of an open request, close it. -> the id or ''."""
        m = POSTED_RE.match(str(text or "").lstrip())
        r = self.br.roy.get(m.group(1)) if m else None
        if not r or r.get("answered"): return ""
        rid = m.group(1)
        r["state"], r["state_at"], r["answered"], r["nudged"] = "answered", self.now(), True, False; _L.stamp(r, "answered", self.now()); _L.set_by(r, "inspector")      # #3355
        self.br.noise.handled(rid); self.st["ids"] = [i for i in self.st["ids"] if i != rid]; self.br.outlog(f"proto closed {rid} by a posted answer line (#2117)")
        return rid
    def migrate(self, now):
        """#2117 once: drop the old dq ids from the own/alarm set, close open requests that already have an answer line in the dot channel history. No Slack post."""
        br = self.br
        if not self.st.get("mig2117_own"):
            ats = {**{k: o.get("at") for k, o in self.st["own"].items()}, **{k: p.get("at") for k, p in (br.dot.pending if br.dot is not None else {}).items()}}
            gone = [k for k in list(self.st["own"]) + list(br.dot.pending if br.dot is not None else []) if str(k).startswith("dq-")
                    and not (isinstance(ats.get(k), (int, float)) and now - ats[k] < OWN_ACK_S)]      # note of PR #2130: only ids older than the ACK window; a fresh one (made at the upgrade) keeps its normal flow
            for k in set(gone): self.st["own"].pop(k, None); (br.dot.pending.pop(k, None) if br.dot is not None else None)
            self.st["own_ids"] = [k for k in self.st["own_ids"] if k not in gone]; self.st["mig2117_own"] = True
            br.outlog(f"proto migration #2117: dropped {len(set(gone))} old dq ids from the own/alarm set")
        hist = getattr(br, "history", None); ch = br.dot_channel
        if hist is None or not ch: self.st["mig2117"] = True; return
        try: msgs = hist(ch)
        except Exception:      # no history yet: retried on the next tick, flagged once, given up after MIG_HISTORY_TRIES (note of PR #2130)
            n = self.st["mig_hist_fail"] = self.st.get("mig_hist_fail", 0) + 1
            if n == 1: br.flag("proto:migrate-history")
            if n >= MIG_HISTORY_TRIES: self.st["mig2117"] = True; br.outlog(f"proto migration #2117: history unreadable after {n} tries, given up")
            return
        n = sum(1 for m in msgs if isinstance(m, dict) and self.posted(m.get("text")))
        self.st["mig2117"] = True; br.outlog(f"proto migration #2117: closed {n} open requests from the dot channel history")

    # ---- nudge ----
    def nudge(self, ev):
        """A thread post by Roy's id in a known request's thread with nudge words -> reopen it, True (handled). Anyone else, any other text: False.
        #5244: a `ROY ACK|NACK <id>` line for another id is that request's ack, whatever its reason says: False (the factory or the DotLink handles it)."""
        br = self.br
        if not (isinstance(ev, dict) and ev.get("type") == "message" and br.roy_id and ev.get("user") == br.roy_id and ev.get("thread_ts") and ev.get("thread_ts") != ev.get("ts")): return False
        if ev.get("edited") or br._effective_subtype(ev) or not isinstance(ev.get("text"), str) or not NUDGE_RE.search(ev["text"]): return False
        import dot_factory; ack = dot_factory.ACK_RE.fullmatch(ev["text"].strip())
        for rid, r in br.roy.items():
            if r["channel"] == ev.get("channel") and r["ts"] == ev["thread_ts"] and r.get("state"):
                if ack and ack.group(2) != rid: return False
                if r.get("nudge_ts") == ev.get("ts"): return True      # a redelivered event
                r["nudge_ts"], r["nudged"], r["state"], r["state_at"] = ev.get("ts"), True, "received", self.now()
                if not is_status(r.get("body")) and not r.get("detail"):
                    br.send("inspector", f"ROY NUDGE (#2076): Roy nudged request {rid} (no answer text yet). Answer with text: python3 tools/runner/slack_io.py answer {rid} ok --text '<answer>' --as inspector")
                return True
        return False

    # ---- the tick (Bridge.flush) ----
    def tick(self):
        now = self.now()
        if not self.st.get("mig2117"): self.migrate(now)      # #2117 first: a request that already has an answer line gets no ETA
        for rid, r in list(self.br.roy.items()):
            if r.get("state") != "received": continue
            nudged = r.get("nudged")
            if not nudged and now - r.get("state_at", now) < ETA_AFTER_S: continue
            r["nudged"] = False
            if self.auto_status(rid): continue
            if nudged and r.get("detail"):      # reopened by a nudge: the answer, text visible, once more
                r["answered"], r["posted_n"], r["posted_ts"] = False, 0, []; r["state"], r["state_at"] = "answered", now; self.br._post_answer(rid); continue
            self._eta(rid, r, now)
        ids = [i for i, r in self.br.roy.items() if r.get("state") == "eta-given"]
        if self.st["ids"] and now - self.st["alarm_at"] >= ALARM_GAP_S:      # #4788 no inspector wake: ONE board count line (no model run); the ETA line to the dot already went out
            n = len(ids); self.st["alarm_at"], self.st["ids"] = now, []
            self.board_count(n, ids)
        self.own_tick(now)
    def board_count(self, n, ids):
        """#4788 open dot requests with no answer text: one count line in the bridge log and, when the glue set `board_fn`, on the board. Never an hc message, never a model wake."""
        self.st["open_n"] = n; self.br.outlog(f"proto open requests {n}")
        if self.board_fn:
            try: self.board_fn(n, ids)
            except Exception: self.br.flag("proto:board-feed")
    def _eta(self, rid, r, now):
        line = f"FACTORY ETA {rid} no answer text yet (asked {israel_time.fmt(now)[-5:]} Israel time), the inspector has it and will answer with text"
        r["state"], r["state_at"] = "eta-given", now; r["verified"] = self._post(rid, [line]); self.st["ids"].append(rid)

    def drop(self, ids):
        """#3986 ids closed in the ask registry: out of the own set and of the ids queued for the next DOT NO ROY ACK alarm."""
        ids = set(ids)
        for k in [k for k in self.st["own"] if k in ids]: del self.st["own"][k]
        self.st["own_ids"] = [i for i in self.st["own_ids"] if i not in ids]

    # ---- our own requests to the dot: ROY ACK within 15 min, else ONE alarm ----
    def own_tick(self, now):
        import dot_factory      # here, not at the top: dot_factory imports slack_bridge, which imports this module
        is_info = dot_factory.is_info
        br, own = self.br, self.st["own"]
        src = {k: a.get("first_at", a["at"]) for k, a in ((br.factory.acks if br.factory is not None else {}) or {}).items() if a["state"] in ("sent", "no-ack") and not is_info(k)}
        if br.dot is not None: src.update({k: p["at"] for k, p in br.dot.pending.items() if not is_info(k)})
        for k in [k for k, at in src.items() if str(k).startswith("dq-") and now - at >= OWN_STALE_S]:      # #2117 too old: out of the alarm set, once
            del src[k]; own.pop(k, None); self.st["own_ids"] = [i for i in self.st["own_ids"] if i != k]
            if br.dot is not None: br.dot.pending.pop(k, None)
            br.outlog(f"proto dropped {k}: no ROY ACK after {OWN_STALE_S // 3600} h, not counted again (#2117)")
        self.st["own_ids"] = [i for i in self.st["own_ids"] if i in src]      # #3986 a queued id whose request was closed meanwhile (ack, nack, answer, closed card) is not counted
        for k, at in src.items():
            o = own.setdefault(k, {"at": at, "alarmed": False})
            if not o["alarmed"] and now - o["at"] >= OWN_ACK_S: o["alarmed"] = True; self.st["own_ids"].append(k)
        for k in [k for k in own if k not in src][:]: del own[k]      # acked, nacked or answered: closed
        if self.st["own_ids"] and now - self.st["own_alarm_at"] >= ALARM_GAP_S:
            ids = self.st["own_ids"]; self.st["own_alarm_at"], self.st["own_ids"] = now, []
            br.send("inspector", f"DOT NO ROY ACK (#2076): {len(ids)} of our requests to the dot have no ROY ACK/NACK after {OWN_ACK_S // 60} min: {', '.join(ids[:8])}. Next step: check that the dot's chat is open, then re-send (a late answer still closes it).")
