"""#872 owner console mirror: the watchdog pushes open owner questions and notices to the console API (#869, D1) and,
when `console_answers = true`, pulls new D1 answers into `qwin.answer` (which writes the `owner-answer` record as today;
`owner_q.py gate` is unchanged). Shadow mode (default): mirror only, nothing is pulled.
Every payload goes through `scrub` and is refused without a names list (#783, #876). ONE alarm to the orchestrator after 30 min without a good sync.
Keys and url: ~/.oren/console.json {"url", "push_key", "read_key"}, never in the repo.
#977: several repos: every console project (config.toml `[console.projects]`, console.json "projects"; owner_q.console_projects) is mirrored with its
own repo + project name, and a pull takes the answered rows of every configured repo (the answer is written on the question's own repo). Every HTTP call is bounded (#365);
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
    if urllib.request.urlopen.__module__ == "urllib.request": __import__("runner").real_channel_blocked("console http " + method)   # #2802: a test that patched urlopen has a fake
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"x-console-key": key, "content-type": "application/json", "user-agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_S) as r: return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
            if e.code >= 500: log(f"HTTP {e.code} {method} {url.split('?')[0].rsplit('/', 1)[-1]} at {time.strftime('%Y-%m-%d %H:%M:%S')}: {' '.join(raw.replace(key, '***').split())[:200]}")   # #2623: the body (200 chars, a status text, no data) tells D1 over the limit from a redeploy
            return e.code, json.loads(raw or "{}")
        except Exception:                       # #1323: a non-JSON error body (e.g. Cloudflare text) is logged short, never with the key
            if e.code < 500: log(f"HTTP {e.code} {method} {url.split('?')[0].rsplit('/', 1)[-1]}: {' '.join(raw.replace(key, '***').split())[:200]}")
            return e.code, {}
    except Exception: return 0, {}

def _ms(iso):
    try: return int(datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError: return None

def question_payload(q, project, repo=None):
    """The console row of one open question (the shape of POST /api/console/question)."""
    text, opts, _ = QW.headline(q)
    rec = next((re.sub(r"\s*[(\[]?(מומלץ|recommended)[)\]]?\s*", " ", o, flags=re.I).strip() for o in opts if re.search(r"מומלץ|recommended", o, re.I)), None)
    n = QW.issue_no(q)
    text, opts = SC.scrub(text or q.get("text") or ""), [SC.scrub(o) for o in opts]     # #971: nothing reaches D1 unscrubbed
    p = {"repo": repo or R.REPO, "project": project, "key": q["key"], "text_he": text, "options": opts,
         "gates": [g for g in q.get("gates", [])], "recommended": rec, "asked_at": _ms(q.get("at"))}
    if n: p["issue"] = n
    return {k: v for k, v in p.items() if v is not None}

def notice_payload(q, project, repo=None):
    n = QW.issue_no(q)
    p = {"repo": repo or R.REPO, "project": project, "text_he": SC.scrub(q.get("text") or "")}
    if n: p["issue"] = n
    return p

def push(qs, c, st, project, now, repo=None):
    """Mirror open questions (all of them when the set changed or EVERY_S passed) and each new notice once. -> failed?"""
    items = [q for q in qs if not QW.is_note(q)]
    import owner_round as ORD                           # #1079: judgment questions go to the console ONE at a time, within the weekly time cap
    hold = ORD.held(items, question_payload, now, project, repo)
    for q in items:
        if q["key"] not in hold and ORD.kind_of(q)[0]: ORD.note_shown(q["key"], ORD.kind_of(q)[1])
    items = [q for q in items if q["key"] not in hold]
    digest = hashlib.sha1(json.dumps([question_payload(q, project, repo) for q in items], sort_keys=True).encode()).hexdigest()
    failed = False
    if digest != st.get("digest") or now - st.get("pushed_at", 0) >= EVERY_S:
        for q in items:
            code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question", c["push_key"], question_payload(q, project, repo))
            if code != 200: failed = True; st["carded"] = []; log(f"question {q['key']} not mirrored (HTTP {code}); retried next tick"); break   # #1363: not on the card any more
            carded = st.setdefault("carded", [])                # #1301: on the card at least once (qwin: a merge-ok question that never gets there for 30 min gets the PC page)
            if q["key"] not in carded: carded.append(q["key"]); del carded[:-500]
        else: st["digest"], st["pushed_at"] = digest, now
    sent = set(st.get("notices", []))
    for q in [q for q in qs if QW.is_note(q)]:
        if failed: break
        nk = hashlib.sha1((q["key"] + (q.get("text") or "")).encode()).hexdigest()[:16]
        if nk in sent: continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"], notice_payload(q, project, repo))
        if code != 200: failed = True; log(f"notice {q['key']} not mirrored (HTTP {code}); retried next tick"); break
        sent.add(nk)
    st["notices"] = sorted(sent)[-500:]
    return failed

def pull(opens, c, st):
    """console_answers = true: each answered D1 row of a configured repo whose question is still open there -> qwin.answer once
    (on the question's own repo). `opens` = {repo: {open question keys}}. A question already answered another way is no longer open
    (its record exists): no second record. -> failed?"""
    rk = c.get("read_key")
    if not rk: log("no read_key in console.json: nothing pulled"); return True
    code, d = http("GET", c["url"].rstrip("/") + "/api/console/questions?state=answered", rk)
    if code != 200: log(f"answers not read (HTTP {code}); retried next tick"); return True
    done = set(st.get("pulled", []))
    for r in d.get("questions", []):
        k, repo = r.get("key"), r.get("repo")
        dk = k if repo == R.REPO else f"{repo}|{k}"       # the main repo keeps its old bare keys in `pulled`
        if repo not in opens or dk in done or k not in opens[repo] or not r.get("answer"): continue
        via = r.get("via") if r.get("via") in ("console", "chat-card") else "console"
        res = QW.answer(k, r["answer"], via=via, **({} if repo == R.REPO else {"repo": repo}))
        if not res.get("question_back"):                   # a question back is no answer: it stays open
            done.add(dk)
            import owner_round as ORD; ORD.answered(k, time.time())      # #1079: a judgment answer uses up its minutes of the weekly cap
        log(f"answer for {k} pulled from the console (via {via})")
    st["pulled"] = sorted(done)[-500:]
    return False

def pr_now(repo, n):
    """-> (state, headRefOid) of PR n now, None when gh failed (then nothing is closed). Replaced by a fake in tests."""
    rc, out = R.run(["gh", "pr", "view", str(n), "--repo", repo, "--json", "state,headRefOid"], timeout=60)
    try: d = json.loads(out) if rc == 0 else None
    except ValueError: d = None
    return (d.get("state") or "", d.get("headRefOid") or "") if isinstance(d, dict) else None

def close_stale_merge_ok(qs, repo):
    """#1619: a merge-OK question whose PR is merged or closed, or whose head moved on (ensure_item asks a NEW question per head and nothing
    closed the old one), is marked answered by the App bot as 'closed by the runner' - never an owner answer. Removes the closed ones from `qs`
    in place, so the push no longer sends them and close_gone then clears their D1 rows. A gh failure closes nothing (retried next tick)."""
    import merge_ok as MOK
    seen = {}
    for q in list(qs):
        text = q.get("text") or ""
        m = MOK.MARK_RE.search(text)
        if not (MOK.is_merge_ok(text) and m): continue
        u = MOK.PR_URL_RE.search(text)
        pr = (u[1] if u else repo, int(m[1]))
        if pr not in seen: seen[pr] = pr_now(*pr)
        now = seen[pr]
        why = MOK.stale_why(text, *now) if now else ""
        if not why: continue
        with OQ.in_repo(repo): ok = OQ.mark_answered(q["key"], MOK.CLOSED_BY_RUNNER)
        if ok: qs.remove(q); log(f"closed merge-OK {repo}|{q['key']}: {why}")
        else: log(f"merge-OK {repo}|{q['key']} ({why}) not closed yet; retried next tick")

def close_gone(opens, c, st):
    """#1619: a D1 row still OPEN whose question is no longer open locally (answered another way, PR merged or closed, stale) -> POST question-close
    (push key; not an owner answer). Runs every tick, so the rows that piled up before this existed are cleared once, the first time. -> failed?"""
    rk = c.get("read_key")
    if not rk: log("no read_key in console.json: nothing closed"); return False      # no way to list D1 rows: not a failure here, unlike pull() which reports it; the log line is the trace
    code, d = http("GET", c["url"].rstrip("/") + "/api/console/questions?state=open", rk)
    if code != 200: log(f"open rows not read (HTTP {code}); retried next tick"); return True
    for r in d.get("questions", []):
        repo, k = r.get("repo"), r.get("key")
        if repo not in opens or k in opens[repo] or not k or r.get("answered_at") is not None: continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question-close", c["push_key"], {"repo": repo, "key": k})
        if code != 200: log(f"question {k} not closed (HTTP {code}); retried next tick"); return True
        log(f"closed {repo}|{k}" + (f" (#{r['issue']})" if r.get("issue") else "") + ": no longer open locally")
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
        failed, opens = False, {}
        for project, repo in OQ.console_projects(c).items():      # #977: every console project, each with its own repo's questions
            with OQ.in_repo(repo): qs = OQ.open_list()
            if qs is None: failed = True; continue
            try: close_stale_merge_ok(qs, repo)             # #1619: before the push, so a moot merge-OK card is never sent again
            except Exception as e: log(f"merge-OK close failed: {type(e).__name__}: {e}")
            sub = st if repo == R.REPO else st.setdefault("repos", {}).setdefault(repo, {})   # the main repo's state stays where it was
            failed = push(qs, c, sub, project, now, repo) or failed
            opens[repo] = {q["key"] for q in qs if not QW.is_note(q)}
        if not failed: failed = close_gone(opens, c, st)       # #1619: D1 never keeps a question that is closed locally
        if (R.CFG.get("console_answers", False) if answers is None else answers) and not failed:
            failed = pull(opens, c, st)
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); failed = True
    try: alarm_if_stuck(st, failed, now)
    except Exception as e: log(f"alarm failed: {type(e).__name__}: {e}")
    _save(st)
    return failed
