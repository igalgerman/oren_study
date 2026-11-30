"""#872 owner console mirror: the watchdog pushes open owner questions and notices to the console API (#869, D1) and,
when `console_answers = true`, pulls new D1 answers into `qwin.answer` (which writes the `owner-answer` record as today;
`owner_q.py gate` is unchanged). Shadow mode (default): mirror only, nothing is pulled.
#971: also the undo safeguard of a chat answer (inspector chat #803): it is put on the card ('נרשמה תשובה: ... - בטל (10 דק')'),
the owner's בטל / אשר tap is pulled back, and only a card that showed it lets it come into force (qwin.chat_tick).
Every payload goes through `scrub` and is refused without a names list (#783, #876). ONE alarm to the orchestrator after 30 min without a good sync.
Keys and url: ~/.oren/console.json {"url", "push_key", "read_key"}, never in the repo. Every HTTP call is bounded (#365);
a failure is logged and retried next tick, it never raises into the tick."""
import hashlib, json, os, re, time, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path
import runner as R
import owner_q as OQ
import qwin as QW
import scrub as SC

EVERY_S = 600                                   # push at least this often even when nothing changed
HTTP_S = 10
UA = "oren-runner/1.0"                          # #1323: Cloudflare refuses the default Python-urllib User-Agent (403, error 1010)
SYNC_ALARM_S = 1800                             # #971: ONE alarm after this long without a good sync
STATE = R.RUNS / "console_mirror.json"
CONF = Path(os.environ.get("OREN_CONSOLE_JSON") or Path.home() / ".oren" / "console.json")

def log(m): QW.log("console: " + m)

def conf():
    try: c = json.loads(CONF.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    return c if c.get("url") and c.get("push_key") else None

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(s):
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s), encoding="utf-8")
    except OSError: pass

def http(method, url, key, body=None):
    """-> (status, parsed json or {}); network errors -> (0, {}). Replaced by a fake in tests."""
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"x-console-key": key, "content-type": "application/json", "user-agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_S) as r: return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = ""
        try: raw = e.read().decode("utf-8", "replace"); return e.code, json.loads(raw or "{}")
        except Exception:                       # #1323: a non-JSON error body (e.g. Cloudflare text) is logged short, never with the key
            log(f"HTTP {e.code} {method} {url.split('?')[0].rsplit('/', 1)[-1]}: {' '.join(raw.replace(key, '***').split())[:80]}")
            return e.code, {}
    except Exception: return 0, {}

def _ms(iso):
    try: return int(datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError: return None

def question_payload(q, project):
    """The console row of one open question (the shape of POST /api/console/question)."""
    text, opts, _ = QW.headline(q)
    rec = next((re.sub(r"\s*[(\[]?(מומלץ|recommended)[)\]]?\s*", " ", o, flags=re.I).strip() for o in opts if re.search(r"מומלץ|recommended", o, re.I)), None)
    n = QW.issue_no(q)
    text, opts = SC.scrub(text or q.get("text") or ""), [SC.scrub(o) for o in opts]     # #971: nothing reaches D1 unscrubbed
    p = {"repo": R.REPO, "project": project, "key": q["key"], "text_he": text, "options": opts,
         "gates": [g for g in q.get("gates", [])], "recommended": rec, "asked_at": _ms(q.get("at"))}
    if n: p["issue"] = n
    return {k: v for k, v in p.items() if v is not None}

def notice_payload(q, project):
    n = QW.issue_no(q)
    p = {"repo": R.REPO, "project": project, "text_he": SC.scrub(q.get("text") or "")}
    if n: p["issue"] = n
    return p

def push(qs, c, st, project, now):
    """Mirror open questions (all of them when the set changed or EVERY_S passed) and each new notice once. -> failed?"""
    items = [q for q in qs if not QW.is_note(q)]
    digest = hashlib.sha1(json.dumps([question_payload(q, project) for q in items], sort_keys=True).encode()).hexdigest()
    failed = False
    if digest != st.get("digest") or now - st.get("pushed_at", 0) >= EVERY_S:
        for q in items:
            code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question", c["push_key"], question_payload(q, project))
            if code != 200: failed = True; log(f"question {q['key']} not mirrored (HTTP {code}); retried next tick"); break
            carded = st.setdefault("carded", [])                # #1301: on the card at least once (qwin: a merge-ok question that never gets there for 30 min gets the PC page)
            if q["key"] not in carded: carded.append(q["key"]); del carded[:-500]
        else: st["digest"], st["pushed_at"] = digest, now
    sent = set(st.get("notices", []))
    for q in [q for q in qs if QW.is_note(q)]:
        if failed: break
        nk = hashlib.sha1((q["key"] + (q.get("text") or "")).encode()).hexdigest()[:16]
        if nk in sent: continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"], notice_payload(q, project))
        if code != 200: failed = True; log(f"notice {q['key']} not mirrored (HTTP {code}); retried next tick"); break
        sent.add(nk)
    st["notices"] = sorted(sent)[-500:]
    return failed

def pending_payload(key, ch, now):
    """The card row of a pending chat answer: the quote of the owner's words, scrubbed; `until` = when it comes into force (card time + 10 min)."""
    return {"repo": R.REPO, "key": key, "answer": SC.scrub(ch.get("answer", "")), "quote": SC.scrub(ch.get("quote") or ch.get("answer") or "")[:500],
            "at": int(ch.get("seen", now) * 1000), "until": int((now + QW.CHAT_WINDOW_S) * 1000), "state": "pending"}

def sync_pending(qs, c, st, now):
    """#971 safeguard: put each pending chat answer on the card (a 200 starts its 10 min window: `qwin.chat_card_shown`), pull the owner's
    `undo` / `approve` tap (`qwin.chat_decide`), and clear the card row once the answer is final, undone or closed. -> failed?"""
    base, failed = c["url"].rstrip("/"), False
    shown = st.setdefault("pend", {})
    cs = QW.load_chat()
    for key, ch in cs.items():
        if ch.get("final") or ch.get("undo") or shown.get(key) == ch.get("answer"): continue
        code, _ = http("POST", base + "/api/console/pending", c["push_key"], pending_payload(key, ch, now))
        if code != 200: failed = True; log(f"pending chat answer {key} not shown on the card (HTTP {code}); retried next tick"); continue
        QW.chat_card_shown(key, now); shown[key] = ch.get("answer")
    rk = c.get("read_key")
    if not rk: log("no read_key in console.json: no card decisions pulled"); return True
    code, d = http("GET", base + "/api/console/pending", rk)
    if code != 200: log(f"card decisions not read (HTTP {code}); retried next tick"); failed = True
    else:
        for r in d.get("pending", []):
            k = r.get("key")
            if r.get("repo") != R.REPO or k not in shown or r.get("decision") not in ("undo", "approve"): continue
            if QW.chat_decide(k, r["decision"]): log(f"card decision {r['decision']} for {k} applied")
    cs = QW.load_chat()
    for key in list(shown):
        ch = cs.get(key) or {}
        if ch and not ch.get("final") and not ch.get("undo"): continue
        state = "final" if ch.get("final") else "undone" if ch.get("undo") else "closed"
        code, _ = http("POST", base + "/api/console/pending", c["push_key"], {"repo": R.REPO, "key": key, "state": state})
        if code == 200: del shown[key]
        else: failed = True; log(f"card row {key} not cleared (HTTP {code}); retried next tick")
    return failed

def pull(qs, c, st):
    """console_answers = true: each answered D1 row of this repo whose question is still open here -> qwin.answer once.
    A question already answered another way is no longer open (its record exists): no second record. -> failed?"""
    rk = c.get("read_key")
    if not rk: log("no read_key in console.json: nothing pulled"); return True
    code, d = http("GET", c["url"].rstrip("/") + "/api/console/questions?state=answered", rk)
    if code != 200: log(f"answers not read (HTTP {code}); retried next tick"); return True
    open_keys = {q["key"] for q in qs if not QW.is_note(q)}
    done = set(st.get("pulled", []))
    for r in d.get("questions", []):
        k = r.get("key")
        if r.get("repo") != R.REPO or k in done or k not in open_keys or not r.get("answer"): continue
        via = r.get("via") if r.get("via") in ("console", "telegram", "chat-card") else "console"
        res = QW.answer(k, r["answer"], via=via)
        if not res.get("question_back"): done.add(k)      # a question back is no answer: it stays open
        log(f"answer for {k} pulled from the console (via {via})")
    st["pulled"] = sorted(done)[-500:]
    return False

def alarm_if_stuck(st, failed, now):
    """#971: ONE alarm to the orchestrator after SYNC_ALARM_S without a good sync; a good sync re-arms it."""
    if not failed: st["ok_at"], st["alarmed"] = now, False; return
    st.setdefault("ok_at", now)
    if now - st["ok_at"] >= SYNC_ALARM_S and not st.get("alarmed"):
        st["alarmed"] = True
        QW._hc("send", "orchestrator", f"console sync with D1 has failed for {SYNC_ALARM_S // 60}+ min (see the qwin log): "
               "owner questions are not on the chat card; check ~/.oren/console.json, the Pages secrets and the network", timeout=30)
        log("ALARM: no good sync for 30 min")

def tick(now=None, answers=None):
    """One watchdog pass. Returns True when something failed (the caller's backoff counts it); never raises."""
    now = time.time() if now is None else now
    c = conf()
    if not c: return False
    st = _load()
    try:
        SC.require()                            # #876: no names list, nothing is sent
        qs = OQ.open_list()
        if qs is None: failed = True
        else:
            failed = push(qs, c, st, R.CFG.get("console_project", "oren"), now)
            if (R.CFG.get("console_answers", False) if answers is None else answers) and not failed:
                failed = pull(qs, c, st)
                failed = sync_pending(qs, c, st, now) or failed
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); failed = True
    try: alarm_if_stuck(st, failed, now)
    except Exception as e: log(f"alarm failed: {type(e).__name__}: {e}")
    _save(st)
    return failed
