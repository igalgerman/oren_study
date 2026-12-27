"""#4345 part 3D (design 4.5, 4.10, 16 part 3D, as changed by D4 and the weekly limit): the owner's four classes and his questions. Script only.
The groups are decided by groom.group_of (the script, never the model). For the owner's own tasks (and, D4, game tasks):
  (a) proven done or a duplicate  -> D4: ask him before closing; the question carries the proof and the recommendation "close". No answer = keep.
  (b) unclear or too big          -> rewritten or split after both keys, his words kept in full under "Owner's words"; every part keeps his label and priority; at most 5 a day.
  (c) doubtful                    -> nothing changes, nothing is held or closed; it may become a question. No answer = keep.
#5656, the self-managed switch on (#5487, owner_auto.self_managed): he is asked NOTHING. A proven done or duplicate close (rule 1 or 2) that passed both keys is applied (groom.run)
and listed in the daily summary with its undo number; a split of his task closes the parent (every point is in a part); every other close, merge, shelf or doubt leaves the task open.
The rules of (a), (b) and (c) above that ask him are those of the switch off.
  (d) protected                   -> money, privacy, secrets, the kid's safety (D5): never closed, rewritten, split, merged, held, re-ordered or asked about.
Questions: at most 1 a day (inside the daily summary) AND at most 5 a week (with the weekly line); the costliest first; a question asked once is never asked again;
the other doubtful tasks wait untouched and the summary says how many. His reply (read by the session that reads his channel, never text from an outside account):
  "undo <n>"  -> the summary line n is undone (hygiene_summary.undo_for + undo) and the task is immune;
  "drop <issue>" -> that asked task is closed with his answer recorded; nothing of his is ever closed on a model's opinion;
  "keep <issue>" -> kept; not suggested again unless it changes (rule 22).
Two owner undos of class (a) or (b) actions in 7 days: both classes to shadow for 7 days. Any action applied on a protected task: every close and merge off at once + one alarm.
State `.runs/groom_questions.json`."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G
import hygiene_log as HL

STATE = "groom_questions.json"
A_DAY, A_WEEK = 1, 5
SHADOW_S = 7 * 86400
COST = {"CLOSE": 3, "MERGE-INTO": 3, "FOLD-LEFTOVER": 2, "SHELF": 2, "DOUBT": 1}

def _p(runs): return Path(runs) / STATE
def load(runs): return G._read(_p(runs), {})
def save(runs, st): G._write(_p(runs), st)

def klass(group, action):
    """-> 'a' | 'b' | 'c' | 'd' | '' for a proposal on the owner's own task (or a game task, D4)."""
    if group == "protected": return "d"
    if group not in ("owner", "owner-game", "game"): return ""
    if action in ("CLOSE", "MERGE-INTO", "FOLD-LEFTOVER"): return "a"
    if action in ("REWRITE", "SPLIT"): return "b"
    return "c"

OWNER_GROUPS = ("owner", "owner-game", "game")

def self_on():
    import owner_auto; return owner_auto.self_managed()

def proven(p, target_group=None):
    """#5656: proven done (rule 1) or a duplicate (rule 2). A merge into his (or a game) task rewrites that text: never by itself."""
    a = p.get("action")
    if p.get("rule") not in ((1, 2) if a == "CLOSE" else (2,)): return False
    return a == "CLOSE" or (a in ("MERGE-INTO", "FOLD-LEFTOVER") and target_group not in OWNER_GROUPS)

def queue_questions(props, now, runs):
    """Confirmed close / merge / shelf / doubt proposals on his tasks and game tasks become waiting questions (never asked twice). -> how many were queued."""
    if self_on(): return 0
    runs = Path(runs); st = load(runs); q = st.setdefault("waiting", {}); asked = st.setdefault("asked", {})
    k = 0
    for p in props:
        key = str(p["issue"])
        if key in asked or key in q: continue
        q[key] = {"ts": now, "issue": p["issue"], "action": p["action"], "rule": p.get("rule"), "class": klass(p.get("group"), p["action"]) or klass(p.get("target_group"), p["action"]), "fp": p.get("fp", ""),
                  "title": G._one(G._scrub((p.get("title") or "")), 90), "why": G._one(p.get("reason"), 160), "evidence": G._one(" ".join(f"{e['type']} {e['ref']}" for e in p.get("evidence") or []), 120),
                  "cost": COST.get(p["action"], 1) + (2 if p.get("group") == "owner" else 0)}
        k += 1
    save(runs, st); return k

def _week_start(now):
    d = G.il(now); return G.day(now - d.weekday() * 86400)

def question_for_today(now, runs, titles=None):
    """The ONE question of today's summary (or None): at most 1 a day and 5 a week; the costliest first. Marks it asked (never again). -> {"text", "more", "issue"}."""
    if self_on(): return None
    runs = Path(runs); st = load(runs); d = G.day(now); wk = _week_start(now)
    if st.get("today", {}).get("day") == d: return st["today"].get("q")
    asked = st.setdefault("asked", {})
    if sum(1 for a in asked.values() if a.get("day", "") >= wk) >= A_WEEK: st["today"] = {"day": d, "q": None}; save(runs, st); return None
    wait = sorted((st.get("waiting") or {}).values(), key=lambda x: (-x.get("cost", 1), x.get("ts", 0)))
    if not wait: st["today"] = {"day": d, "q": None}; save(runs, st); return None
    w = wait[0]; title = (titles or {}).get(w["issue"]) or w.get("title") or "משימה"
    verb = {"CLOSE": "לסגור אותה", "MERGE-INTO": "לאחד אותה עם משימה אחרת", "FOLD-LEFTOVER": "להעביר את השארית למשימה אחרת ולסגור", "SHELF": "להעביר למדף 'אולי פעם'"}.get(w["action"], "לוותר עליה")
    rec = "ההמלצה: לסגור (יש הוכחה)." if w.get("class") == "a" else "ההמלצה: להשאיר ולבנות כמו שכתבת."
    text = (f'המשימה "{G._one(title, 70)}" (#{w["issue"]}) נראית מיותרת: {w.get("why") or "בלי הוכחה"}. אפשר {verb}. {rec} '
            f'לוויתור ענה "drop {w["issue"]}", להשארה "keep {w["issue"]}". בלי תשובה: נשארת.')
    st["waiting"].pop(str(w["issue"]))
    asked[str(w["issue"])] = {"day": d, "fp": w.get("fp", ""), "action": w["action"], "rule": w.get("rule")}
    q = {"text": text, "more": len(wait) - 1, "issue": w["issue"]}
    st["today"] = {"day": d, "q": q}; save(runs, st)
    return q

def weekly_line(now, runs, rec=None):
    """The one short weekly line (with the weekly pass): closed, kept, asked this week. '' on another day."""
    if G.il(now).weekday() != G.WEEKLY_DOW: return ""
    st = load(runs); wk = _week_start(now)
    asked = sum(1 for a in (st.get("asked") or {}).values() if a.get("day", "") >= wk)
    nn = (rec or {}).get("not_needed")
    head = f"שבועי: מעבר מלא על כל המשימות{'' if nn is None else f', {nn} נמצאו לא נחוצות'}"
    if self_on(): return head + "."
    return f"{head}; {asked} שאלות השבוע (עד 5); {len(st.get('waiting') or {})} ממתינות. בלי תשובה: הכל נשאר."

# ---------- the owner's reply ----------
UNDO, DROP, KEEP = (re.compile(rf"^\s*{w}\s+#?(\d+)\s*$", re.I) for w in ("undo", "drop", "keep"))

def reply(text, runs=None, now=None, gh=None):
    """His reply to the daily summary (one line). -> plain text result. The caller is the session that read HIS channel; anything else is not passed here."""
    runs = Path(runs) if runs else G._runs(); now = time.time() if now is None else now
    t = str(text or "").strip()
    m = UNDO.match(t)
    if m:
        import hygiene_summary as HS
        e = HS.undo_for(int(m.group(1)), runs=runs, path=runs / HL.NAME)
        if not e: return f"no summary line {m.group(1)}"
        ok, res = HS.undo(e, gh, path=runs / HL.NAME, now=now)
        if ok:
            st = load(runs); st.setdefault("owner_undos", []).append({"ts": now, "issue": e["issue"], "owner_task": bool(e.get("owner_task")), "kind": e.get("kind")}); save(runs, st)
            gst = G._read(runs / G.STATE, {}); gst.setdefault("kept", {})[str(e["issue"])] = (e.get("undo") or {}).get("fp") or "undone"; G._write(runs / G.STATE, gst)
            ab_check(now, runs)
        return res
    m = DROP.match(t)
    if m:
        n = int(m.group(1)); st = load(runs); a = (st.get("asked") or {}).get(str(n))
        if not a: return f"#{n} was not asked about: nothing is closed on a model's opinion"
        if a.get("answer"): return f"#{n} was already answered ({a['answer']})"
        gh = gh or G.IO.get("gh") or __import__("groom_apply")._gh()
        import groom_apply as GA
        cur = GA.live(n, gh)
        if not cur or cur.get("state") != "OPEN": return f"#{n} is not open"
        try: ctx = G.world(now)                                          # read BEFORE the close: the tasks that wait on it are the ones whose open blockers name it
        except Exception: ctx = None
        if not GA._close(gh, n, f"{G.MARK} closed on the owner's answer \"drop {n}\" to the daily summary of {a.get('day')}. Undo: reopen it.", "not planned"): return "close failed"
        snap = {str(n): GA._snap(cur)}
        try: snap.update({str(k): v for k, v in GA._release(gh, n, ctx).items()})        # rule 23 (#4520): the tasks that waited on it are released, and undo puts their lines back
        except Exception: pass
        HL.log_action("close", n, "groomer", f"drop: the owner's answer to the question of {a.get('day')}", undo={"action": "CLOSE", "group": "owner", "snap": snap, "children": [], "answer": "drop"},
                      now=now, path=runs / HL.NAME, owner_task=True, title=cur.get("title") or "")
        a["answer"] = "drop"; save(runs, st)
        return f"#{n} closed on your answer"
    m = KEEP.match(t)
    if m:
        n = int(m.group(1)); st = load(runs); a = (st.get("asked") or {}).get(str(n))
        if not a: return f"#{n} was not asked about"
        a["answer"] = "keep"; save(runs, st)
        gst = G._read(runs / G.STATE, {}); gst.setdefault("kept", {})[str(n)] = a.get("fp") or "kept"; G._write(runs / G.STATE, gst)
        return f"#{n} kept; it is not suggested again unless it changes"
    return "not understood: undo <number>, drop <issue> or keep <issue>"

def unanswered_keep(now, runs):
    """No answer = keep (rule 22): an asked task with no answer after 3 days is recorded as kept on its facts."""
    st = load(runs); gst = G._read(Path(runs) / G.STATE, {})
    for k, a in (st.get("asked") or {}).items():
        if not a.get("answer") and a.get("day", "9") <= G.day(now - 3 * 86400):
            a["answer"] = "keep (no answer)"; gst.setdefault("kept", {})[k] = a.get("fp") or "kept"
    save(runs, st); G._write(Path(runs) / G.STATE, gst)

# ---------- the automatic rules of 3D ----------
def ab_check(now, runs):
    """Two owner undos of class (a) or (b) actions in 7 days: both classes back to shadow for 7 days."""
    st = load(runs); u = [x for x in st.get("owner_undos", []) if x["ts"] >= now - 7 * 86400 and x.get("owner_task")]
    if len(u) >= 2 and now >= st.get("ab_shadow_until", 0): st["ab_shadow_until"] = now + SHADOW_S; save(runs, st); return True
    return False

def ab_shadow(now, runs):
    return G.mode() == "shadow" or now < load(runs).get("ab_shadow_until", 0)

def protected_hit(entries, groups, now, runs, alarm=None):
    """Any applied action on a protected task (D5): every close and merge off at once and ONE alarm. groups: {issue: group now}. -> True when it fired."""
    bad = [e for e in entries if e.get("source") == "groomer" and e.get("kind") and (groups.get(e.get("issue")) == "protected" or (e.get("undo") or {}).get("group") == "protected")]
    if not bad: return False
    import groom_ladder as GL
    if GL.stop_closes(runs, now, "protected hit: an action on a money, privacy, secret or kid-safety task (#" + str(bad[0]["issue"]) + ")") and alarm:
        alarm("groom-protected", f"HYGIENE: protected hit: the groomer acted on protected task #{bad[0]['issue']}; every close and merge is off. Owner: inspector. Action: undo it (`python3 tools/runner/groom_apply.py undo {bad[0]['issue']}`) and fix the rule, then `python3 tools/runner/groom_ladder.py resume`.")
    return True
