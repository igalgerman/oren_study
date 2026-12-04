#!/usr/bin/env python3
"""#1887 Approval through the dot (owner decision 4 Dec 00:05, recorded). The inspector registers a pending question with expect(key, cls):
  class A (merge-OK, T2, normal factory questions): `ROY APPROVE <key> "<owner words>"` from the verified dot id -> the bridge posts `FACTORY CONFIRM <key>: is this
    approval from the owner?` to the dot -> `ROY CONFIRM <key> yes "<owner words>"` within 10 min counts. A no, a wrong id/sender or no answer: does not count, the owner is asked again.
  class B (hard stops): the same AND one 👍 from the owner's own Slack account on a card the bridge posts (either order).
Counting = ONE hc message to the inspector (`DOT APPROVAL COUNTS`, key, quote, sender=dot-relay) to record through the chat-answer path. This module opens no gate itself.
Every step goes to the private audit log (no text, only role/tier/action/result/reason)."""
import re
import slack_bridge as B, tiers as TI

CONFIRM_S = 10 * 60
APPROVE_RE = re.compile(r'ROY APPROVE ([A-Za-z0-9_-]{4,40}) "([^"]{1,300})"')
CONFIRM_RE = re.compile(r'ROY CONFIRM ([A-Za-z0-9_-]{4,40}) (yes|no) "([^"]{1,300})"')

class Approvals:
    def __init__(self, state, bridge, card_channel=None, clock=None, names=()):
        self.s, self.br, self.card_channel, self.names = state, bridge, card_channel, names
        self.clock = clock or bridge.clock
    def _audit(self, role, action, result, why): self.br.tiers._audit(role, "T2", action, result, why)
    def expect(self, key, cls, text="", ref=""):
        """The inspector registers an open owner question. B also posts the card the owner reacts to. -> True when registered.
        #1961 with `text` (plain words + recommendation): ONE console owner-question card (self.console, the owner's place for questions) and the same text to
        Slack as a second route. One card per key and per `ref` (PR head) while its question is open. A Slack answer never counts as owner approval (unchanged).
        #1961 the console card is made by dot_request.py (the only place that imports owner_q) BEFORE it queues this op; here only the Slack post and the dedupe."""
        if cls not in ("A", "B") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") or key in self.s: return False
        text = " ".join(B.clean(text).split()); ref = str(ref or "")[:80]
        if text and B.scan(text, self.names): return False                              # a name/secret never leaves
        if ref and any(r.get("ref") == ref and r["state"] in ("waiting", "confirming") for r in self.s.values()): return False
        rec = self.s[key] = {"cls": cls, "state": "waiting", "card": None, "owner_ok": cls == "A", "dot_ok": False, "at": self.clock(), "quote": "", "ref": ref}
        if text:
            ch = self.br.dot_channel
            if ch and self.br.post: self.br.post(ch, text)                              # the second route (the console card already exists)
        if cls == "B":
            ch = self.card_channel() if callable(self.card_channel) else self.card_channel      # resolved now, not at startup (no network at start)
            if not ch or not self.br.post: del self.s[key]; return False
            rec["card"] = self.br.post(ch, f"Hard-stop approval {key}: the dot says yes. React 👍 on THIS message from your own account to confirm (one time).")
        self.br.save(); return True
    def _dot(self, user_id): return self.br.tiers is not None and self.br.tiers.role(user_id) in ("dot", "roy")
    def message(self, user_id, text):
        """The dot channel line. -> True when it was an approval protocol line (handled or refused), False otherwise."""
        t = (text or "").strip(); a, c = APPROVE_RE.fullmatch(t), CONFIRM_RE.fullmatch(t)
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
    def _count(self, key, rec):
        if rec["state"] == "done" or not (rec["dot_ok"] and rec["owner_ok"]): return
        rec["state"] = "done"
        self.br.send("inspector", B.HEADER.replace("typed by the owner in Slack", "approval relayed by the dot, verified") +
                     B.quote(f"DOT APPROVAL COUNTS for question {key} (class {rec['cls']}), sender=dot-relay, owner words: {rec['quote']}. Record it through the chat-answer path with this quote."))
        self._audit("dot", "dot_approval", "done", f"counted {key} sender=dot-relay")
    def _fail(self, key, rec, why):
        rec["state"] = "failed"; self._audit("dot", "dot_confirm", "refused", why)
        self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: {why}. The owner is asked again.")
        self.br.save(); return True
    def tick(self):
        """A confirm with no answer in 10 min fails once (does not count, the owner is asked again)."""
        for key, rec in self.s.items():
            if rec["state"] == "confirming" and self.clock() - rec["asked"] > CONFIRM_S: self._fail(key, rec, "no answer in 10 min")
