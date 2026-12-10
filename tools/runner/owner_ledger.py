#!/usr/bin/env python3
"""#3310 The owner's requests in chat are never lost. The bridge records every owner message by code (not by the model's memory): each request or question
in it (one per line / numbered point / sentence) becomes a private OPEN item until it is closed with an issue number or "answered".
 - State: <home>/owner_requests.json (private folder, never GitHub; chat text is kept only here). Survives a restart; the inspector reads it at start: `owner_ledger.py list`.
 - tick(send): ONE alarm to the inspector per item still open after 1 h; it names the id only, never the text.
 - The owner asking "what is open" gets the list as a DM (the bridge calls list_text).
CLI: owner_ledger.py list | close ID #ISSUE|answered"""
import json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiers as TI

OPEN_S, KEEP, MAX_ITEMS = 3600, 200, 12
ASK_LIST = re.compile(r"\b(what('?s| is| are)\s+(still\s+)?(open|pending|waiting)|open (items|requests)|list (my )?(open )?requests)\b|מה פתוח", re.I)
CHAT = re.compile(r"^(ok|okay|thanks?|thank you|yes|no|great|good|nice|cool|got it|תודה|אוקיי?|כן|לא)\b[\s!.]*$", re.I)

def _file(home=None): return TI.home(home) / "owner_requests.json"
def load(home=None):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return {"items": d.get("items") or {}, "n": int(d.get("n") or 0)}
def save(d, home=None):
    p = _file(home); p.parent.mkdir(parents=True, exist_ok=True); d["items"] = dict(list(d["items"].items())[-KEEP:]); p.write_text(json.dumps(d), encoding="utf-8")

def split(text):
    """One fragment per line, numbered point or sentence; pure chit-chat and fragments under 3 words are not requests."""
    out = []
    for line in re.split(r"[\r\n]+", text or ""):
        for s in re.split(r"(?<=[.?!])\s+", re.sub(r"^\s*(\d+[.)]|[-*•])\s*", "", line.strip())):
            s = s.strip()
            if len(s.split()) >= 3 and not CHAT.match(s): out.append(s[:400])
    return out[:MAX_ITEMS]

def add(text, channel, ts, home=None, now=None):
    """Record the requests of one owner message -> new item ids ([] for a redelivered message, chit-chat or a list question)."""
    if ASK_LIST.search(text or ""): return []
    d = load(home); src = f"{channel}:{ts}"
    if any(i.get("src") == src for i in d["items"].values()): return []
    ids = []
    for s in split(text):
        d["n"] += 1; i = "or%d" % d["n"]
        d["items"][i] = {"src": src, "at": now or time.time(), "text": s, "state": "open", "alarmed": False}; ids.append(i)
    if ids: save(d, home)
    return ids

def open_items(home=None):
    return [dict(v, id=k) for k, v in load(home)["items"].items() if v.get("state") == "open"]
def close(iid, how, home=None):
    d = load(home); it = d["items"].get(iid)
    if not it: return False
    it["state"] = "closed"; it["how"] = how[:100]; save(d, home); return True
def list_text(home=None):
    o = open_items(home)
    return "\n".join(f"OPEN {i['id']}: {i['text']}" for i in o) if o else "Nothing is open."

def tick(send, home=None, now=None):
    """ONE alarm per item still open (no issue, not answered) after an hour; ids only."""
    now = now or time.time(); d = load(home)
    late = [k for k, v in d["items"].items() if v.get("state") == "open" and not v.get("alarmed") and now - v["at"] > OPEN_S]
    if not late: return []
    if send(f"OWNER REQUEST OPEN (#3310): {len(late)} owner request{'s' if len(late) != 1 else ''} with no answer or issue after {OPEN_S // 60} min: {', '.join(late[:10])}. "
            "Read them with `python3 tools/runner/owner_ledger.py list`, then file or answer and close each: `owner_ledger.py close <id> #<issue>|answered`.") == 0:
        for k in late: d["items"][k]["alarmed"] = True
        save(d, home)
    return late

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"]: print(list_text())
    elif a[:1] == ["close"] and len(a) == 3: print("closed" if close(a[1], a[2]) else "unknown id")
    else: print(__doc__.splitlines()[-1]); sys.exit(2)
