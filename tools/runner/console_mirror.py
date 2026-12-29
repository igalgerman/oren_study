"""#872 owner console mirror: the watchdog pushes open owner questions and notices to the console API (#869, D1) and,
when `console_answers = true`, pulls new D1 answers into `qwin.answer` (which writes the `owner-answer` record as today;
`owner_q.py gate` is unchanged). Shadow mode (default): mirror only, nothing is pulled.
Every payload goes through `scrub` and is refused without a names list (#783, #876). ONE alarm to the orchestrator after 30 min without a good sync.
#5695: a 4xx answer to ONE card (push, notice, close, receipt) is logged with its key, raised once as CONSOLE-CARD-REFUSED and the pass goes on; only a 5xx or no answer fails it.
#5929: a question the owner types back on a card is relayed once (`asked_back`) and its console row is opened again (`reopen_asked`).
Keys and url: ~/.oren/console.json {"url", "push_key", "read_key"}, never in the repo.
#977: several repos: every console project (config.toml `[console.projects]`, console.json "projects"; owner_q.console_projects) is mirrored with its
own repo + project name, and a pull takes the answered rows of every configured repo (the answer is written on the question's own repo). Every HTTP call is bounded (#365);
a failure is logged and retried next tick, it never raises into the tick."""
import hashlib, json, os, re, time, urllib.error, urllib.parse, urllib.request, contextlib
from datetime import datetime
from pathlib import Path
import runner as R
import testguard as TGD
import owner_q as OQ
import qwin as QW
import scrub as SC
import pc_down as PD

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
    TGD.http("console http " + method)   # #2802
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"x-console-key": key, "content-type": "application/json", "user-agent": UA})
    try:
        with R.ghcache.waiting(f"http {method} {url.split('?')[0].rsplit('/', 1)[-1]}"), urllib.request.urlopen(req, timeout=HTTP_S) as r: return r.status, json.loads(r.read().decode("utf-8") or "{}")   # #5068: timed for the step's log line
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

def one_card(code):
    """#5695: the console refused THIS card (4xx): the other cards and the answers go on."""
    return 400 <= code < 500

def refused(st, repo, key, code, what):
    """#5695: the log line every time, the named alarm once per card (st["refused_alarmed"]; a deferred alarm is raised again next time). Never raises."""
    log(f"{what} {key} refused by the console (HTTP {code}); the other cards go on")
    seen = st.get("refused_alarmed") or []
    if f"{repo}|{key}" in seen: return
    try:
        import alerts
        out = alerts.raise_alarm("CONSOLE-CARD-REFUSED", key, f"the console refused the {what} {repo}|{key} (HTTP {code}): the owner does not get it; see the qwin log, shorten or fix the card")
        if out != "deferred": st["refused_alarmed"] = (seen + [f"{repo}|{key}"])[-300:]
    except Exception as e: log(f"alarm failed: {type(e).__name__}: {e}")

def cut(text, n):
    """#5695: at most n characters as the server counts them (JavaScript: UTF-16 units), never half a pair."""
    return text.encode("utf-16-le", "surrogatepass")[:2 * n].decode("utf-16-le", "ignore")

def _ms(iso):
    try: return int(datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError: return None

_TP = [None, ("", {})]      # #3734 (key of the GitHub cache read, its (default project, {issue: project}) map)

def board():
    """#3734 the factory board's module (tools/herdr/factory-board/board.py): the ONE place that finds it (console_now's builder, the journal and the question rows all use it)."""
    d = str(Path(__file__).resolve().parents[1] / "herdr" / "factory-board")
    if d not in __import__("sys").path: __import__("sys").path.insert(0, d)
    import board as B
    return B

def task_projects(runs=None):
    """#3734 -> (default project name, {issue number: project name}) from the local GitHub cache and the registry, read again only when the cache file or the registry changes. ('', {}) when the board cannot be read."""
    runs = Path(runs or R.RUNS)
    try:
        f = runs / "gh_cache.json"; key = (str(runs), f.stat().st_mtime if f.exists() else 0, str(os.environ.get("PROJECTS_TOML")))
        if _TP[0] != key: _TP[0], _TP[1] = key, board().task_projects(runs)
        return _TP[1]
    except Exception: return "", {}

def _issue_project(n, project, repo):
    """#3734 a question or notice of the main repo says the registry project of its issue (the game side or the default; no issue = the default), from the local GitHub cache: the console's
    project switcher needs the real project, not the one console name every row used to carry. A row of another console project (another repo) keeps its own name."""
    if repo not in (None, R.REPO): return project
    dflt, tm = task_projects()
    return (tm.get(n, dflt) if n else dflt) or project

def question_payload(q, project, repo=None, base=None):
    """The console row of one open question (the shape of POST /api/console/question).
    #3035: `base` = the console address of the local config (never in the repo): a merge card then carries the link that opens exactly that card."""
    text, opts, _ = QW.headline(q)
    mark = r"\s*[(\[]?(מומלץ|recommended)[)\]]?\s*"
    ri = next((i for i, o in enumerate(opts) if re.search(r"מומלץ|recommended", o, re.I)), None)
    if ri is not None and not re.sub(mark, " ", opts[ri], flags=re.I).strip(): ri = None     # #5734: an option that is only the marker word recommends nothing
    n = QW.issue_no(q)
    if QW.is_merge_ok(q): opts = [__import__("merge_ok").plain_option(o) for o in opts]      # #3500: the console answer is the option's own text ('מאשר מיזוג' / 'לא עכשיו'), the star shows the recommended one
    text, opts = SC.scrub(text or q.get("text") or ""), [SC.scrub(o) for o in opts]     # #971: nothing reaches D1 unscrubbed
    rec = None if ri is None else cut(opts[ri], 200) or None   # #5748: the option as sent (the console stars the equal one); #5734: the server refuses an empty one or one over 200; scrubbed above, so a cut never leaves a part of a name
    p = {"repo": repo or R.REPO, "project": _issue_project(n, project, repo), "key": q["key"], "text_he": cut(text, 2000), "options": opts[:10],
         "gates": [g for g in q.get("gates", [])], "recommended": rec, "asked_at": _ms(q.get("at"))}
    if n: p["issue"] = n
    import owner_why as OW                                # #3399: why / why-you / keep / what it blocks, scrubbed; a merge card reads them from its own text; an old card sends none
    mw, my = OW.merge_fields(q.get("text") or "")
    w = OW.scrubbed({k: q.get(k) for k in ("why", "keep", "why_you", "blocks", "card")} if any(q.get(k) for k in ("why", "keep", "why_you", "blocks", "card")) else OW.make(mw, "merge-system", my) if mw else {})
    if w: p["why"] = w
    if q.get("more"):                                     # #5721: the added questions reach the card: under 'what is asked', with the first card's own 'asked' line
        cd = dict((w or {}).get("card") or {}); asked = cd.pop("asked", "")
        p["text_he"] = "\n".join(x for x in [text, " ".join(f"{i}) {o}" for i, o in enumerate(opts, 1)), asked, *(SC.scrub(m) for m in q["more"])] if x)[:2000]
        p["options"], p["recommended"] = [], None         # a button would answer only the first question: he writes one answer to all of them
        if w and w.get("card"): p["why"] = {**w, "card": cd}
    mk = merge_ref(q.get("text") or "")
    if mk: p["merge"] = {"pr": mk[0], "head": mk[1]}      # #2869: the console knows this card is a merge card of exactly this head
    if mk and base: p["merge"]["link"] = card_link(base, q["key"])   # #3035: its own field: the chat card draws it as 'open in the console' (no key, no token in it)
    return {k: v for k, v in p.items() if v is not None}

def card_link(base, key):
    """#3035: the console link to ONE card: the page address and the card id as the fragment (read by the page only; the login stays as today)."""
    return base.rstrip("/") + "/console#" + urllib.parse.quote(key, safe="")

def merge_ref(text):
    """#2869: (pr, head) of a merge-OK card text, else None (the machine marker, never the wording)."""
    import merge_ok as MOK
    return MOK.mark_of(text) if MOK.is_merge_ok(text) else None

def notice_payload(q, project, repo=None):
    n = QW.issue_no(q)
    p = {"repo": repo or R.REPO, "project": _issue_project(n, project, repo), "text_he": SC.scrub(q.get("text") or "")}   # #3734 a notice sits under its issue's registry project, like a question
    if n: p["issue"] = n
    return p

def push(qs, c, st, project, now, repo=None, declined=()):
    """Mirror open questions (all of them when the set changed or EVERY_S passed) and each new notice once. -> failed?
    #4083: a question `unlisted` names (answered elsewhere, declined 'not now', a duplicate) is not mirrored."""
    bad = unlisted(qs, declined)
    items = [q for q in qs if not QW.is_note(q) and q["key"] not in bad]
    import owner_round as ORD                           # #1079: judgment questions go to the console ONE at a time, within the weekly time cap
    hold = ORD.held(items, question_payload, now, project, repo)
    for q in items:
        if q["key"] not in hold and ORD.kind_of(q)[0]: ORD.note_shown(q["key"], ORD.kind_of(q)[1])
    items = [q for q in items if q["key"] not in hold]
    st["held"] = sorted(hold)                          # #3425: card_push must not push or alarm a held question
    digest = hashlib.sha1(json.dumps([question_payload(q, project, repo, c["url"]) for q in items], sort_keys=True).encode()).hexdigest()
    failed = False
    if digest != st.get("digest") or now - st.get("pushed_at", 0) >= EVERY_S:
        no = []                                          # #5695: the cards the console refused in this push
        for q in items:
            code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question", c["push_key"], question_payload(q, project, repo, c["url"]))
            if one_card(code): no.append(q["key"]); refused(st, repo or R.REPO, q["key"], code, "question")
            elif code != 200: failed = True; log(f"question {q['key']} not mirrored (HTTP {code}); retried next tick"); break
        else: st["digest"], st["pushed_at"] = digest, now
        st["refused"] = sorted(set(no) | set(st.get("refused", []) if failed else []))
    sent = set(st.get("notices", []))
    for q in [q for q in qs if QW.is_note(q)]:
        if failed: break
        nk = hashlib.sha1((q["key"] + (q.get("text") or "")).encode()).hexdigest()[:16]
        if nk in sent: continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/notice", c["push_key"], notice_payload(q, project, repo))
        if one_card(code): refused(st, repo or R.REPO, q["key"], code, "notice"); continue
        if code != 200: failed = True; log(f"notice {q['key']} not mirrored (HTTP {code}); retried next tick"); break
        sent.add(nk)
    st["notices"] = sorted(sent)[-500:]
    return failed

def shown(qs, st):
    """#3425: the cards push() really mirrored (not the round questions it held back, #1079, nor the ones the console refused, #5695)."""
    return [q for q in qs if q["key"] not in set(st.get("held", [])) | set(st.get("refused", []))]

LISTED_FRESH_S = 1200      # #3726: the saved list is current for 20 min (the watchdog loop can take 10 min); an older one is unknown

def declined_set(st):
    """#4083: {'pr:head'} of the merge cards the owner answered 'not now' (merge_card_answer keeps them): that head is not shown again, a new head is a new card."""
    d = st.get("declined")      # the older local list; #3935: the one record of an answer is merge_ok.note_answer (console, chat and GitHub answers all write it)
    import merge_ok as MOK
    return (set(d) if isinstance(d, (dict, list)) else set()) | MOK.noted_refusals()

def unlisted(qs, declined=()):
    """#4083 pure: {key: why} of the open questions that must NOT be on the Needs-you list: already answered in another channel ('answered'), a merge card of a head the owner
    answered 'not now' ('declined'), or a second open card for the same thing ('duplicate': the same merge PR+head, or the same gates and text; the oldest stays)."""
    out, seen = {}, set()
    for q in qs:
        if QW.is_note(q): continue
        k, text = q.get("key"), q.get("text") or ""
        mk = merge_ref(text)
        if OQ.answered_elsewhere(k): out[k] = "answered"; continue
        if mk and f"{mk[0]}:{mk[1]}" in declined: out[k] = "declined"; continue
        ident = ("merge", mk[0], mk[1]) if mk else ("q", tuple(q.get("gates") or ()), text) if q.get("gates") and text else None
        if ident:
            if ident in seen: out[k] = "duplicate"; continue
            seen.add(ident)
    return out

def later_keys(c, st, now):
    """#4443 {'repo|key'} of the cards the owner moved to later (kept on the console, every device): they are not in the needs-you count. The console says it with the read key; when it
    cannot be read the last good set holds (st['later']), never a jump in the count. A card past its due time is not in the console's answer: it counts again."""
    code, d = http("GET", c["url"].rstrip("/") + "/api/console/later", c.get("read_key") or "")
    if code == 200 and isinstance(d.get("later"), list):
        st["later"] = sorted({f"{x.get('repo')}|{x.get('key')}" for x in d["later"] if isinstance(x, dict)})
    return set(st.get("later") or [])

def listed_of(qs, st, declined=()):
    """#3726: the cards the console's Needs-you list really shows = the open questions push() mirrored: no notes, no round questions it held back, none that `unlisted` names (#4083)."""
    bad = unlisted(qs, declined)
    return [q for q in shown(qs, st) if not QW.is_note(q) and q["key"] not in bad]

def listed_snapshot(now, st=None):
    """#3726: the console's own list as the last good mirror pass saw it -> the slim cards (modcache.qs_of), or None (unknown) when there is none, it is older than LISTED_FRESH_S,
    or the pass failed on a project (a partial list is never a short count)."""
    st = _load() if st is None else st
    l, at = st.get("listed"), st.get("listed_at")
    if not isinstance(l, list) or not isinstance(at, (int, float)) or now - at > LISTED_FRESH_S: return None
    try: qk = OQ.queued_keys()       # #4714: an answer made since that pass (record still queued, or answered in chat) leaves the list at once, like owner_q open
    except Exception: qk = set()
    l = l + fresh_cards(l, now)       # #5060: a card recorded in the last minutes is on the list before the mirror pass has pushed it
    moot = moot_keys(l, now)          # #4980: a merge card whose PR merged (or moved on) since that pass leaves the list at once, not one mirror pass later
    return [q for q in l if q.get("key") not in qk and q.get("key") not in moot and not OQ.answered_elsewhere(q.get("key"))]

FRESH_FILE = R.RUNS / "console_fresh.json"
FRESH_EVERY_S, FRESH_KEEP_S, FRESH_FAIL_S = 60, 300, 300

def fresh_pass(now=None, st=None):
    """#5060: a NEW merge-OK card shows on the needs-you list within 2 minutes of its record, not after the next full mirror pass (2-4 min, longer when it fails). At most once a minute (the watchdog's fast
    pass starts it in the background) the open cards are read and the merge-OK ones not yet in the mirrored list are kept in console_fresh.json (a file of its own: the mirror pass saves its state whole). listed_snapshot adds
    them for FRESH_KEEP_S; the mirror pass lists them by itself after that. Never raises. -> True when it read."""
    now = time.time() if now is None else now
    try: f = json.loads(FRESH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError): f = {}
    f = f if isinstance(f, dict) else {}
    wait = FRESH_FAIL_S if f.get("fails", 0) > 1 else FRESH_EVERY_S      # one failed read is tried again after a minute, so the card still shows within 2
    if now - f.get("read", 0) < FRESH_EVERY_S or now - f.get("failed", 0) < wait: return False
    def keep(d): FRESH_FILE.parent.mkdir(parents=True, exist_ok=True); FRESH_FILE.write_text(json.dumps(d), encoding="utf-8")
    try:
        st = _load() if st is None else st
        qs = OQ.open_list()
        if qs is None: keep({**f, "failed": now, "fails": f.get("fails", 0) + 1}); return False      # GitHub did not answer: see `wait` above
        have = {q.get("key") for q in st.get("listed") or []}
        bad = unlisted(qs, declined_set(st)); held = set(st.get("held", [])) | set(st.get("refused", []))
        new = [q for q in qs if q.get("key") and q["key"] not in have and q["key"] not in bad and q["key"] not in held and not QW.is_note(q) and merge_ref(q.get("text") or "")]
        import modcache
        keep({"read": now, "cards": modcache.qs_of(new)})
        return True
    except Exception: return False

def fresh_cards(have, now):
    """#5060: the merge-OK cards fresh_pass saw that the mirrored list `have` does not hold yet (kept FRESH_KEEP_S)."""
    try: f = json.loads(FRESH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return []
    if not isinstance(f, dict) or not isinstance(f.get("cards"), list) or now - f.get("read", 0) > FRESH_KEEP_S: return []
    keys = {q.get("key") for q in have}
    return [q for q in f["cards"] if isinstance(q, dict) and q.get("key") not in keys]

PRS_FRESH_S = 600          # #4980: the gh cache's PR list decides a moot merge card only while it is this fresh

def moot_keys(cards, now, cache=None):
    """#4980 -> {key} of the merge cards in `cards` that the shared gh cache (local file, no call) shows moot: the PR merged or closed, or a new head (merge_ok.stale_why).
    Only the main repo's PRs (the cache holds them); an old cache, a PR the cache does not hold, or a card of another repo is never called moot (the mirror's live check decides)."""
    import merge_ok as MOK, ghcache
    c = ghcache.view() if cache is None else cache
    if not isinstance(c, dict) or now - (c.get("ts") or 0) > PRS_FRESH_S: return set()
    prs = {p.get("number"): p for p in c.get("prs") or [] if isinstance(p, dict)}
    out = set()
    for q in cards or []:
        text = (q.get("text") or "") if isinstance(q, dict) else ""
        mk = merge_ref(text)
        if not mk: continue
        u = MOK.PR_URL_RE.search(text)
        if u and u[1] != R.REPO: continue
        p = prs.get(mk[0])
        if p and MOK.stale_why(text, p.get("state") or "", p.get("headRefOid") or ""): out.add(q.get("key"))
    return out

FAST_STATE = R.RUNS / "console_fastclose.json"

def close_answered(now=None, c=None):
    """#4980: push on answer: a card the last mirror pass listed that is now answered on this PC (record queued, or answered in the chat / console) is closed on the console
    within one fast pass (~20 s), not one main loop later (2-4 min, close_gone). Only the main repo's cards; each key is closed once (own state file: the mirror's
    file has its own writer). Nothing is read from the console or GitHub: one POST per newly answered card. -> failed?"""
    now = time.time() if now is None else now
    c = c or conf()
    if not c: return False
    l = _load().get("listed")
    if not isinstance(l, list): return False
    try: fs = json.loads(FAST_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): fs = {}
    if not isinstance(fs, dict): fs = {}
    done = fs.get("closed") if isinstance(fs.get("closed"), dict) else {}
    try: qk = OQ.queued_keys()
    except Exception: qk = set()
    failed = False
    for q in l:
        k, repo = q.get("key"), q.get("repo") or R.REPO
        if not k or repo != R.REPO or f"{repo}|{k}" in done or not (k in qk or OQ.answered_elsewhere(k)): continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question-close", c["push_key"], {"repo": repo, "key": k})
        if one_card(code): refused(fs, repo, k, code, "close of the answered card"); continue
        if code != 200: log(f"answered card {k} not closed now (HTTP {code}); the mirror pass closes it"); failed = True; break
        done[f"{repo}|{k}"] = now; log(f"closed {repo}|{k} at once: answered on this PC")
    fs["closed"] = {dk: t for dk, t in done.items() if now - t < 86400}
    try: FAST_STATE.parent.mkdir(parents=True, exist_ok=True); FAST_STATE.write_text(json.dumps(fs), encoding="utf-8")
    except OSError: pass
    return failed

def post_receipt(c, repo, key, state, detail):
    """#2869: the receipt of a merge card on the console (push key): state merged | refused, detail one short Hebrew line. -> the HTTP status (200 = the console has it)."""
    code, _ = http("POST", c["url"].rstrip("/") + "/api/console/merge-receipt", c["push_key"], {"repo": repo, "key": key, "state": state, "detail": SC.scrub(detail)[:200]})
    return code

def asked_id(r):
    """#5929: one typed answer = its card and the time it was typed: a later question or answer on the same card is a new one."""
    return f"{r.get('repo')}|{r.get('key')}|{r.get('answered_at')}"

def asked_back(st, r):
    """#5929: remember that this row held a question back and was relayed; reopen_asked opens the card again."""
    st.setdefault("asked_back", {})[asked_id(r)] = {"repo": r["repo"], "key": r["key"], "answered_at": r.get("answered_at"), "reopened": False}

def reopen_asked(opens, c, st):
    """#5929: the console closed the row when he typed; open it again (push key; only that answered_at, a newer answer stays). Not taken = tried again next tick, without a
    second relay, also when the row is no longer pulled. A question no longer open here is left as it is. Over 300, the oldest with nothing left to open are forgotten. -> failed?"""
    m = st.get("asked_back") or {}
    waits = {i for i, e in m.items() if not e["reopened"] and e["key"] in opens.get(e["repo"], ())}
    for i in [i for i in m if i not in waits][:max(0, len(m) - 300)]: m.pop(i)
    for e in [m[i] for i in m if i in waits]:
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question-reopen", c["push_key"], {k: e[k] for k in ("repo", "key", "answered_at")})
        if one_card(code): refused(st, e["repo"], e["key"], code, "reopen of the question"); continue
        if code != 200: log(f"question {e['key']} not opened again (HTTP {code}); retried next tick"); return True
        e["reopened"] = True; log(f"opened {e['repo']}|{e['key']} again: he asked a question back")
    return False

def merge_card_answer(c, st, r, mk, opens):
    """#2869: an answered D1 row of a merge card (mk = {repo, pr, head, prrepo}). Only the owner's console login counts (merge_ok.CONSOLE_VIA: the page or the
    card in the chat; any other `via` is a relayed answer), and only while the PR is open at exactly the head of the card: otherwise the answer is REFUSED
    with a receipt, no owner-answer record is written, the card leaves the list and the next sweep asks the new head once it is reviewed (merge_ok.ensure_item).
    An accepted answer is relayed once (qwin.answer) and its receipt (merged / refused) follows from receipts(). -> True when settled, False = retry next tick.
    #5929: a question typed back is checked first: it is no answer to the head, so nothing is noted and no receipt is sent."""
    import merge_ok as MOK
    repo, k, ans = r["repo"], r["key"], r["answer"]
    asks = r.get("via") in MOK.CONSOLE_VIA and QW.question_back(ans, "")      # no options passed: a tap never ends with '?', so a question that names one ('not now?') is still a question
    if asks and k in opens.get(repo, ()):
        QW.relay_question_back(k, r.get("text_he") or "", ans, f"merge card of PR #{mk['pr']}")
        asked_back(st, r); return True
    live = pr_now(mk["prrepo"], mk["pr"])
    why = MOK.card_refusal(r.get("via"), live, mk["head"])
    if why is None: return False                        # the PR could not be read: decide nothing now
    if why:
        code = post_receipt(c, repo, k, "refused", why)
        if one_card(code): refused(st, repo, k, code, "receipt")      # #5695: the refusal still takes effect here
        elif code != 200: return False
        with OQ.in_repo(repo):
            if k in opens.get(repo, ()): OQ.mark_answered(k, MOK.CLOSED_BY_RUNNER)      # never an owner answer: the card goes, the gate stays shut
            if why == MOK.WHY_RELAY: MOK.forget(mk["pr"], mk["head"])
        opens.get(repo, set()).discard(k)
        log(f"merge card {repo}|{k}: answer refused ({why})"); return True
    if asks: return True                                # #5929: the card is gone here already: his question is still no answer to this head
    with OQ.in_repo(repo): MOK.note_answer(mk["pr"], mk["head"], ans, k, via=r.get("via") or "")      # #3935 (#4083 for 'not now'): his answer to this head is kept even if the card was retired before it was pulled: the head is never asked again, a new head is a new card
    if k not in opens.get(repo, ()): return True        # answered another way already: no second record
    res = QW.answer(k, ans, via=r["via"], **({} if repo == R.REPO else {"repo": repo}))
    if res.get("question_back"): asked_back(st, r); return True
    if ans == MOK.OK: st.setdefault("receipts", {})[f"{repo}|{k}"] = {"repo": repo, "key": k, "pr": mk["pr"], "head": mk["head"], "prrepo": mk["prrepo"], "at": time.time()}
    log(f"merge card {repo}|{k}: answer from the console accepted ({ans})"); return True

def receipts(c, st):
    """#2869: each accepted OK tap whose PR is now merged, closed or moved on gets its receipt on the console once ('merged' / 'refused'); still open at the
    same head = still waiting. A receipt the console did not take is retried next tick; one older than a day is dropped. -> failed?"""
    import merge_ok as MOK
    rec, failed = st.setdefault("receipts", {}), False
    for dk, e in list(rec.items()):
        if time.time() - e.get("at", 0) > 86400: rec.pop(dk); continue
        out = MOK.receipt_for(MOK.OK, pr_now(e["prrepo"], e["pr"]), e["head"])
        if not out: continue
        site = None if e.get("old") else c                                # #3733: the old site answers 410 now: a receipt owed to it (a tap from before) is dropped
        if not site or not site.get("push_key"): rec.pop(dk); continue
        code = post_receipt(site, e["repo"], e["key"], *out)
        if code == 200: rec.pop(dk); log(f"merge card {dk}: receipt {out[0]}")
        elif one_card(code): refused(st, e["repo"], e["key"], code, "receipt")      # #5695: tried again until it is a day old
        else: failed = True
    return failed

def tap_hard_stop(key, via, answer=""):
    """#3553 the owner answered this card on his console (page or Claude chat card): tell the Slack bridge, which counts it as the owner's tap of a hard-stop approval
    registered for the card (dot_approve.owner_tap; no registration = dropped, nothing happens). Never raises."""
    try:
        import slack_io; slack_io.queue_as({"op": "approval_owner_tap", "key": key, "via": via, "answer": str(answer or "")[:300]}, "inspector")
    except Exception as e: log(f"owner tap not queued for {key}: {type(e).__name__}")

def pull_site(opens, c, st):
    """console_answers = true: each answered D1 row of a configured repo whose question is still open there -> qwin.answer once
    (on the question's own repo). `opens` = {repo: {open question keys}}. A question already answered another way is no longer open
    (its record exists): no second record. #2869: a merge card goes through merge_card_answer first. -> failed?"""
    rk = c.get("read_key")
    if not rk: log("no read_key in console.json: nothing pulled"); return True
    pk = "pull_ok_old" if c.get("old") else "pull_ok"        # #3419: only answers newer than the last good pull, with a 24 h margin; lite = no merge cards or why texts (not used here)
    since = max(0, int(st[pk] * 1000) - 86_400_000) if st.get(pk) else 0
    code, d = http("GET", c["url"].rstrip("/") + f"/api/console/questions?state=answered&lite=1&since={since}", rk)
    if code != 200: log(f"answers not read (HTTP {code}); retried next tick"); return True
    import merge_ok as MOK
    t_read = time.time()
    done, failed = set(st.get("pulled", [])), False
    for r in d.get("questions", []):
        k, repo = r.get("key"), r.get("repo")
        dk = k if repo == R.REPO else f"{repo}|{k}"       # the main repo keeps its old bare keys in `pulled`
        if repo not in opens or dk in done or not r.get("answer") or asked_id(r) in st.get("asked_back", {}): continue
        mk = (st.get("mok") or {}).get(f"{repo}|{k}")
        if mk:                                            # #2869: a merge card: the owner's console only, the exact head only, and a receipt
            if not merge_card_answer(c, st, r, mk, opens): failed = True
            elif asked_id(r) not in st.get("asked_back", {}): done.add(dk)      # #5929: a card he asked back on still waits for its answer
            continue
        if k not in opens[repo]: continue
        via = r.get("via")
        if via not in MOK.CONSOLE_VIA:                    # #5709: the site writes only these two; any other row is no answer of his: not relayed, the card opens again
            asked_back(st, r); log(f"answer for {repo}|{k} not taken: it did not come from his console (via {str(via)[:20]!r})"); continue
        res = QW.answer(k, r["answer"], via=via, **({} if repo == R.REPO else {"repo": repo}))
        if res.get("question_back"): asked_back(st, r)      # a question back is no answer: it stays open
        else:
            done.add(dk)
            if repo == R.REPO: tap_hard_stop(k, via, r["answer"])      # the words go with it: only a plain yes is a tap
            import owner_round as ORD; ORD.answered(k, time.time())      # #1079: a judgment answer uses up its minutes of the weekly cap
        log(f"answer for {k} pulled from the console (via {via})")
    st["pulled"] = sorted(done)[-500:]
    if not failed: st[pk] = t_read
    return failed

def pull(opens, c, st):
    """The answers of the console's own site (see pull_site). #3733: the old console site (the game site) answers 410 on every console door, so it is not asked at all
    (before, #3730, its answers were relayed too). #5929: then the cards he asked back on are opened again. -> failed?"""
    failed = pull_site(opens, c, st)
    return reopen_asked(opens, c, st) or failed

def pr_now(repo, n):
    """-> (state, headRefOid) of PR n now, None when gh failed (then nothing is closed). Replaced by a fake in tests."""
    rc, out = R.run(["gh", "pr", "view", str(n), "--repo", repo, "--json", "state,headRefOid"], timeout=60)
    try: d = json.loads(out) if rc == 0 else None
    except ValueError: d = None
    return (d.get("state") or "", d.get("headRefOid") or "") if isinstance(d, dict) else None

def remember_cards(st, qs, repo):
    """#2869: st["mok"]["repo|key"] = {pr, head, prrepo} of every open merge card (last 300), so an answer that arrives after the card was closed locally is still refused by head."""
    import merge_ok as MOK
    m = st.setdefault("mok", {})
    for q in qs:
        mk = merge_ref(q.get("text") or "")
        if not mk: continue
        u = MOK.PR_URL_RE.search(q.get("text") or "")
        m[f"{repo}|{q['key']}"] = {"pr": mk[0], "head": mk[1], "prrepo": u[1] if u else repo}
    for dk in list(m)[:-300]: m.pop(dk)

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

def open_rows(c):
    """#3927 -> (rows, failed): the OPEN D1 rows (answered_at null) the console really lists; rows None when there is no read key or the read failed."""
    rk = c.get("read_key")
    if not rk: return None, False
    code, d = http("GET", c["url"].rstrip("/") + "/api/console/questions?state=open&lite=1", rk)
    if code != 200: log(f"open rows not read (HTTP {code}); retried next tick"); return None, True
    return [r for r in d.get("questions", []) if r.get("answered_at") is None], False

def close_gone(opens, c, st, rows=None):
    """#1619: a D1 row still OPEN whose question is no longer open locally (answered another way, PR merged or closed, stale) -> POST question-close
    (push key; not an owner answer). Runs every tick, so the rows that piled up before this existed are cleared once, the first time. -> failed?"""
    if rows is None:
        if not c.get("read_key"): log("no read_key in console.json: nothing closed"); return False      # no way to list D1 rows: not a failure here, unlike pull() which reports it; the log line is the trace
        rows, bad = open_rows(c)
        if bad: return True
    for r in rows:
        repo, k = r.get("repo"), r.get("key")
        if repo not in opens or k in opens[repo] or not k or r.get("answered_at") is not None: continue
        code, _ = http("POST", c["url"].rstrip("/") + "/api/console/question-close", c["push_key"], {"repo": repo, "key": k})
        if one_card(code): refused(st, repo, k, code, "close of the question"); continue
        if code != 200: log(f"question {k} not closed (HTTP {code}); retried next tick"); return True
        log(f"closed {repo}|{k}" + (f" (#{r['issue']})" if r.get("issue") else "") + ": no longer open locally")
    return False

_SHORT_FAIL = re.compile(r"timed out|timeout|deadline exceeded", re.I)
RETRY_S = 40      # #5331: the retry's whole GitHub budget: with the first read's OQ.LONG_S it ends inside the console_tick step limit, so the alarm is still sent

def read_open():
    """#5331 -> (open questions, '') or (None, why). One short GitHub read failure (a timeout) is retried once in the same pass; inside a watchdog tick the
    timeout marked GitHub as down, so that mark is cleared for the retry (a second timeout sets it again). A 'skipped:' answer is no read and is not retried."""
    for first in (True, False):
        OQ.LAST_WHY = ""                                  # never the reason of an older read
        with contextlib.nullcontext() if first else R.ghcache.quick(RETRY_S): qs = OQ.open_list()
        if qs is not None: return qs, ""
        why = " ".join(OQ.LAST_WHY.split())
        if not first or why.startswith("skipped:") or not _SHORT_FAIL.search(why): break
        log(f"question list read timed out, retried once: {why}")
        R.ghcache._TICK.gh_down, R.OUTAGE["until"] = False, 0.0
    return None, why or "no reason given"

def alarm_if_stuck(st, failed, now, why=()):
    """#971: ONE alarm to the orchestrator after SYNC_ALARM_S without a good sync; a good sync re-arms it. #5331: `why` = the projects whose question list was not read, each with its reason."""
    if not failed: st["ok_at"], st["alarmed"] = now, False; return
    st.setdefault("ok_at", now)
    if PD.up_age(st["ok_at"], now, PD.load()) >= SYNC_ALARM_S and not st.get("alarmed"):
        st["alarmed"] = True
        cause = f" [{'; '.join(why)}]" if why else ""
        QW._hc("send", "orchestrator", f"console sync with D1 has failed for {SYNC_ALARM_S // 60}+ min (see the qwin log){cause}: "
               "owner questions are not on the chat card; check ~/.oren/console.json, the Pages secrets and the network", timeout=30)
        log("ALARM: no good sync for 30 min" + cause)

def tick(now=None, answers=None):
    """One watchdog pass. Returns True when something failed (the caller's backoff counts it); never raises."""
    now = time.time() if now is None else now
    c = conf()
    if not c: return False
    st = _load()
    unread = []                                  # #5331: "project: reason" of each question list not read
    try:
        SC.require()                            # #876: no names list, nothing is sent
        failed, opens = False, {}
        lat = later_keys(c, st, now)                         # #4443
        listed, held_cards = [], []                          # #3726: the console's list over every console project
        for project, repo in OQ.console_projects(c).items():      # #977: every console project, each with its own repo's questions
            with OQ.in_repo(repo): qs, why = read_open()
            if qs is None:
                failed = True; unread.append(f"{project}: {why}"); log(f"questions of {project} not read: {why}"); continue
            remember_cards(st, qs, repo)                    # #2869: the head of each merge card, kept after the card closes (a late stale tap is then refused with a receipt)
            try: close_stale_merge_ok(qs, repo)             # #1619: before the push, so a moot merge-OK card is never sent again
            except Exception as e: log(f"merge-OK close failed: {type(e).__name__}: {e}")
            sub = st if repo == R.REPO else st.setdefault("repos", {}).setdefault(repo, {})   # the main repo's state stays where it was
            with OQ.in_repo(repo): dec = declined_set(st)      # #4083; #3935: includes the 'no' / 'not now' answers the runner noted (console, chat)
            failed = push(qs, c, sub, project, now, repo, dec) or failed
            bad = unlisted(qs, dec)
            try: import card_push; card_push.tick([q for q in shown(qs, sub) if q["key"] not in bad], sub, now)       # #3425: a card still open after 10 min is pushed by script, after 30 min one alarm
            except Exception as e: log(f"card push failed: {type(e).__name__}: {e}")
            opens[repo] = {q["key"] for q in qs if not QW.is_note(q) and q["key"] not in bad}
            held_cards += [{**q, "repo": repo} for q in qs if q["key"] in set(sub.get("held", [])) | set(sub.get("refused", [])) and not QW.is_note(q) and q["key"] not in bad]      # #3927: held now (#5695: or refused); still on the console if pushed before
            listed += [{**q, "repo": repo} for q in listed_of(qs, sub, dec) if f"{repo}|{q['key']}" not in lat]      # #4443 later: still mirrored, not counted; #3954: a waiting card is labelled with its own repo
        rows = None
        if not failed:
            rows, rfail = open_rows(c)                        # #3927: the open D1 rows close_gone reads: a card pushed and then held stays open there, so the tile counts it like the console
            if rows is not None:
                d1 = {f"{r.get('repo')}|{r.get('key')}" for r in rows}
                listed += [q for q in held_cards if f"{q['repo']}|{q['key']}" in d1 and f"{q['repo']}|{q['key']}" not in lat]
        if not failed:
            import modcache; st["listed"], st["listed_at"] = modcache.qs_of(listed), now    # #3726: only a complete pass saves the list (the needs-you tile counts it)
        if not failed: failed = close_gone(opens, c, st, rows)       # #1619: D1 never keeps a question that is closed locally
        if (R.CFG.get("console_answers", False) if answers is None else answers) and not failed:
            failed = pull(opens, c, st)
        if not failed and (R.CFG.get("console_answers", False) if answers is None else answers): failed = receipts(c, st)    # #2869
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); failed = True
    try: alarm_if_stuck(st, failed, now, unread)
    except Exception as e: log(f"alarm failed: {type(e).__name__}: {e}")
    _save(st)
    return failed
