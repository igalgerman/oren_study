"""#3954: what the redesigned console shows and no other push carries, pushed as console_state project `day` (a plain script, no model, local files only):
the last 24 hours one by one (workers against the suggested number, and the events of each hour), why more or fewer workers run, who handles a failing health row,
"do now" against "later" for the to-do steps, the reasons and rows of the work parts, the sub-project rows (mission.py), the API credit and the week's pace.
The rules are the panel's (tools/herdr/factory-board/board_day.py): one day, one meaning on both. A value nothing records stays None / '' and the page says 'לא ידוע'."""
import hashlib, json, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import board as B
import board_day as BD
import console_mirror as CM
import console_state as CS
import factory_journal as J
import scrub as SC

PROJECT = "day"
PUSH_EVERY_S, MIN_GAP_S = 600, 300       # like the journal: a change at most every 5 minutes, and at least every 10
MAX_BYTES = 49152                        # the console API accepts this much for project `day` (CON_DAY_MAX in console_part.js)
HOURS = 24
DONE_PER_HOUR, PART_ROWS, AREA_ITEMS, TODOS_MAX = 8, 7, 4, 40
TODAY_MAX = 40
ALL = 10 ** 6

def log(m): CM.log("day: " + m)
def _cut(t, n): return CS.cut(" ".join(str(t or "").split()), n)
def _text(t, n): return _cut(SC.scrub(BD._clean(t, n)), n)
def _num(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None
def _midnight(now): return BD._midnight(now)

# ---------- the project of a row (#3734) ----------
class Projects:
    """The console's switcher follows the day too: a row says its project by the board's own rules (the registry names); '' without a registry."""
    def __init__(self, gh):
        try: self.reg = B._registry()
        except Exception: self.reg = None
        self.names = B._project_names(self.reg) if self.reg else []
        self.by = B._by_number(gh) if gh else {}
        self.prs = {p.get("number"): p for p in (gh or {}).get("prs") or [] if isinstance(p, dict)}
    def issue(self, n):
        if not self.names: return ""
        return B._side(self.reg, B._names(self.by[n])) if n in self.by else self.names[0]
    def pr(self, n):
        if not self.names: return ""
        return B._pr_project(self.prs[n], self.by, self.reg) if n in self.prs else self.names[0]
    def game(self):
        return (B._game_project(self.reg) if self.reg else None) or (self.names[0] if self.names else "")

def _count(rows):
    out = {}
    for r in rows:
        if r.get("p"): out[r["p"]] = out.get(r["p"], 0) + 1
    return out

# ---------- the last 24 hours ----------
def _sample(e):
    d = e.get("detail") or {}
    return {"ts": e["ts"], "w": BD._int(d.get("workers")), "a": BD._int(d.get("allowed")), "r": BD._int(d.get("can_start")), "why": str(d.get("why") or "")}

def _problem(samples, sub, start, end, off):
    """One problem of an hour: since = its first sample in the hour, till = the first good sample after the last bad one (None = it held to the hour's end, or still holds)."""
    bad = (lambda s: BD.short(s)) if sub == "lack" else (lambda s: s["w"] is None)
    hit = [s for s in samples if bad(s)]
    since = hit[0]["ts"] if hit else start
    last = hit[-1]["ts"] if hit else start
    till = next((s["ts"] for s in samples if s["ts"] > last and not bad(s)), None)
    return {"since": int(since), "till": None if till is None else int(till), "off": any(a < end and b > start for a, b in off)}

def _game(p): return any(str(f.get("path") or "").startswith("oren2/") and "/tests/" not in f["path"] for f in p.get("files") or [] if isinstance(f, dict))      # game-tree-ok: matches a path in a PR's file list (GitHub cache); nothing is read from the game tree

def _deploys(gh):
    """[(time, sha)] of the successful deploys, oldest first."""
    out = []
    for commits in ((gh or {}).get("deploys") or {}).values():
        for c in commits or []:
            x = ((c or {}).get("ctx") or {}).get("deploy") or {}
            t = BD._iso(x.get("at"))
            if str(x.get("state") or "").upper() == "SUCCESS" and t is not None: out.append((t, str(c.get("oid") or "")[:7]))
    return sorted(out)

def merged_rows(merged, events, gh, proj=None):
    """The merges of the board's own done-today count (board.build(cap=...)["merged_list"]: (PR key, time)) -> [(time, {n, pr, g, t})], oldest first.
    n = the issue the PR closes, else the PR number (pr True); g = the game repo (only when its PR is in the cache)."""
    titles = {i["number"]: str(i.get("title") or "") for k in ("closed", "open") for i in (gh or {}).get(k) or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    prs = {p.get("number"): p for p in (gh or {}).get("prs") or [] if isinstance(p, dict)}
    prs.update({("game", p.get("number")): p for p in ((gh or {}).get("game") or {}).get("prs") or [] if isinstance(p, dict)})
    task = {BD._int((e.get("detail") or {}).get("pr")): BD._int(e.get("task")) for e in events or [] if e.get("event") == "pr_merged"}
    out = []
    for key, t in merged:
        p = prs.get(key) or {}
        game = isinstance(key, (tuple, list))
        pr = key[1] if game else key
        ref = next((BD._int(x.get("number")) for x in p.get("closingIssuesReferences") or [] if isinstance(x, dict)), None) or (None if game else task.get(pr))
        title = ("" if game else titles.get(ref) or "") or str(p.get("title") or "")
        side = "" if proj is None else proj.game() if game else proj.pr(pr)
        out.append((t, {"n": ref or pr, "pr": not ref, "g": game, "t": _text(title, 70), "p": side}))
    return sorted(out, key=lambda x: x[0])

def hours(events, gh, texts, todos, now, open_keys=frozenset(), off=(), merged=None, proj=None):
    """-> (hours newest first, below today, summary of today). events = the journal of the last 24 h; None (no journal) -> (None, None, None)."""
    if events is None: return None, None, None
    cur = now - now % 3600                                                               # whole-hour offsets only (Israel is UTC+2 / +3)
    starts = [int(cur - 3600 * (HOURS - 1 - i)) for i in range(HOURS)]
    first = starts[0]
    titles = {i["number"]: str(i.get("title") or "") for k in ("closed", "open") for i in (gh or {}).get(k) or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    prs = {p.get("number"): p for p in (gh or {}).get("prs") or [] if isinstance(p, dict)}
    by = {}
    add = lambda t, ev: by.setdefault(int((t - first) // 3600), []).append((t, ev)) if first <= t <= now else None
    seen = set()
    for e in events:
        d, t, ev = e.get("detail") or {}, e["ts"], e.get("event")
        if ev == "pr_merged" and merged is None:
            n, pr = BD._int(e.get("task")), BD._int(d.get("pr"))
            if not (n or pr) or (n or pr) in seen: continue
            seen.add(n or pr)
            title = titles.get(n) or str((prs.get(pr) or {}).get("title") or "")
            add(t, {"k": "done", "n": n or pr, "pr": not n, "t": _text(title, 70), "p": "" if proj is None else proj.issue(n) if n else proj.pr(pr)})
        elif ev == "owner_answer" and d.get("key") or ev == "owner_question" and d.get("key") in open_keys:   # "waiting for you" = still open
            add(t, {"k": "ans" if ev == "owner_answer" else "wait", "src": "q", "key": _cut(d["key"], 80), "t": _text(texts.get(d["key"]) or "", 120)})
    for r in todos or []:
        if isinstance(r, dict) and _num(r.get("at")) and r.get("key"): add(r["at"], {"k": "wait", "src": "todo", "key": _cut(r["key"], 120), "t": _text(r.get("title") or "", 120)})
    for t, row in merged or []: add(t, {"k": "done", **row})
    deploys = _deploys(gh)
    for p in prs.values():
        at = BD._iso(p.get("mergedAt"))
        if at is None or at < first - 3600 or not _game(p): continue
        live = next(((t, sha) for t, sha in deploys if t >= at), None)
        if live: add(live[0], {"k": "live", "t": _text(p.get("title"), 80), "sha": live[1], "url": _cut(p.get("url"), 120), "p": "" if proj is None else proj.game()})
    samples = [_sample(e) for e in events if e.get("event") == "sample"]
    midnight = _midnight(now)
    out, below = [], {"min": 0, "hours": 0}
    total = {"done": 0, "live": 0, "prob": 0, "open": 0, "ans": 0, "wait": 0}
    for i, h0 in enumerate(starts):
        end = min(h0 + 3600, now)
        ss = [s for s in samples if h0 <= s["ts"] < h0 + 3600]
        w = BD.hour_workers(ss, h0, end)
        why = lambda sub: next((s["why"] for s in reversed(ss) if s["why"] and (BD.short(s) if sub == "lack" else s["w"] is None)), "")
        probs = []
        if w["below_min"]:
            probs.append({"k": "prob", "s": "lack", "n": max(1, (w["sug"] or 0) - (w["run"] or 0)), "min": w["below_min"], "why": _cut(why("lack"), 20), **_problem(ss, "lack", h0, end, off)})
        if w["gap_min"] >= BD.GAP_MIN:
            probs.append({"k": "prob", "s": "gap", "n": 0, "min": w["gap_min"], "why": _cut(why("gap"), 20), **_problem(ss, "gap", h0, end, off)})
        evs = [e for _, e in sorted(by.get(i, []), key=lambda x: x[0])]
        done = [e for e in evs if e["k"] == "done"]
        rest = probs + [e for e in evs if e["k"] != "done"][:10]
        if done:
            rest.append({"k": "done", "items": [{"n": e["n"], "pr": e["pr"], "t": e["t"], **({"g": True} if e.get("g") else {}), **({"p": e["p"]} if e.get("p") else {})} for e in done[::-1][:DONE_PER_HOUR]],
                         "more": max(0, len(done) - DONE_PER_HOUR), "by": _count(done)})
        out.append({"t": h0, "run": w["run"], "sug": w["sug"], "below": w["below_min"], "gap": w["gap_min"], "ev": rest})
        if h0 >= midnight:
            if w["below_min"]: below["min"] += w["below_min"]; below["hours"] += 1
            total["done"] += len(done)
            for k in ("live", "ans", "wait"): total[k] += sum(1 for e in evs if e["k"] == k)
            total["prob"] += len(probs)
    last = out[-1]
    total["open"] = sum(1 for e in last["ev"] if e["k"] == "prob" and e["till"] is None)
    return out[::-1], below, total

# ---------- the workers now ----------
def workers(events, b, now):
    plan = b.get("plan") or {}
    w = BD.workers(events or [], b, B._rule_he(plan.get("rule")) if plan else "אין שורת מווסת", now)
    last = next((_sample(e) for e in reversed(events or []) if e.get("event") == "sample"), None)
    why = str(b.get("why_no_more") or "")
    return {**{k: w[k] for k in ("running", "allowed", "under", "over", "why_over", "why_suggested", "missing_since")},
            "why": _cut(SC.scrub(re.sub(r"^(אין עוד|למה אין עוד):\s*", "", why)), 200), "code": _cut(last["why"] if last and BD.short(last) else "", 20),
            "back": _num(plan.get("zero_until"))}

def run_since(events, running):
    """{issue: when its running worker started} from the journal; an issue with no start event has none (its minutes are unknown)."""
    want = {r.get("n") for r in running or [] if isinstance(r, dict)}
    out = {}
    for e in events or []:
        if e.get("event") in ("worker_up", "work_started") and e.get("task") in want: out[str(e["task"])] = int(e["ts"])
    return out

# ---------- health, to-do steps, work parts, sub-projects, credit, week ----------
def health(b, runs, now):
    who = BD.health_who(b, runs, now)
    out = {}
    for r in b.get("health") or []:
        if not isinstance(r, dict) or r.get("key") not in who: continue
        m = re.search(r"משימת תיקון #(\d+)", str(r.get("text") or ""))
        out[r["key"]] = {"who": _cut(who[r["key"]]["who"], 60), "issue": int(m[1]) if m else None}
    return out

def steps(todos, gh, repo_url, now):
    """{to-do key: {later, dep, merge, waits}}: later = the step's issue is blocked by an open issue (board_day.steps); merge = that blocker has an open PR."""
    out = {}
    with_pr = {B._issue_of(p) for p in (gh or {}).get("prs") or [] if isinstance(p, dict) and str(p.get("state", "")).upper() == "OPEN"}
    for t in (todos or [])[:TODOS_MAX]:
        if not isinstance(t, dict) or not t.get("key"): continue
        r = BD.steps([t], gh, repo_url, now)
        if r is None: continue
        o = (r["later"] or r["do"] or [None])[0]
        if o is None: continue
        dep = o.get("dep") or ""
        m = re.search(r"#(\d+)$", dep)
        out[_cut(t["key"], 120)] = {"later": bool(r["later"]), "dep": _cut(SC.scrub(dep), 90), "merge": bool(m and int(m[1]) in with_pr), "waits": _cut(SC.scrub(o.get("waits") or ""), 120)}
    return out

def reason(why):
    """The group a row's own reason belongs to (the work screen's chips): the words that name one issue or one batch are taken out."""
    w = str(why or "")
    fixed = {"סוכן עובד עליה": "עובד רץ עליהן עכשיו", "מוכנה, מחכה לנתיב פנוי": "מוכנות, מחכות לעובד פנוי", "מחכה להחלטה שלך": "מחכות להחלטה שלך",
             "ה-PR שלה מחכה לאישור מיזוג שלך": "מחכות לאישור המיזוג שלך", "מסומנת חסומה, בלי חוסם פתוח ששמו ידוע": "מסומנות חסומות, בלי חוסם ידוע",
             "נדחתה בכוונה (later)": "סומנו לאחר כך", "מעוכבת: מכסת הליבה מלאה": "מעל מגבלת העבודה על הליבה", "מוכנה, אבל כלל מעכב אותה כרגע": "מוכנות, אבל כלל מעכב אותן כרגע",
             "הריצה שלה נגמרה, מחכה למיזוג": "הריצה הסתיימה, מחכות למיזוג", "עוד לא מוכנה (צריכה מיון או מידע)": "עוד לא מוינו"}
    if w in fixed: return fixed[w]
    if w.startswith("חלק מאצווה"): return "חלק מקבוצת משימות"
    if w.startswith("מחכה ל-"): return "מחכות למשימה אחרת"
    return w or "אין סיבה רשומה"

def parts(work):
    """The five work parts with their reason groups and first rows, from the FULL breakdown (every item)."""
    ps = (work or {}).get("parts")
    if not ps: return None
    out = {}
    for k, p in ps.items():
        cnt = {}
        for x in p["items"]: cnt[reason(x["why"])] = cnt.get(reason(x["why"]), 0) + 1
        rows = sorted(p["items"], key=lambda x: (x.get("p") or "P9") if str(x.get("p") or "").startswith("P") else "P9")   # by priority; the number order stays inside one
        out[k] = {"n": p["n"], "reasons": [{"w": _cut(SC.scrub(w), 90), "n": n} for w, n in sorted(cnt.items(), key=lambda c: (-c[1], c[0]))[:8]],
                  "rows": [{"n": x["n"], "t": _text(x["title"], 70), "w": _text(x["why"], 90), "p": _cut(x.get("p") or "-", 4)} for x in rows[:PART_ROWS]]}
    return out

def top_priority(work):
    items = ((work or {}).get("parts") or {}).get("can_start", {}).get("items")
    return None if items is None else sum(1 for x in items if x.get("p") in ("P0", "P1"))

def areas(b, ledger, full, running, since, now, gh=None, proj=None):
    """The sub-project rows of all, and the same rows for each project of the switcher (by_project): counted by mission.area_rows over that project's issues only."""
    a = b.get("areas")
    if not a: return None
    out = _area_block(a, ledger, full, running, since, now)
    if isinstance((gh or {}).get("open"), list): out["ns"] = tagged(gh["open"])
    if proj is None or not proj.names or not ledger or not isinstance((gh or {}).get("open"), list): return out
    import mission
    known = mission.areas()
    part_of = {x["n"]: k for k, p in ((full or {}).get("parts") or {}).items() for x in p["items"]}
    goals = {r["key"]: r.get("goal") for r in a["rows"]}
    out["by_project"] = {}
    for name in proj.names:
        mine = {**ledger, "closed": {n: v for n, v in (ledger.get("closed") or {}).items() if proj.issue(int(n)) == name}}
        open_ = [i for i in gh["open"] if isinstance(i, dict) and proj.issue(i.get("number")) == name]
        block = mission.area_rows({**gh, "open": open_}, part_of, mine, now, known, goals)
        out["by_project"][name] = _area_block(block, mine, full, running, since, now)
    return out

def tagged(open_):
    """{tag: [open issue numbers]}: the page puts each card that waits for the owner under its issue's row."""
    import mission
    known, out = mission.areas(), {}
    for i in open_:
        if isinstance(i, dict) and isinstance(i.get("number"), int): out.setdefault(mission.area_of(i.get("labels"), known) or mission.UNTAGGED, []).append(i["number"])
    return out

def _area_block(a, ledger, full, running, since, now):
    """One table: the counts, done since midnight, and the first items with what each waits for."""
    why = {x["n"]: x["why"] for p in ((full or {}).get("parts") or {}).values() for x in p["items"]}
    step = {r.get("n"): str(r.get("state") or "") for r in running or [] if isinstance(r, dict)}
    midnight = _midnight(now)
    today = {}
    for t, key in ((ledger or {}).get("closed") or {}).values():
        if midnight <= t <= now: today[key or "none"] = today.get(key or "none", 0) + 1
    rows = []
    for r in a["rows"]:
        items = []
        for x in r["items"]:
            part = x.get("part")
            if part not in ("working", "waits_for_you", "blocked"): continue
            if part == "working":
                n = x["n"]
                nt = ("בונה" if step.get(n) == "running" else "בתהליך") + (f", {max(0, int((now - since[str(n)]) // 60))} דק׳" if str(n) in since else "")
            else: nt = why.get(x["n"]) or ""
            items.append({"n": x["n"], "t": _text(x["title"], 70), "part": part, "nt": _text(nt, 90)})
            if len(items) >= AREA_ITEMS: break
        rows.append({"key": _cut(r["key"], 30), "name": _cut(r["name"], 40), "open": r["open"], "working": r["working"], "waits": r["waits"], "blocked": r["blocked"],
                     "today": today.get(r["key"], 0), "d7": r["done_7d"], "goal": r.get("goal"), "items": items})
    return {"rows": rows, "partial": bool(a.get("partial"))}

def credit(b):
    c = b.get("credit")
    if not isinstance(c, dict): return None
    p = c.get("pace") or {}
    last = c.get("last") or {}
    return {"left": _num(p.get("left") if p else c.get("balance")), "spent_24h": _num(p.get("per_day") if p else c.get("spent_24h")), "need": _num(p.get("need_per_day")),
            "runs_out": _num(p.get("runs_out_days")), "unused": _num(p.get("unused")), "renews": _cut(c.get("next_grant") or p.get("ends") or "", 10),
            "lane": _cut(c.get("lane") or "", 30), "today_n": int(_num(c.get("today_ok")) or 0) + int(_num(c.get("today_unread")) or 0), "today_usd": _num(c.get("today_usd")),
            "last_ok": None if not last else last.get("status") in ("ok", "credit"), "last_at": _cut(last.get("at_local") or "", 5)}

def week(b, runs):
    g = BD._raw(runs, "governor.json")
    t = next((x for x in b.get("tiles") or [] if x.get("key") == "week"), None)
    pct = None if not t or t.get("unknown") else _num(t.get("value"))
    return {"pct": pct, "projected": _num((b.get("plan") or {}).get("projected")), "reset": _num(g.get("week_reset"))}

# ---------- the whole state ----------
def build(runs, now, b, gh, todos=None, ledger=None):
    """-> the state dict pushed as project `day`. b = board.build(..., cap=ALL); gh = the gh cache; todos = owner_todo's open snapshot rows (None = unknown)."""
    def part(name, fn):
        try: return fn()
        except Exception as e: log(f"{name}: {type(e).__name__}: {e}"); return None
    events = BD._events(runs, int(now - now % 3600) - 3600 * (HOURS - 1), now)
    gh = B._hebrew_titles(gh)                                                          # #3954: an issue's / PR's own Hebrew title line, as on the panel
    texts = {k: str((v or {}).get("text") or "") for k, v in (BD._raw(runs, "owner_q.json").get("texts") or {}).items() if isinstance(v, dict)}
    open_keys = {q.get("key") for q in b.get("owner_qs") or [] if isinstance(q, dict) and q.get("key")}
    off = part("pc_off", lambda: [(a, z) for a, z in __import__("pc_down").load(runs)]) or []
    proj = part("projects", lambda: Projects(gh))
    merged = part("merged", lambda: None if b.get("merged_list") is None else merged_rows(b["merged_list"], events, gh, proj))
    hs = part("hours", lambda: hours(events, gh, texts, todos, now, open_keys, off, merged, proj)) or (None, None, None)
    full = b.get("work")
    midnight = BD._midnight(now)
    done = None if merged is None else [{**row, "at": int(t)} for t, row in reversed(merged) if midnight <= t <= now]
    since = part("run_since", lambda: run_since(events, b.get("running"))) or {}
    return {"v": 1, "at": int(now), "repo_url": _cut(b.get("repo_url"), 120), "site": part("site", lambda: __import__("live_check").LIVE_URL), "hours": hs[0], "below": hs[1], "sum": hs[2],
            "workers": part("workers", lambda: workers(events, b, now)), "since": since,
            "today": None if done is None else {"rows": done[:TODAY_MAX], "more": max(0, len(done) - TODAY_MAX), "by": _count(done)},
            "game_url": part("game_url", lambda: game_url(gh)),
            "health": part("health", lambda: health(b, runs, now)) or {}, "todo": part("todo", lambda: steps(todos, gh, b.get("repo_url"), now)),
            "parts": part("parts", lambda: parts(full)), "p1": part("p1", lambda: top_priority(full)),
            "areas": part("areas", lambda: areas(b, ledger, full, b.get("running"), since, now, gh, proj)), "credit": part("credit", lambda: credit(b)), "week": part("week", lambda: week(b, runs))}

def game_url(gh):
    u = next((str(p.get("url") or "") for p in ((gh or {}).get("game") or {}).get("prs") or [] if isinstance(p, dict) and "/pull/" in str(p.get("url") or "")), "")
    return _cut(u.rsplit("/pull/", 1)[0], 120)

def _size(s): return len(json.dumps(s, ensure_ascii=False).encode("utf-8"))

def payload(repo, state):
    """-> {"project", "repo", "state"}, cut to MAX_BYTES: the sub-project items go first, then the part rows, then the done titles of the older hours."""
    s = json.loads(json.dumps(state))
    def cuts():
        for block in ((s.get("areas") or {}).get("by_project") or {}).values():          # the per-project copies lose their items first
            for r in block.get("rows") or []:
                while r["items"]: yield lambda r=r: r["items"].pop()
        for r in ((s.get("areas") or {}).get("rows") or []):
            while r["items"]: yield lambda r=r: r["items"].pop()
        t = s.get("today") or {}
        while len(t.get("rows") or []) > 10: yield lambda: (t["rows"].pop(), t.update(more=t["more"] + 1))
        for p in (s.get("parts") or {}).values():
            while len(p["rows"]) > 2: yield lambda p=p: p["rows"].pop()
        for h in reversed(s.get("hours") or []):                                        # newest first: the oldest hours are cut first
            for e in h["ev"]:
                while e["k"] == "done" and len(e["items"]) > 2: yield lambda e=e: (e["items"].pop(), e.update(more=e["more"] + 1))
        for p in (s.get("parts") or {}).values():
            while p["rows"]: yield lambda p=p: p["rows"].pop()
        for h in reversed(s.get("hours") or []):
            while h["ev"]: yield lambda h=h: h["ev"].pop()
    g = cuts()
    while _size(s) > MAX_BYTES:
        step = next(g, None)
        if step is None: break
        step()
    return {"project": PROJECT, "repo": repo, "state": s}

# ---------- the watchdog tick ----------
def snapshot(runs, now, alive=None):
    """-> (board with every work item, the done ledger) from the local files at `runs`."""
    try: prev = json.loads((Path(runs) / B.DONE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError): prev = None
    b = B.build(runs, now, alive, prev_done=prev, cap=ALL)
    return b, b.pop("area_done", None)

def _load(runs):
    try: return json.loads((Path(runs) / "console_day.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(runs, st):
    try: Path(runs).mkdir(parents=True, exist_ok=True); (Path(runs) / "console_day.json").write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def tick(now=None, c=None, http=None, runs=None, snap=None, repo=None, todos=None):
    """One watchdog pass (local files only). -> True when the push failed. Never raises, never calls a model."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    try:
        import runner as R
        runs = Path(runs or R.RUNS)
        st = _load(runs)
        since = now - st.get("at", 0)
        if since < MIN_GAP_S: return False                                             # nothing is built between two allowed pushes
        SC.require()                                                                   # #876: no names list, nothing leaves
        b, ledger = snapshot(runs, now, R.pid_alive) if snap is None else snap(runs, now)
        gh = B._src(runs, "gh_cache.json", now, max_age=B.LOOP_STALE_S)
        if todos is None:
            import owner_todo
            todos = owner_todo.open_snapshot(now)
        if repo is None:
            import ghcache; repo = ghcache.REPO
        body = payload(repo, build(runs, now, b, gh, todos, ledger))
        dg = hashlib.sha1(json.dumps({k: v for k, v in body["state"].items() if k != "at"}, sort_keys=True).encode()).hexdigest()
        if dg == st.get("digest") and since < PUSH_EVERY_S: return False
        code, _ = CS.post(c, body, http)
        if code != 200: log(f"not pushed (HTTP {code}); retried next tick"); return True
        _save(runs, {"digest": dg, "at": now, "bytes": _size(body["state"])})
        return False
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    import runner as R
    now = time.time()
    b, ledger = snapshot(R.RUNS, now, R.pid_alive)
    import owner_todo
    print(json.dumps(payload("-", build(R.RUNS, now, b, B._src(R.RUNS, "gh_cache.json", now, max_age=B.LOOP_STALE_S), owner_todo.open_snapshot(now), ledger))["state"], ensure_ascii=False))
