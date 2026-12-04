#!/usr/bin/env python3
"""#1084 the ONE weekly owner page in the console (tab 'שבועי'): four short sections, built by a plain script (no model, no GitHub write):
  1. system health   = the #1068 card (.runs/health/card.json): the word, 'N מתוך M', the red list with its state
  2. game health     = the #1069 weekly page (HOME/game_health/page.json): the word and the red checks, as check ids + Hebrew labels, never a number
  3. play report     = a LINK to the owner's private report pages (they open only with his key); the numbers are never copied here
  4. fixed by itself = the self-fixes of the last 7 days (.runs/health/act.json and HOME/game_health/act.json): per check how many times
It is pushed like the other cards: through console_state.post (the one writer), project `weekly`, push key (the Worker keeps only these fields and shows them only with the read key).
Privacy (#786): reads only finished, play-free products (colours, check ids, area-free Hebrew labels, counts of self-fixes); text copied from a file is cut to a
closed shape (`ident` / `text`), so a number or a sentence from play cannot ride along. Plain script, no gh call.
Run: python3 tools/runner/owner_weekly.py   (builds and prints the page; pushes nothing)"""
import hashlib, json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT

DAY = 86400
PUSH_EVERY_S = 600            # pushed when it changed, and at least this often ('ישן' after 30 min = the PC is off)
MAX_BYTES = 10240             # the console state API refuses more
MAX_ROWS = 12
SITE = "https://oren-game.pages.dev"
PLAY_LINKS = (("דוח המשחק השבועי", "/api/log/health"), ("סיכום המשחק", "/api/log/digest?days=7"))   # the owner key opens them; nothing is read from them here
WORD_OK, WORD_BAD, WORD_NONE = "הכל תקין", "יש בעיות", "אין נתונים"
IDENT = re.compile(r"^[A-Z][0-9]{1,2}$")                       # a check / metric id: G1, K3, E5
TEXT_BAD = re.compile(r"\d")                                   # a label never carries a digit (a number from play cannot ride along)

def log(m):
    try: import console_mirror as CM; CM.log("owner_weekly: " + m)
    except Exception: pass

def ident(x): return x if isinstance(x, str) and IDENT.fullmatch(x) else None
def text(x, n=60, digits=False):
    """A short label, or ''. Labels that come from the game page (digits=False) carry no digit, so a number from play cannot ride along;
    the system card's labels are fixed names of the health metrics (digits=True, e.g. 'p50')."""
    x = " ".join(str(x).split()) if isinstance(x, str) else ""
    return x if 0 < len(x) <= n and (digits or not TEXT_BAD.search(x)) else ""
def week_of(now): return IT.now_il(now).strftime("%G-W%V")
def _json(p):
    try: d = json.loads(Path(p).read_text(encoding="utf-8")); return d if isinstance(d, dict) else None
    except (OSError, ValueError): return None

# ---------- the four sections (pure) ----------
def system_section(card):
    """The #1068 card -> {word, overall, counts, reds:[{id, label, state}], more}; None without a card."""
    if not isinstance(card, dict) or card.get("overall") not in ("g", "y", "r", "n"): return None
    reds = [{"id": ident(r.get("id")), "label": text(r.get("label"), 80, True), "state": text(r.get("state"), 30)} for r in (card.get("reds") or []) if isinstance(r, dict) and ident(r.get("id"))]
    word = {"g": WORD_OK, "y": WORD_BAD, "r": WORD_BAD}.get(card["overall"], WORD_NONE)
    return {"word": word, "overall": card["overall"], "counts": text_counts(card.get("counts")),
            "reds": reds[:MAX_ROWS], "more": max(0, len(reds) - MAX_ROWS) + (card.get("more_reds") if isinstance(card.get("more_reds"), int) else 0)}

def text_counts(x):
    """'8 מתוך 12 תקינים' only (the one place a digit is allowed: the system card's own count, no play in it)."""
    m = re.fullmatch(r"(\d{1,3}) מתוך (\d{1,3}) תקינים", str(x or "").strip())
    return m.group(0) if m else ""

def game_section(page):
    """The #1069 page -> {word, overall, reds:[{id, label}], yellow}; the colours and the check ids only (notes with numbers are never copied)."""
    if not isinstance(page, dict) or page.get("overall") not in ("g", "y", "r"): return None
    labels = page_labels(page)
    reds, seen = [], set()
    for r in page.get("red") or []:
        i = ident(r.get("id")) if isinstance(r, dict) else None
        if i and i not in seen: seen.add(i); reds.append({"id": i, "label": labels.get(i, "")})
    yellow = sum(1 for sec in page.get("sections") or [] if isinstance(sec, dict) for row in sec.get("rows") or [] if isinstance(row, dict) and row.get("c") == "y")
    return {"word": WORD_OK if page["overall"] == "g" else WORD_BAD, "overall": page["overall"], "reds": reds[:MAX_ROWS], "yellow": min(yellow, 99)}

def play_section(site=SITE):
    return {"links": [{"label": l, "url": site.rstrip("/") + p} for l, p in PLAY_LINKS]}

def fixed_section(sys_act, game_act, now, sys_labels=None, game_labels=None, days=7):
    """act.json `fixed` rows ({id, ts, action}) of the two ladders in the last `days` days -> {days, count, items:[{src, id, label, n}]}, most fixes first.
    The two id lists overlap (G1, C1 ...), so every item says its source (`system` / `game`) and takes its label from that source only."""
    n, lab = {}, {}
    for src, act, labels in (("system", sys_act, sys_labels or {}), ("game", game_act, game_labels or {})):
        for f in (act or {}).get("fixed") or []:
            i = ident(f.get("id")) if isinstance(f, dict) else None
            if not i or not isinstance(f.get("ts"), (int, float)) or now - f["ts"] >= days * DAY: continue
            n[(src, i)] = n.get((src, i), 0) + 1; lab[(src, i)] = labels.get(i, "")
    items = [{"src": k[0], "id": k[1], "label": lab[k], "n": c} for k, c in sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"days": days, "count": sum(n.values()), "items": items[:MAX_ROWS]}

def page_labels(page):
    lab = {}
    for sec in (page or {}).get("sections") or []:
        for row in (sec.get("rows") or []) if isinstance(sec, dict) else []:
            if isinstance(row, dict) and ident(row.get("id")) and text(row.get("label")): lab.setdefault(row["id"], text(row["label"]))
    return lab

def build(card, page, sys_act, game_act, now, site=SITE, labels=None):
    """-> the weekly page. `card` / `page` None = that source has no data (the section says so, nothing is invented). `labels` = the system metrics' names (health.SPECS)."""
    sl = dict(labels or {})
    for r in (card or {}).get("reds") or []:
        if isinstance(r, dict) and ident(r.get("id")): sl.setdefault(r["id"], text(r.get("label"), 80, True))
    return {"v": 1, "week": week_of(now), "system": system_section(card), "game": game_section(page), "play": play_section(site),
            "fixed": fixed_section(sys_act, game_act, now, {k: text(v, 80, True) for k, v in sl.items()}, page_labels(page))}

# ---------- files + push ----------
def read_inputs(runs=None, home=None):
    """-> (card, page, system act, game act, labels) from the private/local files; a missing or broken file = None."""
    import health as H
    runs = Path(runs or os.environ.get("RUNNER_RUNS") or HERE.parent.parent / ".runs")
    home = Path(home or os.environ.get("OREN_HOME") or Path.home() / ".oren")
    g = home / "game_health"
    return (_json(runs / "health" / "card.json"), _json(g / "page.json"), _json(runs / "health" / "act.json"), _json(g / "act.json"),
            {k: (v or {}).get("label", "") for k, v in H.SPECS.items()})

def payload(page, repo="weekly/weekly"):
    """-> the body of the console push; lists are cut until it fits MAX_BYTES."""
    s = json.loads(json.dumps(page, ensure_ascii=False))
    while len(json.dumps(s, ensure_ascii=False).encode("utf-8")) > MAX_BYTES and (s["fixed"]["items"] or (s["system"] or {}).get("reds")):
        if s["fixed"]["items"]: s["fixed"]["items"] = s["fixed"]["items"][:-1]
        else: s["system"]["reds"] = s["system"]["reds"][:-1]
    return {"project": "weekly", "repo": repo, "state": s}

def tick(now=None, conf=None, http=None, st=None, enabled=None, repo=None, inputs=None):
    """The watchdog step: build, push when changed (and at least every PUSH_EVERY_S). -> 'off' | 'no console' | 'same' | 'pushed' | 'failed' | 'no data'. Never raises."""
    now = time.time() if now is None else now
    try:
        if enabled is None:
            try: import runner as R; enabled = bool(R.CFG.get("owner_weekly_push", True))
            except Exception: enabled = True
        if not enabled: return "off"
        if conf is None:
            import console_mirror as CM; conf = CM.conf()
        if not conf or not conf.get("url") or not conf.get("push_key"): return "no console"
        card, page, sa, ga, labels = inputs if inputs is not None else read_inputs()
        if card is None and page is None: return "no data"          # nothing to show yet: no empty-looking page
        if repo is None:
            try: import runner as R; repo = R.REPO
            except Exception: repo = ""
        body = payload(build(card, page, sa, ga, now, labels=labels), repo if re.fullmatch(r"[\w.-]+/[\w.-]+", repo or "") else "weekly/weekly")
        digest = hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        st = st if st is not None else {}
        if digest == st.get("digest") and now - st.get("at", 0) < PUSH_EVERY_S: return "same"
        if http is None: import console_mirror as CM; http = CM.http
        import console_state as CS
        code, _ = CS.post(conf, body, http)
        if code != 200: log(f"push failed (HTTP {code}); retried next tick"); return "failed"
        st["digest"], st["at"] = digest, now
        return "pushed"
    except Exception as e:
        log(f"tick failed: {type(e).__name__}"); return "failed"

if __name__ == "__main__":
    c, p, sa, ga, lab = read_inputs()
    print(json.dumps(build(c, p, sa, ga, time.time(), labels=lab), ensure_ascii=False, indent=1))
