"""#1079 owner round: what only the owner can judge (voice, story/text, screen design, the weekly report) is ONE round in the console, one item at a time,
each with a recommendation first, under a weekly time cap (config.toml owner_round_week_min, minutes). Oldest first; the first item that does not fit
stops the round and it and the rest wait for next week. Pure planning: it reads/writes only the minutes counter (RUNS/owner_round.json), never an answer.
Item = {key, kind, text_he, options, recommended, minutes, asked_at}. Kinds are listed in KINDS; everything else (money, secrets...) has its own path."""
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM

KINDS = ("voice", "story", "screen", "weekly-report")
STATE = CM.R.RUNS / "owner_round.json"
DEFAULT_CAP = 30
DEFAULT_MIN = 5

def week_of(now):
    import israel_time
    return israel_time.now_il(now).strftime("%G-%V")      # #1092: no tz database needed

def _st():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def spent(now):
    """Minutes the owner already spent in rounds this (Israel ISO) week."""
    s = _st(); return s.get("min", 0) if s.get("week") == week_of(now) else 0

def record(minutes, now):
    s = _st(); w = week_of(now); _write({"week": w, "min": (s.get("min", 0) if s.get("week") == w else 0) + minutes, "shown": s.get("shown", {})})

def _write(s):
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s), encoding="utf-8")

def note_shown(key, minutes):
    """Remember the minutes of an item that is on the console now (so its answer can be counted)."""
    s = _st(); s.setdefault("shown", {})[key] = minutes; _write(s)

def answered(key, now):
    """The owner answered a shown item: its minutes join this week's count, once. -> minutes counted."""
    s = _st(); m = (s.get("shown") or {}).pop(key, 0); _write(s)
    if m: record(m, now)
    return m

def plan(items, spent_min, cfg=None):
    """-> {round, waiting, no_recommendation, minutes, cap}. round = items that fit in the cap left, oldest first, recommended option first."""
    cfg = CM.R.CFG if cfg is None else cfg
    cap = cfg.get("owner_round_week_min", DEFAULT_CAP)
    mine = sorted((i for i in items if i.get("kind") in KINDS), key=lambda i: i.get("asked_at") or 0)
    no_rec = [i for i in mine if not i.get("recommended")]
    ok = [i for i in mine if i.get("recommended")]
    room, rnd, wait = max(0, cap - spent_min), [], []
    for i in ok:
        m = i.get("minutes") or 0
        if not wait and m <= room - sum(x["minutes"] for x in rnd): rnd.append(dict(i, minutes=m, options=[i["recommended"]] + [o for o in i.get("options", []) if o != i["recommended"]]))
        else: wait.append(i)
    return {"round": rnd, "waiting": wait, "no_recommendation": no_rec, "minutes": sum(x["minutes"] for x in rnd), "cap": cap}

MARK_RE = re.compile(r"<!--\s*round:(" + "|".join(KINDS) + r")(?:\s+min:(\d+))?\s*-->")

def marker(kind, minutes=None):
    """The marker a producer appends to a judgment question (owner_q.py ask --round, file.py question --round). ValueError for an unknown kind."""
    if kind not in KINDS: raise ValueError(f"unknown round kind '{kind}'; one of: {', '.join(KINDS)}")
    return f"<!-- round:{kind}" + (f" min:{int(minutes)}" if minutes is not None else "") + " -->"

def kind_of(q):
    """(kind, minutes) of an open question that asks for a judgment, from its marker `<!-- round:<kind> min:<n> -->` (owner_q keeps it in q["round"], the text is translated); (None, 0) for any other question."""
    m = MARK_RE.search((q.get("round") or "") + (q.get("text") or ""))
    return (m[1], int(m[2]) if m[2] else DEFAULT_MIN) if m else (None, 0)

def collect(qs, payload, project="", repo=None):
    """Open questions -> round items {key, kind, text_he, options, recommended, minutes, asked_at} (a question with no marker is not an item)."""
    out = []
    for q in qs:
        kind, mins = kind_of(q)
        if not kind: continue
        p = payload(q, project, repo)
        out.append({"key": q["key"], "kind": kind, "text_he": p.get("text_he", ""), "options": p.get("options", []), "recommended": p.get("recommended"),
                    "minutes": mins, "asked_at": p.get("asked_at") or 0})
    return out

def held(qs, payload, now, project="", repo=None, cfg=None):
    """Keys of round questions that must NOT be on the console now: everything but the one current item (one at a time, within the weekly cap).
    A marked question with no recommendation is not held (it is a normal question)."""
    items = collect(qs, payload, project, repo)
    cur = next_item(plan(items, spent(now), cfg))
    return {i["key"] for i in items if i.get("recommended") and (cur is None or i["key"] != cur["key"])}

def next_item(p):
    """One item at a time: the first of the round, or None."""
    return p["round"][0] if p.get("round") else None
