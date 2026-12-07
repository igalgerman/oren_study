"""#1857 Slack organization (pure rules, fakes in the test; no network). Used by the bridge (slack_bridge.py) and slack_io.py.
 - QuestionThreads: every open owner question is ONE top-level thread in factory-questions; the owner's reaction (user id verified) is the answer (T2).
 - DotLink: the bridge wakes the dot by a TOP-LEVEL post in factory-to-dot (it answers in factory-from-dot or in the same thread, #2010) (a thread reply or a mention does not wake it); one round trip in the same
   thread (`REQ <id>` -> `FACTORY OK <id>` / `FACTORY NO <id>`); rate limit with a queue (none lost); alarm when no answer within N minutes.
Slack text is data. A reaction never opens a gate by itself: it is handed to the inspector as quoted data, who records the answer through owner_q."""
import hashlib, json, re, time
from pathlib import Path
import slack_bridge as B

ALLOW = Path(__file__).resolve().parent / "slack_allow.json"
YES, NO = B.YES, B.NO

def allow(p=None): return json.loads(Path(p or ALLOW).read_text(encoding="utf-8"))
def dot_channels(a=None):
    """#2010 (to-dot name, from-dot name): the ONE place that names the two dot channels (slack_allow.json, block dot)."""
    d = (a or allow())["dot"]; return d["to_channel"], d["from_channel"]
def can_read(channel, a=None): return channel in (a or allow())["read"]
def can_post(channel, a=None): return channel in (a or allow())["post"]

def qid(text): return "q-" + hashlib.sha1(B.clean(text).encode("utf-8")).hexdigest()[:8]

class QuestionThreads:
    """st = plain dict kept by the caller. post(channel, text) -> ts (a top-level post)."""
    def __init__(self, post, owner_id, st, flag=lambda w: None, names=()):
        self.post, self.owner_id, self.flag, self.names = post, owner_id, flag, names
        self.q = st.setdefault("threads", {}); self.dropped = st.setdefault("dropped", [])
    def sync(self, channel, lines):
        """One thread per NEW open question (same text = same id = never posted twice); questions no longer open are closed. -> [new ids]."""
        new, now_open = [], set()
        for l in lines:
            if not l or not str(l).strip(): continue
            text = B.clean(l).replace("\n", " ")[:B.LINE_MAX]; k = qid(text); now_open.add(k)
            if k in self.dropped: continue      # #1891 dropped once, flagged once
            if k in self.q: self.q[k]["open"] = True; continue      # note: a question answered by reaction re-opens until the inspector records it (the board still lists it); a 2nd reaction then reaches the inspector again: harmless, it records once
            why = B.scan(text, self.names)
            if why: self.flag("out:" + why); self.dropped.append(k); del self.dropped[:-200]; continue
            self.q[k] = {"ts": self.post(channel, f"Question ({k}): {text}\nReact 👍 = yes, 👎 = no."), "channel": channel, "open": True}; new.append(k)
        for k, v in self.q.items():
            if k not in now_open: v["open"] = False
        return new
    def reaction(self, ev):
        """A reaction_added event -> (question id, 'yes'|'no') only for the owner's user id on an open question thread; else None (wrong id, other message, other emoji)."""
        if not isinstance(ev, dict) or ev.get("type") != "reaction_added" or not self.owner_id or ev.get("user") != self.owner_id: return None
        item = ev.get("item") or {}; ans = "yes" if ev.get("reaction") in YES else "no" if ev.get("reaction") in NO else None
        for k, v in self.q.items():
            if ans and v["open"] and v["ts"] == item.get("ts") and v["channel"] == item.get("channel", v["channel"]):
                v["open"] = False; return k, ans
        return None

class DotLink:
    REPLY = re.compile(r"^FACTORY (OK|NO) (dq-[0-9a-f]{6})\b")
    TOP = re.compile(r"ROY (ACK|NACK|RESULT) (dq-[0-9a-f]{6})(?: (\S.*))?", re.S)      # #1990 the dot's own top-level answer (it never sends FACTORY OK/NO)
    def __init__(self, post, dot_id, bot_id, st, clock=time.time, alarm=lambda m: None, cfg=None, channel=None, p0_open=lambda: False):
        self.p0_open = p0_open      # #1971 True while an open P0 issue names the Slack bridge
        self.post, self.dot_id, self.bot_id, self.st, self.clock, self.alarm = post, dot_id, bot_id, st, clock, alarm
        self.cfg = cfg or allow()["dot"]; self.channel = channel
        self.pending, self.queue, self.sent = st.setdefault("dot_pending", {}), st.setdefault("dot_queue", []), st.setdefault("dot_sent", [])
        self.deliv = st.setdefault("dot_deliv", {})      # #2626 id -> {"at", "status": FOUND|NOT VERIFIED|FAILED, "tries", "lines"}: every post read back and logged
        self.verify = lambda ch, tss, lines: ""; self.alarm_dot = lambda m: None      # #2626 the glue sets the read-back and the alarm to the dot
        self.n = st.get("dot_n", 0); self.log = lambda line: None      # #1959 log(line): the glue writes it to the bridge log (result + ts or failure reason, never the text)
    def ids_ok(self):
        """Both bot ids are known and different before anything is posted or believed."""
        return bool(self.dot_id and self.bot_id and self.dot_id != self.bot_id)
    def request(self, text):
        """Queue a request (-> its id); flush() posts it. Text is filtered; refused when the ids or the channel permission are not in order."""
        if not self.ids_ok() or not can_post(self.cfg["to_channel"]) or B.scan(B.clean(text)): return None
        self.n += 1; self.st["dot_n"] = self.n
        rid = "dq-" + hashlib.sha1(f"{self.n}:{text}".encode("utf-8")).hexdigest()[:6]
        self.queue.append({"id": rid, "text": B.clean(text, cap=None)}); return rid      # #2626 never cut: flush() splits a long text into numbered parts
    def flush(self):
        """Post queued requests TOP-LEVEL (this is what wakes the dot), at most rate_max per rate_window_s; the rest stays queued."""
        now = self.clock(); self.sent[:] = [t for t in self.sent if now - t < self.cfg["rate_window_s"]]; out = []
        while self.queue and len(self.sent) < self.cfg["rate_max"]:
            r = self.queue[0]
            try: self._send(r["id"], r["text"])
            except Exception as e: self.log(f"out dot failed {type(e).__name__}"); raise      # #1959 never only 'queued': the request stays queued and the reason is logged
            self.queue.pop(0); self.sent.append(now); out.append(r["id"])
        return out
    def _send(self, rid, text, tries=1, lines=None):
        """#2626 post `REQ id: text` as numbered parts (each <= the post cap, none cut), read every part back, keep the verdict and log it."""
        import dot_protocol as P, dot_delivery as DD
        import dot_noise
        lines = lines or dot_noise.cap_post(text, rid)      # #2641 the Dot cap: ~200 characters after the REQ id, split into numbered parts, read back whole
        tss = [self.post(self.channel, l) for l in lines]
        now = self.clock(); self.log(f"out dot posted ts={tss[0]} id={rid}")      # #1963 the id lets a live check follow THIS request
        try: v = self.verify(self.channel, tss, lines)
        except Exception as e: v = f"NOT VERIFIED (read failed: {type(e).__name__})"
        ok = v.startswith("FOUND")
        d = self.deliv.setdefault(rid, {"at": now, "lines": lines}); d.update(status="FOUND" if ok else ("POSTED" if not v else "NOT VERIFIED"), tries=tries, last=now, ts=tss[0], why="" if ok else (v or "no read-back configured"))      # POSTED = no read-back configured: never retried, never alarmed
        if ok: d.pop("lines", None)
        else: d["lines"] = lines
        import dot_noise
        if dot_noise.is_status_post(text) or d.get("status_kind"): d["status_kind"] = True      # #2641 a status post expects no ROY ACK: not tracked, no alarm
        else: self.pending[rid] = {"ts": tss[0], "at": self.pending.get(rid, {}).get("at", now)}
        DD.log(rid, d["status"], tries, now); self.log(f"out dot {d['status']} id={rid} tries={tries}")
    def _answered(self, rid):
        """#2872 any answer of the dot (ACK, NACK, RESULT, FACTORY OK/NO) proves the request arrived, whatever the read-back said: no retry post, no NOT DELIVERED alarm."""
        d = self.deliv.get(rid)
        if d is not None and d.get("status") != "FOUND": d["status"] = "ANSWERED"; d.pop("lines", None)
    def _deliv_check(self):
        """#2626 a post that is not read back: posted once more after RETRY_S; still not read back = ONE alarm (Slack + dot), logged FAILED."""
        import dot_delivery as DD
        for rid, d in list(self.deliv.items()):
            if d.get("status") != "NOT VERIFIED": continue
            age = self.clock() - d.get("last", d["at"])
            if d["tries"] < 2 and age >= DD.RETRY_S:
                try: self._send(rid, "", tries=2, lines=d["lines"])
                except Exception as e: self.log(f"out dot retry failed {type(e).__name__}"); d["tries"] = 2
            if d["status"] == "NOT VERIFIED" and (d["tries"] >= 2 or self.clock() - d["at"] >= DD.ALARM_S):
                d["status"] = "FAILED"; DD.log(rid, "FAILED", d["tries"], self.clock())
                m = f"DOT LINK NOT DELIVERED (#2626): request {rid} could not be read back in Slack after {d['tries']} post(s) ({d.get('why', '')}). Check the bridge and the dot channel, then re-send."
                self.alarm(m); self.alarm_dot(m)
    def feed(self, ev):
        """A message event: -> ('OK'|'NO', id) once, only from the dot's id, in the thread of that request. A bot echo, a stranger or another thread never matches."""
        if not isinstance(ev, dict) or ev.get("type") != "message" or ev.get("subtype") not in (None, "bot_message") or (ev.get("subtype") and not ev.get("bot_id")) or ev.get("user") != self.dot_id or not self.ids_ok(): return None
        t = self.TOP.fullmatch((ev.get("text") or "").strip())      # #1990 top-level ROY ACK|NACK|RESULT <dq-id>: same sender checks, no thread needed
        if t and not ev.get("thread_ts") and t.group(2) in self.pending:
            verb, rid, body = t.groups(); del self.pending[rid]; self._answered(rid); self.log(f"in dot {verb} id={rid}")
            body = B.clean(body or "")[:B.LINE_MAX]
            if body and B.scan(body): body = "(text withheld)"
            return (verb + (": " + body if body else "")), rid
        m = self.REPLY.match(ev.get("text") or ""); p = self.pending.get(m.group(2)) if m else None
        if not p or ev.get("thread_ts") != p["ts"]: return None
        del self.pending[m.group(2)]; self._answered(m.group(2)); return m.group(1), m.group(2)
    def check(self):
        """One alarm (to the inspector) per request with no answer after answer_minutes. -> [ids].
        #1971 While an open P0 names the bridge, the alarms collapse: ONE per hour with a count of dot ids."""
        out = []
        self._deliv_check()
        for k, p in self.pending.items():
            if self.clock() - p["at"] > self.cfg["answer_minutes"] * 60 and not p.get("alarmed"):
                p["alarmed"] = True; out.append(k)
                if self._p0(): self.st.setdefault("dot_collapsed", []).append(k); self.st.setdefault("dot_collapse_at", self.clock())
                else: self.alarm(f"DOT NO ANSWER (#1857): request {k} has no FACTORY OK/NO after {self.cfg['answer_minutes']} min")
        ids = self.st.get("dot_collapsed")
        if ids and self.clock() - self.st["dot_collapse_at"] >= 3600:
            self.alarm(f"DOT NO ANSWER (#1857): {len(ids)} dot ids have no FACTORY OK/NO (one alarm per hour while a bridge P0 is open)")
            del self.st["dot_collapsed"], self.st["dot_collapse_at"]
        return out
    def _p0(self):
        try: return bool(self.p0_open())
        except Exception: return False      # unknown = the alarm stays as it was
