"""#948: the numbers the inspector's status line shows, written to .runs/inspector_mod.json by the watchdog from caches.
The mod only reads this file (never gh/GraphQL, #911)."""
import atomic_io as AW
import json, re
OWNER_ONLY = ("owner-merge", "no-automerge")

def _issue(p):
    m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "") or re.search(r"Fixes\s+(?:\S+)?#(\d+)", p.get("body") or "")
    return int(m.group(1)) if m else None

def waiting_for_owner(prs, passed):
    """Open non-draft owner-merge / no-automerge PRs whose issue has a review PASS -> [PR numbers]. The cache holds MERGED/CLOSED PRs too."""
    return sorted(p["number"] for p in prs if p.get("state") == "OPEN" and not p.get("isDraft")
                  and {l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []} & set(OWNER_ONLY)
                  and _issue(p) in passed)

def qs_of(qs):
    """#1233: the open owner questions (owner_q.open_list items) -> all of them (#3277: no cap) as {text, en, window, url}; None stays None (unknown).
    en = the English original (the board shows it; text is the Hebrew question)."""
    if qs is None: return None
    import owner_why as OW                            # #3399: the card's why / why-you / keep / blocks go into board.json too (scrubbed; an old card has none: nothing invented)
    return [{"text": q.get("text") or "", "en": q.get("en") or "", "window": q.get("window") or "", "url": q.get("url") or "",
             **({"key": q["key"]} if isinstance(q.get("key"), str) and q["key"] else {}),   # #3409: the card key: the panel dialog follows the card, and the console link is built from it
             **({"repo": q["repo"]} if q.get("repo") else {}),
             **({"project": q["project"]} if isinstance(q.get("project"), str) and q["project"] else {}),   # #3857: the card's own project and repo stay, so the board counts it under the right project
             **({"gates": [g for g in q["gates"] if isinstance(g, int) and not isinstance(g, bool)]} if isinstance(q.get("gates"), list) and q["gates"] else {}),   # #3933: a merge card gates several issues; all of them have a card
             **({"at": q["at"]} if q.get("at") else {}),   # #3397: `at` (when it was asked) gives the needs-you tile its oldest wait; the list is oldest first
             **({"why": OW.scrubbed(q)} if OW.scrubbed(q) else {})} for q in qs]

def todos_of(items):
    """#3726: the open owner to-do steps (owner_todo's saved open list) -> [{key, kind, title (scrubbed, cut), at (epoch s or None)}]; None stays None (unknown)."""
    if items is None: return None
    import scrub
    return [{"key": str(t.get("key") or ""), "kind": str(t.get("kind") or "step"), "title": scrub.scrub(str(t.get("title") or ""))[:120],
             "at": t["at"] if isinstance(t.get("at"), (int, float)) and not isinstance(t.get("at"), bool) else None,
             **({"issue": t["issue"]} if isinstance(t.get("issue"), int) and not isinstance(t.get("issue"), bool) else {}), **({"repo": str(t["repo"])} if t.get("repo") else {}), **({"auto": t["auto"]} if isinstance(t.get("auto"), bool) else {}),
             **({"waits": scrub.scrub(str(t["waits"]))[:120]} if t.get("waits") else {}),   # #6733: what waits for the step
             **({"steps": [scrub.scrub(str(s))[:200] for s in t["steps"]][:3]} if isinstance(t.get("steps"), list) else {})} for t in items if isinstance(t, dict)]

def write(path, now, owner_q, prs_waiting, qs=None, todos=None, console_qs=None):
    """owner_q None = unknown (shown as '?'). qs = the open questions (see qs_of) for the factory board, None = unknown.
    console_qs = the cards the console's Needs-you list shows (console_mirror.listed_snapshot, already slim), None = unknown (#3726: the board's needs-you list takes its questions from here, so the tile equals the console's rows;
    `qs` stays the owner_q view for the Slack digest and the old readers).
    todos = the open to-do steps (see todos_of), None = unknown (#3726: the board counts questions + merge cards + steps as ONE list, so a missing part makes the tile unknown)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(path, json.dumps({"at": int(now), "owner_q": owner_q, "prs_waiting": len(prs_waiting), "qs": qs_of(qs), "todos": todos, "console_qs": console_qs}))

def refresh(path, now, console_qs, todos):
    """#4980: the needs-you part (console_qs + todos) rewritten from local files only, every fast pass (20 s), so an answered or merged card leaves the tile at once
    instead of after the slow tail pass that writes the rest (12-14 min). The slow fields (owner_q, prs_waiting, qs) stay as the slow pass wrote them; `slow_at` keeps
    that pass's time. -> True when written. No file yet (no slow pass) = nothing written: the tile stays unknown until the first full write."""
    try: d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    if not isinstance(d, dict): return False
    d.setdefault("slow_at", d.get("at"))
    d.update({"at": int(now), "console_qs": console_qs, "todos": todos})
    AW.write_text(path, json.dumps(d))
    return True
