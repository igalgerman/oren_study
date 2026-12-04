#!/usr/bin/env python3
"""#1887 Approval through the dot (owner decision 4 Dec 00:05, recorded). The inspector registers a pending question with expect(key, cls):
  class A (merge-OK, T2, normal factory questions): `ROY APPROVE <key> "<owner words>"` from the verified dot id -> the bridge posts `FACTORY CONFIRM <key>: is this
    approval from the owner?` to the dot -> `ROY CONFIRM <key> yes "<owner words>"` within 10 min counts. A no, a wrong id/sender or no answer: does not count, the owner is asked again.
  class B (hard stops): the same AND one 👍 from the owner's own Slack account on a card the bridge posts (either order).
Counting = ONE hc message to the inspector (`DOT APPROVAL COUNTS`, key, quote, sender=dot-relay) to record through the chat-answer path. This module opens no gate itself.
Every step goes to the private audit log (no text, only role/tier/action/result/reason).
#2087 one-time code route (class A only, owner decision 4 Dec, recorded in docs/agents/dot-protocol.md): the Factory posts a random code + the exact action to the PRIVATE owner channel only;
  the owner types the code and `yes, <action>` in his dot chat; the dot relays `ROY CODE <code> "yes, <action>"`. Counts when the sender is the verified dot id, the code is open, unused, younger than 30 min, the question
  is still open, and the words are exactly `yes, <action>`. One use; closing the question revokes it; only a hash of the code is kept. Hard stops (class B) get no code. A relay without a valid code is quoted data."""
import re, secrets, hashlib
import slack_bridge as B, tiers as TI

CONFIRM_S = 10 * 60
CODE_S = 30 * 60
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O/1/I: the owner types it by hand
ACTION_MAX = 200
CODE_RE = re.compile(r'ROY CODE ([A-Z2-9]{8}) "([^"]{1,300})"')
APPROVE_RE = re.compile(r'ROY APPROVE ([A-Za-z0-9_-]{4,40}) "([^"]{1,300})"')
CONFIRM_RE = re.compile(r'ROY CONFIRM ([A-Za-z0-9_-]{4,40}) (yes|no) "([^"]{1,300})"')

class Approvals:
    def __init__(self, state, bridge, card_channel=None, clock=None, names=()):
        self.s, self.br, self.card_channel, self.names = state, bridge, card_channel, names
        self.clock = clock or bridge.clock
    def _audit(self, role, action, result, why): self.br.tiers._audit(role, "T2", action, result, why)
    def expect(self, key, cls, text="", ref="", action=""):
        """The inspector registers an open owner question. B also posts the card the owner reacts to. -> True when registered.
        #1961 with `text` (plain words + recommendation): ONE console owner-question card (self.console, the owner's place for questions) and the same text to
        Slack as a second route. One card per key and per `ref` (PR head) while its question is open. A Slack answer never counts as owner approval (unchanged).
        #1961 the console card is made by dot_request.py (the only place that imports owner_q) BEFORE it queues this op; here only the Slack post and the dedupe."""
        if cls not in ("A", "B") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") or key in self.s: return False
        text = " ".join(B.clean(text).split()); ref = str(ref or "")[:80]; action = " ".join(B.clean(action).split())
        if text and B.scan(text, self.names): return False                              # a name/secret never leaves
        if action and (B.scan(action, self.names) or '"' in action or len(action) > ACTION_MAX): return False
        if ref and any(r.get("ref") == ref and r["state"] in ("waiting", "confirming") for r in self.s.values()): return False
        rec = self.s[key] = {"cls": cls, "state": "waiting", "card": None, "owner_ok": cls == "A", "dot_ok": False, "at": self.clock(), "quote": "", "ref": ref}
        if text:
            ch = self.br.dot_channel
            if ch and self.br.post: self.br.post(ch, text)                              # the second route (the console card already exists)
        if cls == "B":
            ch = self.card_channel() if callable(self.card_channel) else self.card_channel      # resolved now, not at startup (no network at start)
            if not ch or not self.br.post: del self.s[key]; return False
            rec["card"] = self.br.post(ch, f"Hard-stop approval {key}: the dot says yes. React 👍 on THIS message from your own account to confirm (one time).")
        self.br.save()
        if action: self.issue_code(key, action)                                            # #2087 (a class B question is refused there: hard stops get no code)
        return True
    def issue_code(self, key, action):
        """#2087 Open (or replace, when the action changed) the one-time code of a class A question; posted to the private owner channel ONLY. -> True when a code was issued."""
        rec = self.s.get(key); action = " ".join(B.clean(action).split())
        if rec is None or rec["state"] != "waiting" or not action or '"' in action or len(action) > ACTION_MAX or B.scan(action, self.names): return False
        if rec["cls"] != "A": self._audit("dot", "dot_code", "refused", f"hard stop {key}: no code, script-only"); return False
        old = rec.get("code")
        if old and not old["used"] and old["action"] == action and self.clock() < old["exp"]: return False          # already issued, same action
        ch = self.br.owner_channel
        if not ch or not self.br.post or not self.br.owner_id: self.br._owner_channel_missing(); return False
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(8))
        if not self.br.post(ch, f"Approval code {code} for: {action}. To approve, type the code and the words `yes, {action}` in your dot chat. Valid 30 min, one use. "
                                f"Do not share the code; it is only for the dot chat."): return False
        rec["code"] = {"h": self._h(code), "action": action, "exp": self.clock() + CODE_S, "used": False}
        self._audit("factory", "dot_code", "done", f"issued {key} code#{self._h(code)[:8]} action={action}"); self.br.save(); return True
    @staticmethod
    def _h(code): return hashlib.sha256(code.encode()).hexdigest()
    def close(self, key):
        """#2087 Closing a question (answered elsewhere, withdrawn, head moved) revokes its code."""
        rec = self.s.get(key)
        if rec is None or rec["state"] not in ("waiting", "confirming"): return False
        rec["state"] = "closed"; self._audit("factory", "dot_code", "done", f"closed {key}"); self.br.save(); return True
    def _code_line(self, user_id, m):
        """The relayed `ROY CODE <code> "<words>"` line. Always handled (refused with a reason in the audit log, or counted)."""
        h = self._h(m[1]); why = lambda w: (self._audit(self.br.tiers.role(user_id), "dot_code", "refused", f"{w} (sender {user_id}, code#{h[:8]})"), True)[1]
        if not self._dot(user_id): return why("unverified sender: not the verified dot id")
        key, rec = next(((k, r) for k, r in self.s.items() if (r.get("code") or {}).get("h") == h), (None, None))
        if rec is None: return why("wrong code")
        c = rec["code"]
        if c["used"]: return why("code already used")
        if rec["state"] not in ("waiting", "confirming"): return why("question closed")
        if rec["cls"] != "A": return why("hard stop: script-only")
        if self.clock() > c["exp"]: return why("code expired")
        words = B.clean(m[2])
        if B.scan(words, self.names): self.br.flag("in:approval-text"); return why("secret or name in the words")
        norm = lambda t: " ".join(t.lower().replace(",", " ").split()).strip(" .!")
        if not norm(words).startswith("yes "): return why("no explicit confirmation line (yes, <action>)")
        if norm(words) != norm("yes " + c["action"]): return why("action text changed: the words do not match the exact action")
        c["used"] = True; rec.update(dot_ok=True, quote=words)
        self._audit("dot", "dot_code", "done", f"approved {key} who={user_id} code#{h[:8]} action={c['action']}")
        self._count(key, rec, via="one-time code"); self.br.save(); return True
    def _dot(self, user_id): return self.br.tiers is not None and self.br.tiers.role(user_id) in ("dot", "roy")
    def message(self, user_id, text):
        """The dot channel line. -> True when it was an approval protocol line (handled or refused), False otherwise."""
        t = (text or "").strip(); a, c = APPROVE_RE.fullmatch(t), CONFIRM_RE.fullmatch(t)
        k = CODE_RE.fullmatch(t)
        if k: return self._code_line(user_id, k)
        if not (a or c): return False
        if not self._dot(user_id): self._audit(self.br.tiers.role(user_id), "dot_approve", "refused", "sender is not the verified dot id"); return True
        key = (a or c)[1]; rec = self.s.get(key)
        if rec is None or rec["state"] not in ("waiting", "confirming"): self._audit("dot", "dot_approve" if a else "dot_confirm", "refused", "unknown or closed question key"); return True
        quote = B.clean((a or c)[3] if c else a[2])
        if B.scan(quote, self.names): self.br.flag("in:approval-text"); self._audit("dot", "dot_approve", "refused", "secret or name in the words"); return True
        if a:
            if rec["state"] != "waiting": return True
            rec.update(state="confirming", quote=quote, asked=self.clock())
            self.br.outbox({"by": "inspector", "op": "instant", "topic": "dot", "text": f"FACTORY CONFIRM {key}: is this approval from the owner?"})
            self._audit("dot", "dot_approve", "done", "confirm asked"); self.br.save(); return True
        if rec["state"] != "confirming": self._audit("dot", "dot_confirm", "refused", "no approval to confirm"); return True
        if self.clock() - rec["asked"] > CONFIRM_S: return self._fail(key, rec, "no answer in 10 min")
        if c[2] != "yes": return self._fail(key, rec, "the dot answered no")
        rec.update(dot_ok=True, quote=quote); self._audit("dot", "dot_confirm", "done", "yes"); self._count(key, rec); self.br.save(); return True
    def reaction(self, ev):
        """The owner's 👍 on a class B card: his id, that card's ts, once. -> True when it was the card."""
        item = ev.get("item") or {}
        for key, rec in self.s.items():
            if rec["card"] and rec["card"] == item.get("ts") and rec["state"] in ("waiting", "confirming") and rec["cls"] == "B":
                if ev.get("user") != self.br.owner_id or ev.get("reaction") not in ("+1", "thumbsup"): return False
                rec["owner_ok"] = True; self._audit("owner", "owner_card_reaction", "done", "thumbs-up on the card"); self._count(key, rec); self.br.save(); return True
        return False
    def _count(self, key, rec, via=""):
        if rec["state"] == "done" or not (rec["dot_ok"] and rec["owner_ok"]): return
        rec["state"] = "done"
        self.br.send("inspector", B.HEADER.replace("typed by the owner in Slack", "approval relayed by the dot, verified") +
                     B.quote(f"DOT APPROVAL COUNTS for question {key} (class {rec['cls']}), sender=dot-relay{', via=' + via if via else ''}, owner words: {rec['quote']}. Record it through the chat-answer path with this quote."))
        self._audit("dot", "dot_approval", "done", f"counted {key} sender=dot-relay")
    def _fail(self, key, rec, why):
        rec["state"] = "failed"; self._audit("dot", "dot_confirm", "refused", why)
        self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: {why}. The owner is asked again.")
        self.br.save(); return True
    def tick(self):
        """A confirm with no answer in 10 min fails once (does not count, the owner is asked again)."""
        for key, rec in self.s.items():
            if rec["state"] == "confirming" and self.clock() - rec["asked"] > CONFIRM_S: self._fail(key, rec, "no answer in 10 min")
