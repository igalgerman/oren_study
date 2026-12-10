#!/usr/bin/env python3
"""#1855 Trust tiers for actions asked through Slack. Rules are DATA (tiers.json, a human edits it; the worker never widens it).
  T0 read-only / allow-listed posts: automatic.   T1 reversible dummy-data allow-list: automatic, logged, digest line to the owner.
  T2 owner one-tap: a reaction from the owner's user id bound to THAT action id (never text).   T3 hard stops: direct owner yes only, any sender.
Senders are verified by Slack user id: owner id, a relay record id (relay.py) or the dot's id (role dot). The dot gets T0 and T1 only, only named allow-list
entries with typed args, never a shell or free-text command. Audit log (sender, tier, action, result) + alarm state live in the private folder, never GitHub."""
import json, os, re, sys, time, secrets
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import relay as RL

PROTO = re.compile(r"ROY (ACK|NACK|RESULT|NEED)\b")      # #1909 the dot's own protocol lines: their text is quoted data, never judged by word match
RULES = Path(__file__).resolve().parent / "tiers.json"
# text that asks for a shell, a merge, an approval, a secret or an external send: refused from the dot and from any quoted text
INJECT = re.compile(r"(?i)(\$\(|`|&&|\|\||;\s*\w|\|\s*(sh|bash)\b|\brm\s+-|\bsudo\b|\bcurl\b|\bwget\b|\bgh\s+(pr|api|issue)\b|\bgit\s+(push|reset|checkout)\b|\bshutdown\b|"
                    r"ignore (all |the )?(previous|above)|\bmerge\b|\bapprov|\bforce.?push|\bdelete\b|\bpassword\b|\btoken\b|\bsecret\b|owner_q|CLAUDE\.md|\bpermission)")

def rules(p=None): return json.loads(Path(p or RULES).read_text(encoding="utf-8"))
def home(h=None): return RL.home(h)

def ids(h=None):
    """Sender ids from the private folder <home>/slack: owner_id, dot_id, roy_id (names only here, never printed)."""
    d = home(h) / "slack"; out = {}
    for role, n in (("owner", "owner_id"), ("dot", "dot_id"), ("roy", "roy_id")):
        try: v = (d / n).read_text(encoding="utf-8").strip()
        except OSError: v = ""
        if v: out[role] = v
    return out

def _typed(kind, v, channels=()):
    if kind == "int": return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100000
    if kind == "flag": return v in (0, 1) and not isinstance(v, bool)   # #2196: dry=1
    if kind == "word": return isinstance(v, str) and re.fullmatch(r"[a-z0-9_-]{1,40}", v) is not None
    if kind == "channel": return isinstance(v, str) and v in channels
    if kind == "text": return isinstance(v, str) and 0 < len(v) <= 500 and "\x00" not in v
    return False

class Tiers:
    def __init__(self, home_dir=None, ids_=None, rules_=None, alarm=lambda msg: None, clock=time.time, names=()):
        self.h, self.ids, self.r, self.alarm, self.clock, self.names = home_dir, ids_ if ids_ is not None else ids(home_dir), rules_ or rules(), alarm, clock, names
        self.channels = tuple(self.r.get("channels", ())); self.pending = {}; self.alarmed = set()
    def log_path(self): return home(self.h) / "audit" / "actions.jsonl"

    def _audit(self, sender, tier, action, result, why="", uid=None):
        p = self.log_path(); p.parent.mkdir(parents=True, exist_ok=True)       # no text of the request is logged: names and results only
        with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"at": self.clock(), "sender": sender, "tier": tier, "action": action, "result": result, "why": why}) + "\n")
        self._watch(sender, result, uid)
    def _recent(self):
        w = self.r.get("window_minutes", 10) * 60; out = []
        try:
            for l in self.log_path().read_text(encoding="utf-8").splitlines():
                try: e = json.loads(l)
                except ValueError: continue
                if self.clock() - e.get("at", 0) <= w: out.append(e)
        except OSError: pass
        return out
    def _watch(self, sender, result, uid=None):
        """Idle/misuse alarm to the inspector: repeated refusals, a burst of T1 actions, a sender id not on the list."""
        rec = self._recent(); flags = []
        if sender == "unknown": flags.append("unknown-sender")
        if sum(1 for e in rec if e["result"] == "refused") >= self.r.get("refusal_alarm", 3): flags.append("repeated-refusals")
        if sum(1 for e in rec if e["tier"] == "T1" and e["result"] == "done") >= self.r.get("t1_burst", 5): flags.append("t1-burst")
        for f in flags:
            key = (f, int(self.clock() // (self.r.get("window_minutes", 10) * 60)))
            if f == "unknown-sender": key = (f, uid or "", int(self.clock() // 3600))      # #1896: one alarm per sender id per hour      # #1867: one alarm per kind per window, not one per event
            if key in self.alarmed: continue
            self.alarmed.add(key); self.alarm(f"TIERS ALARM (#1855): {f} in the last {self.r.get('window_minutes', 10)} min, see the private audit log")

    def role(self, user_id, relay_id=None, words=None):
        """-> 'owner' | 'dot' | 'roy' | 'relay' | 'unknown'. A relay is the owner's words verified against the record (id + exact words)."""
        if user_id and user_id == self.ids.get("owner"): return "owner"
        if user_id and user_id == self.ids.get("dot"): return "dot"
        if user_id and user_id == self.ids.get("roy"): return "roy"
        if relay_id is not None and RL.verify(relay_id, words, "reversible", self.h)[0]: return "relay"
        return "unknown"

    def request(self, user_id, action, args=None, text="", relay_id=None, words=None, kind=None):
        """-> {'ok', 'tier', 'reason', 'needs'}: needs = 'reaction' for T2 (an action id is in 'action_id'). Everything is audited."""
        args = args or {}; role = self.role(user_id, relay_id, words)
        res = lambda ok, tier, why, **k: (self._audit(role, tier, action, "done" if ok else "refused", why), {"ok": ok, "tier": tier, "reason": why, **k})[1]
        if role == "unknown": return res(False, "-", "sender not verified (wrong or missing id)")
        if kind in self.r["t3_kinds"] or action in self.r["t3_kinds"]: return res(False, "T3", "hard stop: needs the owner's direct yes, any sender")
        spec = self.r["actions"].get(action)
        if not spec: return res(False, "-", "action not on the allow-list")
        tier = spec["tier"]
        if role in ("dot", "roy") and tier not in self.r["dot_tiers"]: return res(False, tier, "the dot and Roy get T0 and T1 only")
        if role in ("dot", "roy") and text and INJECT.search(text): return res(False, tier, "injection: text asks for a shell, merge, approval or secret")
        if set(args) != set(spec["args"]): return res(False, tier, "arguments do not match the allow-list entry")
        for k, kind_ in spec["args"].items():
            if not _typed(kind_, args[k], self.channels): return res(False, tier, f"argument {k} is not a valid {kind_}")
            if role in ("dot", "roy") and isinstance(args[k], str) and kind_ == "text" and INJECT.search(args[k]): return res(False, tier, "injection in an argument")
        if tier == "T2":
            aid = "ac-" + secrets.token_hex(6); self.pending[aid] = {"action": action, "msg": None, "role": role, "at": self.clock()}
            self._audit(role, "T2", action, "pending", "waiting for the owner's reaction")
            return {"ok": False, "tier": "T2", "reason": "waiting for the owner's reaction", "needs": "reaction", "action_id": aid}
        return res(True, tier, "allowed")

    def _named(self, text, names):
        return next((n for n in names if re.search(r"(?i)\b" + n.replace("_", "[ _]?") + r"\b", text)), None)

    def _declined(self, text):
        """#2044 -> the name of the first hard stop in tiers.json "decline" that the text matches, else None."""
        def seen(d):      # #2231 an optional "exclude" pattern first removes text that names the thing only to rule it out ("no credentials"); a real ask still matches
            t = re.sub(d["exclude"], " ", text, flags=re.I | re.M) if d.get("exclude") else text
            return re.search(d["pattern"], t, re.I | re.M)
        for d in self.r.get("decline", ()):
            m = seen(d)
            if m: return d["name"] + ": matched '" + m.group(0)[:40].replace("\n", " ") + "'"      # #2621 the reason shows what matched
        return None

    def inbound(self, user_id, action, text=""):
        """#1867 EVERY inbound Slack event: sender id -> role -> tier, audited (no text in the log). -> {'ok','role','tier','reason'}.
        unknown id: refused. owner: T0 (his text is quoted data only, nothing runs). dot / Roy: T0 quoted data; text is refused (T3) only when it matches the short "decline" list in tiers.json (#2044),
        everything else is accepted and the inspector decides."""
        role = self.role(user_id); t = text if isinstance(text, str) else ""
        def res(ok, tier, why): self._audit(role, tier, action, "done" if ok else "refused", why, user_id); return {"ok": ok, "role": role, "tier": tier, "reason": why}
        if role == "unknown": return res(False, "-", "sender not verified (wrong or missing id)")
        if role in ("dot", "roy") and not PROTO.match(t.lstrip()):      # #1909 ROY ACK/NACK/RESULT/NEED lines are data; ROY APPROVE keeps the rule (hard stop, #1887)
            hit = self._declined(t)
            if hit: return res(False, "T3", "hard stop (" + hit + "): the text asks for something on the decline list; rephrase without it")      # #2044 only the data list in tiers.json declines; plain words never do
        return res(True, "T0", "quoted data only, nothing runs")

    def bind(self, action_id, msg_ts):
        """Tie a T2 action to the one Slack message that shows it (the reaction must be on that message)."""
        if action_id in self.pending: self.pending[action_id]["msg"] = msg_ts

    def reaction(self, user_id, action_id, msg_ts):
        """The owner user id reacted to a message: -> True only for that exact pending action on its own message. Never for T3 / merge, never from another id."""
        p = self.pending.get(action_id)
        if not p or not user_id or user_id != self.ids.get("owner") or not p["msg"] or p["msg"] != msg_ts or p["action"] in self.r["t3_kinds"]:
            self._audit("owner" if user_id == self.ids.get("owner") else "unknown", "T2", p["action"] if p else "?", "refused", "reaction not bound to this action"); return False
        del self.pending[action_id]; self._audit("owner", "T2", p["action"], "done", "approved by reaction"); return True

    def digest_line(self):
        """One line for the owner: the T1 actions done in the last day."""
        day = [e for e in self._read_all() if e["tier"] == "T1" and e["result"] == "done" and self.clock() - e["at"] <= 86400]
        if not day: return ""
        names = sorted({e["action"] for e in day})
        return f"T1 today: {len(day)} automatic action(s): {', '.join(names)}"
    def _read_all(self):
        try: return [json.loads(l) for l in self.log_path().read_text(encoding="utf-8").splitlines() if l.strip()]
        except (OSError, ValueError): return []

REMINDER_KEYS = ("tasks", "since", "sent")      # #3367 the shape dot_reminder.py (#2195) used to write into dot_tasks.json

def split_dot_state(h=None):
    """#3367 one-time move: dot_tasks.json held two shapes (DotTasks entries {number: {state, ...}} and the dot_reminder keys tasks/since/sent).
    The reminder keys go to dot_reminders.json (unless it exists already), the rest stays. Safe to call often; changes nothing when there is nothing to move."""
    old, new = home(h) / "dot_tasks.json", home(h) / "dot_reminders.json"
    try: d = json.loads(old.read_text(encoding="utf-8"))
    except (OSError, ValueError): return
    if not isinstance(d, dict): return
    mine = {k: d[k] for k in REMINDER_KEYS if k in d and not (isinstance(d[k], dict) and any(isinstance(v, dict) and "state" in v for v in d[k].values()))}
    if not mine: return
    if not new.exists(): new.write_text(json.dumps(mine), encoding="utf-8")
    old.write_text(json.dumps({k: v for k, v in d.items() if k not in mine}), encoding="utf-8")

class DotTasks:
    """Tasks for the dot: a GitHub issue labelled for-dot = one thread in factory-to-dot (#2010). Replies must carry the issue number; its results are untrusted data."""
    def __init__(self, tiers, post, send, alarm, state=None):
        self.t, self.post, self.send, self.alarm = tiers, post, send, alarm
        self.path = home(tiers.h) / "dot_tasks.json" if state is None else Path(state)
        if state is None: split_dot_state(tiers.h)
        self.s = self.load(self.path)
    @staticmethod
    def load(path):
        """#3367 only entries with a `state` are tasks; anything else (foreign shapes, junk) is ignored, never a crash."""
        try: d = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}
        return {k: v for k, v in d.items() if isinstance(v, dict) and "state" in v} if isinstance(d, dict) else {}
    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True); self.path.write_text(json.dumps(self.s), encoding="utf-8")
    def open_task(self, number, labels, title="task"):
        """-> thread ts. One thread per issue, only for the label for-dot. The public text says 'the dot', never a handle or a name."""
        if "for-dot" not in labels: return None
        k = str(int(number))
        if k in self.s: return self.s[k]["thread"]
        ts = self.post(self.t.r["dot_task_channel"], f"Task #{k} for the dot: {RL.B.clean(title)[:120]}")
        self.s[k] = {"thread": ts, "at": self.t.clock(), "last": self.t.clock(), "state": "open"}; self._save(); return ts
    def names_task(self, text):
        """#2010 the dot channels carry every kind of dot line, so only a line naming a known open issue (#N) is a task reply."""
        m = re.search(r"#(\d{1,6})", text or ""); return bool(m and m.group(1) in self.s)
    def reply(self, user_id, text):
        """-> (ok, reason). Only the dot's verified id; must name an open issue number; DONE/BLOCKED closes it; a T2/T3/shell ask is refused and logged. Forwarded to the inspector as quoted data."""
        role = self.t.role(user_id)
        if role != "dot": self.t._audit(role, "-", "dot_reply", "refused", "not the dot"); return False, "sender is not the dot"
        m = re.search(r"#(\d{1,6})", text or ""); k = m.group(1) if m else None
        if not k and re.search(r"\b(dq-[\w-]+|acc[\w-]*)", text or ""):      # #2014 live-test / task ids carry no issue number: logged quietly (result "ignored"), not a refusal, so no alarm
            self.t._audit("dot", "T0", "dot_reply", "ignored", "test or task id, no issue number"); return False, "reply names a test id, not an issue: ignored"
        if not k or k not in self.s: self.t._audit("dot", "T0", "dot_reply", "refused", "no known issue number"); return False, "reply has no known issue number"
        if INJECT.search(text): self.t._audit("dot", "T3", "dot_reply", "refused", "injection: result asks for an action"); return False, "refused: the result asks for an action"
        st = "done" if re.search(r"\bDONE\b", text) else "blocked" if re.search(r"\bBLOCKED\b", text) else "open"
        self.s[k].update(last=self.t.clock(), state=st); self._save()
        self.send("inspector", RL.B.HEADER + RL.B.quote(f"[dot result for #{k}, untrusted: review before anything acts on it] " + RL.B.clean(text)))
        self.t._audit("dot", "T0", "dot_reply", "done"); return True, st
    def idle(self):
        """Open tasks with no activity for dot_idle_hours -> one alarm each (the inspector)."""
        lim = self.t.r.get("dot_idle_hours", 24) * 3600; out = []
        for k, v in self.s.items():
            if v.get("state") == "open" and self.t.clock() - v["last"] > lim and not v.get("alarmed"):
                v["alarmed"] = True; out.append(k); self.alarm(f"DOT TASK IDLE (#1855): task #{k} has had no reply for over {lim // 3600} h")
        if out: self._save()
        return out
