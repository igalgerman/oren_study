#!/usr/bin/env python3
"""#1887 Approval through the dot (owner decision 4 Dec 00:05, recorded). The inspector registers a pending question with expect(key, cls):
  class A (merge-OK, T2, normal factory questions): `ROY APPROVE <key> "<owner words>"` from the verified dot id -> (#2865: now counts at once, see below; the old two-step text that follows is the history) the bridge posts `FACTORY CONFIRM <key>: is this
    approval from the owner?` to the dot -> `ROY CONFIRM <key> yes "<owner words>"` within 10 min counts. A no, a wrong id/sender or no answer: does not count, the owner is asked again.
  class B (hard stops): the same AND one 👍 from the owner's own Slack account on a card the bridge posts (either order).
Counting = ONE hc message to the inspector (`DOT APPROVAL COUNTS`, key, quote, sender=dot-relay) to record through the chat-answer path. This module opens no gate itself.
#3553 (replaces #3114/#3125): a merge-OK question is class A kind `merge_ok`, bound to its exact PR head (`ref`) and the action `merge PR <n> head <head>`. A plain yes counts for ONE open question, once, within APPROVE_S (2 h);
  every count is read back to the owner (the Dot route, #3767) with his words and the exact action, and audited.
  HARD STOPS (class B: money, keys and logins, irreversible deletes, the kid's privacy) keep DIRECT owner verification (owner answer 12 Dec, #3553 re-spec): a relayed or plain Dot yes (dot chat, inspector relay, Duet) NEVER counts alone.
  It counts only together with the owner's own console login answer (`owner_tap`, via console / chat-card = OWNER_ROUTE), in either order; the merge-OK exact-head UX above is class A and unchanged.
  The owner's own console NO to the card (`owner_tap` with a non-yes answer) closes the approval, so a later dot yes cannot count.
  Claude Duet / any relayed text is NOT an owner source: only the verified dot id (this module) and the owner's own console login (page or chat card) count (see docs/agents/dot-protocol.md section 5d).
Every step goes to the private audit log (no text, only role/tier/action/result/reason).
#2087 one-time code route (class A only, owner decision 4 Dec, recorded in docs/agents/dot-protocol.md): the Factory posts a random code + the exact action to the PRIVATE owner channel only;
  the owner types the code and `yes, <action>` in his dot chat; the dot relays `ROY CODE <code> "yes, <action>"`. Counts when the sender is the verified dot id, the code is open, unused, younger than 30 min, the question
  is still open, and the words are exactly `yes, <action>`. One use; closing the question revokes it; only a hash of the code is kept. Hard stops (class B) get no code. A relay without a valid code is quoted data.
#2197 the same route for every plain owner card KIND (class A): `keep_question` (a KEEP question; with `options` one code per option, the first
  used code answers it and kills the others), `parent_action` (#2330: action exactly `pause_today` or `resume_today`, request id = key; the count message names the action,
  then tools/parent_actions.py dot_run runs it; every other action gets no code), `design_override` (override of a decided design notice). Every code shows the exact action + expiry in the private owner channel; the audit line has the kind.
  Hard-stop kinds (secret, key, login, money, delete, permission, settings) and unknown kinds get no code: ONE refusal line to the dot (script or console). Counting is still only the message to the inspector, who records
  the owner_q chat-answer record; a plain relay is never an answer."""
import re, secrets, hashlib
import slack_bridge as B, tiers as TI

CONFIRM_S = 10 * 60
CODE_S = 30 * 60
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O/1/I: the owner types it by hand
ACTION_MAX = 200
PLAIN_KINDS = ("keep_question", "design_override", "parent_action", "merge_ok")                # #2197 plain decisions: a one-time code may approve them
PARENT_ACTIONS = ("pause_today", "resume_today")      # #2330 the only parent actions a code may approve (= parent_actions.DOT_ACTIONS, checked by test); a timed pause or next-by-topic is a later reviewed issue
HARD_KINDS = ("secret", "key", "login", "money", "delete", "permission", "settings")      # #2197 hard stops: never a one-time code; #3553 registered as class B: the dot yes counts only with his console / chat-card yes
OPTIONS_MAX = 4
CARDS_TO_DOT = False      # #4467 owner order 16 Dec: owner-console decision and approval cards are NOT mirrored to the Dot (no new send, no retry, queued sends dropped); the console stays the one way to answer. Other Dot messages are unaffected.
APPROVE_S = 2 * 3600      # #3553 a plain yes (and a hard-stop yes waiting for its tap) counts only this long after the question was registered; later = refused, the owner is asked again
OWNER_ROUTE = "console login (via console / chat-card)"      # #3553 the supported owner-authenticated route for a hard stop; a relayed or plain Dot / Duet yes is never enough
CONSOLE_VIA = ("console", "chat-card")      # #3553 the owner's own console login: the page, or the card in the Claude chat (OAuth + one-time code). The only owner sources besides his thumbs-up on a hard-stop card; relayed text (Duet, hc, Slack text, a comment) is never one
MERGE_ACT_RE = re.compile(r"merge PR (\d{1,7}) head ([0-9a-f]{6,40})")      # #3553 a merge-OK question is bound to this one action and its exact PR head
FILLER_WORDS = ("it", "please", "now", "go", "ahead", "this", "approved")      # #2865 the only words allowed after the yes word; any other word, a question mark or other letters = no count
HE_YES = ("כן", "מאשר", "מאשר מיזוג", "כן מאשר", "כן מאשר מיזוג", "אישור")      # #2865 Hebrew yes answers count only as these exact phrases (after the same punctuation strip)
YES_WORDS = ("yes", "ok", "okay", "approve", "approved", "go", "merge")      # #2865 the first word of the owner's relayed answer

def plain_yes(text):
    """#2865 allow list: True only when the WHOLE answer is a yes word plus fixed filler words (or an exact Hebrew yes phrase). Everything else (a condition, a question, other words or letters) is False."""
    t = text.lower().replace(",", " ").replace(".", " ").replace("!", " ")
    if "?" in t: return False
    ws = t.split()
    if not ws: return False
    if " ".join(ws) in HE_YES: return True
    return ws[0] in YES_WORDS and all(re.fullmatch(r"[a-z]+", w) and w in FILLER_WORDS for w in ws[1:])
HARD_LINE = "Not as an ordinary question: a {kind} card is a hard stop (secrets, keys, logins, money, irreversible deletes, permission or settings edits). Register it as class B (no code); it also goes through the owner script or the console."
CODE_RE = re.compile(r'ROY CODE ([A-Z2-9]{8}) "([^"]{1,300})"')
APPROVE_RE = re.compile(r'ROY APPROVE ([A-Za-z0-9_-]{4,40}) "([^"]{1,300})"')
CONFIRM_RE = re.compile(r'ROY CONFIRM ([A-Za-z0-9_-]{4,40}) (yes|no) "([^"]{1,300})"')

class Approvals:
    def __init__(self, state, bridge, card_channel=None, clock=None, names=()):
        self.s, self.br, self.card_channel, self.names = state, bridge, card_channel, names
        self.clock = clock or bridge.clock
        self.code_post = None      # #3767 how a one-time code reaches ONLY the owner (never the Dot). None = no private route exists (the owner is not on Slack): no code is issued. A future route sets it; tests inject a sink.
    def _audit(self, role, action, result, why): self.br.tiers._audit(role, "T2", action, result, why)
    def expect(self, key, cls, text="", ref="", action="", kind="", options=(), qkey=""):
        """The inspector registers an open owner question. B also posts the card the owner reacts to. -> True when registered.
        #1961 with `text` (plain words + recommendation): ONE console owner-question card (self.console, the owner's place for questions) and the same text to
        Slack as a second route. One card per key and per `ref` (PR head) while its question is open. A Slack answer never counts as owner approval (unchanged).
        #1961 the console card is made by dot_request.py (the only place that imports owner_q) BEFORE it queues this op; here only the Slack post and the dedupe."""
        if cls not in ("A", "B") or not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", key or "") or (key in self.s and not self._stale(self.s[key])): return False      # #3553 an expired open record of the same key may be replaced; a closed/done/expired one never (one use per pid)
        for r in self.s.values():      # #3553 an expired open record of the same PR head must not block its re-registration under a fresh pid
            if ref and r.get("ref") == str(ref)[:80] and self._stale(r): r["state"] = "expired"
        kind = str(kind or "")
        if (kind in HARD_KINDS and cls != "B") or (kind and kind not in PLAIN_KINDS + HARD_KINDS): return self._refuse_kind(key, kind)      # #2197 unknown kind, or a hard kind not as class B: one line, no code; #3553 a hard kind as class B is registered (no code)
        if kind == "merge_ok":      # #3553 merge OK (the Dot route is back, replacing #3114/#3125): class A only, the exact PR head in `ref` and in the action
            m = MERGE_ACT_RE.fullmatch(" ".join(B.clean(action).split()))
            if cls != "A" or not m or not ref or ref != m[2] and not str(ref).endswith("-" + m[2]):
                self._audit("dot", "dot_code", "refused", f"merge_ok {key}: needs class A, its PR head as ref and the action `merge PR <n> head <head>` for that head"); return False
        if kind == "parent_action" and (cls != "A" or " ".join(B.clean(action).split()) not in PARENT_ACTIONS):      # #2330 only the two catalog actions get a code
            self._audit("dot", "dot_code", "refused", f"parent_action {key}: action is not pause_today / resume_today"); return False
        options = [" ".join(B.clean(str(o)).split()) for o in (options or ())]
        if options and (kind != "keep_question" or cls != "A" or len(options) > OPTIONS_MAX or not all(options) or any(B.scan(o, self.names) or '"' in o or len(o) > 80 for o in options)): return False
        if kind == "keep_question" and not options and action: options = [""]      # one plain answer: the action itself
        text = " ".join(B.clean(text).split()); ref = str(ref or "")[:80]; action = " ".join(B.clean(action).split())
        if text and B.scan(text, self.names): return False                              # a name/secret never leaves
        if action and (B.scan(action, self.names) or '"' in action or len(action) > ACTION_MAX): return False
        if ref and any(r.get("ref") == ref and r["state"] in ("waiting", "confirming") for r in self.s.values()): return False
        rec = self.s[key] = {"cls": cls, "state": "waiting", "card": None, "owner_ok": cls != "B", "dot_ok": False, "at": self.clock(), "quote": "", "ref": ref, "kind": kind, "options": [o for o in options if o], "action": action, "qkey": qkey if re.fullmatch(r"[0-9a-f]{12}", qkey or "") else ""}      # #2918 kept so a plain yes can be refused when several options exist; #3018 the action marks a single-action question
        if text:
            ch = self.br.dot_channel
            if ch and self.br.post: self.br.post(ch, text)                              # the second route (the console card already exists)
        # #3553 no Slack thumbs-up card for a hard stop any more: the owner's console / chat-card yes (owner_tap) takes its place (owner_ok starts False for class B)
        self.br.save()
        if options and options != [""]: self.issue_codes(key, [f"answer {key} option {i}: {o}" for i, o in enumerate(options, 1)])      # #2197 one code per option
        elif action: self.issue_code(key, action)                                          # #2087 (a class B question is refused there: hard stops get no code)
        return True
    def _refuse_kind(self, key, kind):
        """#2197 A hard-stop or unknown card kind is refused from the dot: audit + ONE line to the dot channel (never a code)."""
        hard = kind in HARD_KINDS
        self._audit("dot", "dot_code", "refused", f"{'hard stop' if hard else 'unknown kind'} {kind} ({key}): script or console only")
        ch = self.br.dot_channel
        if ch and self.br.post: self.br.post(ch, HARD_LINE.format(kind=kind) if hard else f"Not through the dot: unknown card kind {kind}. It goes through the console.")
        return False
    def issue_code(self, key, action):
        """#2087 Open (or replace, when the action changed) the one-time code of a class A question; posted to the private owner channel ONLY. -> True when a code was issued."""
        return self.issue_codes(key, [action])
    def issue_codes(self, key, actions):
        """#2197 One code per exact action (a KEEP question has one per option); one owner-channel post lists them all. A new set replaces the old codes. The first code used counts and ends the question."""
        rec = self.s.get(key); actions = [" ".join(B.clean(a).split()) for a in actions]
        if rec is None or rec["state"] != "waiting" or not actions or any(not a or '"' in a or len(a) > ACTION_MAX or B.scan(a, self.names) for a in actions): return False
        if rec["cls"] != "A": self._audit("dot", "dot_code", "refused", f"hard stop {key}: no code, script-only"); return False
        old = rec.get("codes") or []
        if old and not any(c["used"] for c in old) and [c["action"] for c in old] == actions and self.clock() < old[0]["exp"]: return False          # already issued, same actions
        if self.code_post is None:      # #3767 the code must reach ONLY the owner, never the Dot (the Dot relays what he types). The owner is not on Slack (no direct message, no private owner channel) and no other private route exists: no code is issued.
            self._audit("factory", "dot_code", "refused", f"no private route for the code of {key}: the owner is not on Slack (#3767); the plain yes route and the console card still work")
            self.br.flag("out:owner-code-no-route"); return False
        codes = ["".join(secrets.choice(CODE_CHARS) for _ in range(8)) for _ in actions]
        one = len(actions) == 1
        lines = [f"Approval code {codes[0]} for: {actions[0]}." if one else f"Approval codes for {key} (kind {rec.get('kind') or 'question'}), one per answer, only one can be used:"]
        if not one: lines += [f"  code {c} for: {a}." for c, a in zip(codes, actions)]
        lines.append(f"To approve, type the code and the words `yes, {actions[0] if one else '<that answer>'}` in your dot chat. Valid 30 min, one use. Do not share the code; it is only for the dot chat.")
        if not self.code_post("\n".join(lines)): return False
        exp = self.clock() + CODE_S
        rec["codes"] = [{"h": self._h(c), "action": a, "exp": exp, "used": False} for c, a in zip(codes, actions)]
        self._audit("factory", "dot_code", "done", f"issued {key} kind={rec.get('kind') or 'question'} " + " ".join(f"code#{self._h(c)[:8]} action={a}" for c, a in zip(codes, actions))); self.br.save(); return True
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
        key, rec, c = next(((k, r, c) for k, r in self.s.items() for c in r.get("codes") or [] if c["h"] == h), (None, None, None))
        if rec is None: return why("wrong code")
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
        self._audit("dot", "dot_code", "done", f"approved {key} kind={rec.get('kind') or 'question'} who={user_id} code#{h[:8]} action={c['action']}")
        rec["answer"] = c["action"]; self._count(key, rec, via="one-time code"); self.br.save(); return True
    @staticmethod
    def plain_yes_ok(rec):
        """#3018 May a plain yes count for this record? Only a single-action question: no key = old record, so several codes or a keep_question (its options are unknown) refuse; a keep_question needs exactly one option or one action (an empty list with no action is a multi-choice question registered without --option)."""
        opts, codes = rec.get("options"), rec.get("codes") or ()
        if len(codes) > 1 or (opts is not None and len(opts) > 1): return False
        if rec.get("kind") == "keep_question": return opts is not None and (len(opts) == 1 or bool(rec.get("action")))
        return True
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
        if a and self.expired(rec):      # #3553 the answer is too old: no count, the owner is asked again
            self._audit("dot", "dot_approve", "refused", "expired: the question is older than the approval limit")
            self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: the answer came too late (expired after {APPROVE_S // 60} min). The owner is asked again.")
            rec["state"] = "expired"; self.br.save()      # one use per pid: this one is spent; the factory registers a fresh pid for the still-open card
            self.br.owner_route(f"Not counted: your yes for {rec.get('action') or 'question ' + key} came too late (more than {APPROVE_S // 60} min after the question). You will be asked again; say yes to the new question.")
            return True
        if a:      # #2865 the owner's yes in the dot chat counts at once, no FACTORY CONFIRM step (the dot cannot attest who typed it, and the sender id is already verified); #3553 the same for a hard stop (class B)
            if rec["state"] != "waiting": return True
            if not plain_yes(quote):      # only a bare yes counts; a condition, a negation or a question does not
                self._audit("dot", "dot_approve", "refused", "no explicit unconditional yes in the words")
                self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: the answer is not a plain yes (a condition, a question or other words). The owner is asked again.")
                return True
            if not self.plain_yes_ok(rec):      # #2918 a plain yes names no option: only the code route (one code per option) can count; #3018 also old records without the options key and a keep_question without options
                self._audit("dot", "dot_approve", "refused", "several options: a plain yes names none")
                self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: it has several options and a plain yes names none. Use the code for one option (ROY CODE <code> \"yes, answer ... option N\"). The owner is asked again.")
                return True
            was = rec["dot_ok"]; rec.update(dot_ok=True, quote=quote)
            if not rec["owner_ok"]:      # #3553 (owner answer 12 Dec, #3553 re-spec) a hard stop (class B): a relayed or plain Dot yes NEVER counts alone; it waits for the owner's own console answer (OWNER_ROUTE)
                self._audit("dot", "dot_approve", "waiting", "hard stop: the dot yes is noted, it counts only with the owner's own console answer")
                if not was: self._noted(key, rec)      # #3553 review: never silent; the owner is told once that it is not counted yet and what to do
                self.br.save(); return True
            self._audit("dot", "dot_approve", "done", "counted without a second step"); self._count(key, rec, via="dot chat"); self.br.save(); return True
        if rec["state"] != "confirming": self._audit("dot", "dot_confirm", "refused", "no approval to confirm"); return True
        if self.clock() - rec["asked"] > CONFIRM_S: return self._fail(key, rec, "no answer in 10 min")
        if c[2] != "yes": return self._fail(key, rec, "the dot answered no")
        rec.update(dot_ok=True, quote=quote); self._audit("dot", "dot_confirm", "done", "yes"); self._count(key, rec); self.br.save(); return True
    def _stale(self, rec): return rec["state"] in ("waiting", "confirming") and self.expired(rec)
    def expired(self, rec): return self.clock() - rec["at"] > APPROVE_S
    def find(self, key):
        """#3553 the approval key for `key`, which may be the approval key itself or the owner_q key of the console card the request made (`qkey`); None when no open question has it."""
        rec = self.s.get(key)
        if rec is not None: return key
        return next((k for k, r in self.s.items() if key and r.get("qkey") == key and r["state"] in ("waiting", "confirming")), None)
    def owner_tap(self, key, via, answer=None):
        """#3553 The owner's own console answer (the page `console` or the Claude chat card `chat-card`, OAuth + one-time code) to a hard-stop card. This is the OWNER_ROUTE that counts for a hard stop:
        the hard stop counts only with this plain yes AND the dot yes, in either order. Any answer that is not a plain yes (a no, a condition, another option, no words) is refused, audited, and CLOSES the approval, so a later
        dot yes cannot count against his own console no. A plain yes is noted (and counts only together with the dot yes, which counts anyway). Duet or any relayed text, hc, Slack text, a comment
        or an unknown source is refused. Only an open, unexpired class B question; one use. -> True when the yes was taken."""
        key = self.find(key) or key; rec = self.s.get(key)
        why = ("unknown or closed question" if rec is None or rec["state"] not in ("waiting", "confirming") else "not a hard stop" if rec["cls"] != "B" else
               "expired" if self.expired(rec) else "not the owner's console login" if via not in CONSOLE_VIA else "")
        if why: self._audit("owner", "owner_tap", "refused", f"{why} ({key}, via {via or 'none'})"); return False
        if not isinstance(answer, str) or B.scan(answer, self.names) or not plain_yes(B.clean(answer)):
            rec["state"] = "closed"; self._audit("owner", "owner_tap", "refused", f"the console answer is not a plain yes: owner said no or something else, approval closed ({key}, via {via})")
            self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: the owner's console answer is not a plain yes. The approval is closed."); self.br.save(); return False
        rec["owner_ok"] = True; rec["quote"] = rec.get("quote") or B.clean(answer); self._audit("owner", "owner_tap", "done", f"console tap {key} via {via}"); self._count(key, rec, via=via); self.br.save(); return True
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
        bound = rec.get("action") or ""
        self.br.send("inspector", B.HEADER.replace("typed by the owner in Slack", "approval relayed by the dot, verified") +
                     B.quote(f"DOT APPROVAL COUNTS for question {key} (class {rec['cls']}), sender=dot-relay{', via=' + via if via else ''}{', kind=' + rec['kind'] if rec.get('kind') else ''}, owner words: {rec['quote']}{'. Approved action: ' + rec['answer'] if rec.get('answer') else ''}{'. Bound to: ' + bound + (' (ref ' + rec['ref'] + ')' if rec.get('ref') else '') if bound else ''}. Record it through the chat-answer path with this quote; this relay is not the answer record."))
        self._audit("dot", "dot_approval", "done", f"counted {key} sender=dot-relay")
        self._readback(key, rec, via)
    def _readback(self, key, rec, via):
        """#3553 read-back: what was counted, on which exact action and head, with his words, through the Dot route (#3767); so a wrong count is seen at once."""
        what = rec.get("answer") or rec.get("action") or f"question {key}"
        self.br.owner_route(f"Counted: your yes for {what}{' (ref ' + rec['ref'] + ')' if rec.get('ref') else ''}, from your words: \"{rec['quote']}\" (via {via or 'dot chat'}). One use. If this was not you, say so in the console now.")
    def _noted(self, key, rec):
        """#3553 a hard stop's Dot yes is NOT counted yet: tell the owner at once (the Dot route, #3767) that it waits for his yes on the console card."""
        what = rec.get("action") or f"question {key}"
        self.br.owner_route(f"Noted, not yet counted: your yes for {what} is a hard stop. It counts only with your yes on the console card (the console page or the card in the Claude chat). Answer yes there within {APPROVE_S // 60} min of the question; nothing happens until then.")
    def _fail(self, key, rec, why):
        rec["state"] = "failed"; self._audit("dot", "dot_confirm", "refused", why)
        self.br.send("inspector", f"DOT APPROVAL DOES NOT COUNT for question {key}: {why}. The owner is asked again.")
        self.br.save(); return True
    def tick(self):
        """A confirm with no answer in 10 min fails once (does not count, the owner is asked again)."""
        for key, rec in self.s.items():
            if rec["state"] == "confirming" and self.clock() - rec["asked"] > CONFIRM_S: self._fail(key, rec, "no answer in 10 min")
