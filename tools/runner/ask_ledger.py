#!/usr/bin/env python3
"""#2602 Owner asks ledger: every owner chat message is split into items, each item is ONE line in a private ledger
(<home>/ask_ledger.json, the private folder, never GitHub): the owner's words, the issue number or the answer given, the status (open / done).
- An item with no issue and no answer after ALARM_S (10 min) raises ONE alarm line to the orchestrator (watchdog tick, every loop = every minute); the inspector must close it before its turn ends.
- gate(): the line `asks: asked N, answered or filed N`; a mismatch blocks the inspector's reply (Stop hook .claude/hooks/ask_gate.py, exit 1 of `check`).
- A repeated ask (same words twice, case/punctuation ignored) is marked REPEAT, keeps the FIRST date and goes to the top of the queue.
Alarm and count lines hold ids and numbers only, never the words (they may travel through channels). The words stay in the private file.
CLI: ask_ledger.py add "<owner message>" | file ID ISSUE | answer ID "<text>" | list | check | merge FILE|- (another machine's ledger, #5661)
State: <home>/ask_ledger.json = {"items": [{id, words, at, first_at, issue, answer, status, repeat, repeat_of, alarmed}]}"""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tiers as TI

ALARM_S = 10 * 60
FILE = "ask_ledger.json"

def _file(home=None): return TI.home(home) / FILE
def load(home=None):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    items = d.get("items") if isinstance(d, dict) else None
    return {"items": [i for i in items if isinstance(i, dict) and i.get("id")] if isinstance(items, list) else []}
def save(d, home=None):
    p = _file(home); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

# ---------- items ----------
_BULLET = re.compile(r"^\s*(?:[-*•]+|\d+[.)])\s*")
_FOOTER = re.compile(r"^\W*sent (?:using|from|via)\b.*$", re.I)      # #3450 Slack's "Sent using <app>" signature line: never an ask
_RELAYED = re.compile(r"^\W*(?:ROY\s+(?:REQUEST|ACK|NACK)\b|FACTORY\s+(?:OK|NO)\b|DOT\s+(?:TASK|ANSWER|REQUEST|STATUS)\b|(?:roy|dot)\s*:|\[(?:from|hc|for)\b|\[(?:dot|roy)\b)", re.I)
def relayed(message):
    """#3450 True for text another team member or the Dot assistant wrote (Roy's ACK/NACK/REQUEST, FACTORY OK/NO, Dot status or request lines, an hc-tagged head): relayed through Slack, never an owner ask."""
    return bool(_RELAYED.match(str(message or "")))

def split_items(message):
    """One owner message -> its items: one per line / bullet / sentence / " + " part (#5345; a plus between two digits is a sum, not a split). Empty bits are dropped; a Slack footer line is dropped (#3450)."""
    out = []
    for line in str(message or "").splitlines():
        if _FOOTER.match(line.strip()): continue
        for s in re.split(r"(?<=[.!?])\s+|(?<![\d\s])\s+\+\s+|(?<=\d)\s+\+\s+(?![\d\s])", _BULLET.sub("", line).strip()):
            s = s.strip()
            if len(re.sub(r"[\W_]+", "", s)) >= 2: out.append(s)
    return out

def key(words): return re.sub(r"[\W_]+", " ", str(words).lower()).strip()
def handled(i): return bool(i.get("issue") or i.get("answer"))

def add(message, home=None, now=None, src=None):
    """Split a message, append one open line per item (REPEAT-marked when the same words came before) -> the new ids.
    src (#3310, e.g. "<channel>:<ts>"): a message already recorded under the same src adds nothing (a redelivered Slack event)."""
    now = int(now or time.time()); d = load(home); items = d["items"]; ids = []
    if relayed(message): return []      # #3450 relayed Roy / Dot text is no owner ask
    if src and any(i.get("src") == src for i in items): return []
    n = max([int(re.sub(r"\D", "", i["id"]) or 0) for i in items] + [0])
    for words in split_items(message):
        n += 1; k = key(words)
        first = next((i for i in items if key(i.get("words", "")) == k), None)
        it = {"id": f"a{n}", "words": words, "at": now, "first_at": now, "issue": None, "answer": "", "status": "open",
              "repeat": False, "repeat_of": None, "alarmed": False}
        if src: it["src"] = src
        if first:
            it.update(repeat=True, first_at=first.get("first_at", first["at"]), repeat_of=first.get("repeat_of") or first["id"]); first["repeat"] = True
        items.append(it); ids.append(it["id"])
    if ids: save(d, home)
    return ids

def _close(iid, home, **kw):
    d = load(home); it = next((i for i in d["items"] if i["id"] == iid), None)
    if not it: raise KeyError(iid)
    it.update(kw); it["status"] = "done" if handled(it) else "open"; save(d, home); return it
def file_issue(iid, issue, home=None, now=None): return _close(iid, home, issue=int(issue))
def answer(iid, text, home=None, now=None):
    if not str(text or "").strip(): raise ValueError("empty answer")
    return _close(iid, home, answer=str(text).strip())

def merge(data, home=None, blanked=None):
    """#5661: add the entries of another machine's ledger (its file's bytes) -> how many were added. Nothing here is changed or written
    twice; ids are new; a token that looks like a secret does not come in (blanked: gets the new ids of those). ValueError: not a ledger."""
    sys.path.append(str(HERE.parent / "backup")); import backup
    theirs = json.loads(data.decode("utf-8-sig"))
    if not isinstance(theirs, dict) or not isinstance(theirs.get("items"), list): raise ValueError("not a ledger file")
    d = load(home); items = d["items"]; have = {(i.get("at"), i.get("words")): i["id"] for i in items}; new_id = {}; added = []
    n = max([int(re.sub(r"\D", "", i["id"]) or 0) for i in items] + [0])
    for old in theirs["items"]:
        if not isinstance(old, dict) or not old.get("id"): continue
        it = {k: backup.blank_secrets(v)[0] if isinstance(v, str) else v for k, v in old.items()}
        k = (it.get("at"), it.get("words"))
        if k in have: new_id[old["id"]] = have[k]; continue
        n += 1; new_id[old["id"]] = have[k] = it["id"] = f"a{n}"; added.append(it)
        if blanked is not None and any(it.get(f) != old.get(f) for f in it if f != "id"): blanked.append(it["id"])
    for it in added:
        if it.get("repeat_of"): it["repeat_of"] = new_id.get(it["repeat_of"], it["repeat_of"])
    if added: items.extend(added); save(d, home)
    return len(added)

# ---------- queue, count, gate ----------
def queue(home=None):
    """Open items: REPEAT first (oldest first date first), then the rest by time asked."""
    o = [i for i in load(home)["items"] if not handled(i)]
    return sorted(o, key=lambda i: (not i.get("repeat"), i.get("first_at", i["at"]) if i.get("repeat") else i["at"]))
def counts(home=None):
    items = load(home)["items"]; return len(items), sum(1 for i in items if handled(i))
def gate(home=None):
    """-> (ok, line). The line holds numbers only. A mismatch (an item with no issue and no answer) blocks the reply."""
    a, h = counts(home); return a == h, f"asks: asked {a}, answered or filed {h}"
def render(home=None):
    return "\n".join(f"{'REPEAT ' if i.get('repeat') else ''}{i['id']} open since {time.strftime('%Y-%m-%d %H:%M', time.gmtime(i.get('first_at', i['at'])))} UTC: {i['words']}" for i in queue(home))

# ---------- the watchdog check ----------
def due(ledger, now):
    """Pure: items still open (no issue, no answer) ALARM_S after they were asked and not yet alarmed."""
    return [i for i in ledger["items"] if not handled(i) and not i.get("alarmed") and now - i.get("at", now) >= ALARM_S]
def tick(send, home=None, now=None):
    """Watchdog tick (every loop): ONE alarm to the orchestrator for the items due, marked only after the send worked (a failed send is retried)."""
    now = now or time.time(); d = load(home); lst = due(d, now)
    if not lst: return []
    send("orchestrator", f"ASK LEDGER (#2602): {len(lst)} owner ask(s) with no issue and no answer after {ALARM_S // 60} min ({', '.join(i['id'] for i in lst)}"
                         f"{'; REPEAT: ' + ', '.join(i['id'] for i in lst if i.get('repeat')) if any(i.get('repeat') for i in lst) else ''}). "
                         "Make sure the inspector closes each before its turn ends: `python3 tools/runner/ask_ledger.py file <id> <issue>` or `answer <id> <text>`.")
    for i in lst: i["alarmed"] = True
    save(d, home); return [i["id"] for i in lst]

def main(argv):
    if not argv or argv[0] in ("-h", "--help"): print(__doc__); return 0 if argv else 2
    c, a = argv[0], argv[1:]
    try:
        if c == "add" and len(a) == 1: print(" ".join(add(a[0])))
        elif c == "file" and len(a) == 2: file_issue(a[0], a[1]); print(gate()[1])
        elif c == "answer" and len(a) == 2: answer(a[0], a[1]); print(gate()[1])
        elif c == "merge" and len(a) == 1:
            cut = []; got = merge(sys.stdin.buffer.read() if a[0] == "-" else Path(a[0]).read_bytes(), blanked=cut)
            print(f"added {got} entries; {gate()[1]}" + (f"; a secret-shaped word was removed from {', '.join(cut)}" if cut else ""))
        elif c == "list" and not a: print(render() or "(nothing open)")
        elif c == "check" and not a:
            ok, line = gate(); print(line); return 0 if ok else 1
        else: print(f"ask_ledger: unknown command or arguments: {argv}", file=sys.stderr); return 2
    except (KeyError, ValueError, OSError) as e: print(f"ask_ledger: {e}", file=sys.stderr); return 2
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
