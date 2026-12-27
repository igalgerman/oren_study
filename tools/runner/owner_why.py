"""#3399 every owner question says WHY it is asked and WHY IT NEEDS THE OWNER (the 'Owner load' rule of CLAUDE.md in code).
Fields of a card (all Hebrew, shown right to left): why (one or two sentences), keep (the KEEP kind that makes it his), why_you (the rule that sent it to him), blocks (the count and
titles of the tasks behind its gate). They live in the PRIVATE owner_q state (never in the public pinned issue), go to the console side table `question_why` and into board.json, scrubbed.
A card or to-do that has none shows NO_REASON; nothing is invented. Pure functions only; the state helpers (meta_of, _set_meta, owner_q state key `why`) live in owner_q.py."""
import re

KEEP = {                                                  # the KEEP kinds of CLAUDE.md 'Owner load' -> the plain Hebrew reason shown on the card
    "money": "כסף או מגבלת תשלום", "secret": "סוד, מפתח או התחברות", "privacy": "פרטיות הילד",
    "delete": "מחיקה שאי אפשר להחזיר", "account-click": "לחיצה שרק החשבון שלך יכול לעשות",
    "settings": "הגדרות או הרשאות",
    "merge-system": "אישור מיזוג של מנגנון המערכת", "judgment": "שיפוט שלך (קול, סיפור או מסך)"}
REFUSAL = "not an owner question: the orchestrator decides"
NO_REASON = "אין סיבה רשומה"
WHY_LABEL, YOU_LABEL, BLOCKS_LABEL = "למה", "למה אצלך", "חוסם"
MAX = 400
from owner_card import CARD_KEYS      # #3737 the card fields kept next to why / why_you (one list, owner_card.py)

def check(keep):
    """-> '' when `keep` is a KEEP kind, else the refusal line (exit 2 at the CLI)."""
    return "" if keep in KEEP else REFUSAL

DECIDED = ("judgment", "merge-system")   # #5487: while the owner's self-managed rules are on, the agents decide these

def split_flags(argv):
    """Pure: take `--why TEXT` and `--keep KIND` out of an argv list -> (rest, why, keep). A flag without a value gives ''."""
    a, why, keep, i = list(argv), "", "", 0
    for flag in ("--why", "--keep"):
        if flag in a:
            i = a.index(flag); val = a[i + 1] if i + 1 < len(a) else ""; del a[i:i + 2]
            if flag == "--why": why = val
            else: keep = val
    return a, why, keep

def plain(t, n=MAX):
    return re.sub(r"\s+", " ", t or "").strip()[:n]

MERGE_WHY_RE = re.compile(r"(?:בדיקה עצמאית|סקירת הקוד): (.*?)\. בדיקות אוטומטיות: (.*?)\.", re.S)      # #3500: the old cards say 'בדיקה עצמאית' 
MERGE_YOU_RE = re.compile(r"אצלך כי: (.*?)\. 1\)", re.S)
MERGE_YOU_DEFAULT = "קובץ של מנגנון המיזוג או תהליכי העבודה"      # the same plain sentence as merge_ok.card_info when its rule is unreadable

def verdict_he(v):
    """Pure: the reviewer's verdict word in Hebrew (PASS = עברה, PASS-NOTES = עברה עם הערות); any other text stays as written.
    #4034: the whole sentences of the note stay after the word (the card already cut them at sentence ends: never cut again here)."""
    v = re.sub(r"\s+", " ", re.sub(r"^VERDICT:\s*", "", v or "")).strip()
    word, _, note = v.partition(" ")
    if word.upper().startswith("PASS-NOTES"): return "עברה עם הערות" + (": " + note.strip().rstrip(".") if note.strip().rstrip(".") else "")
    return "עברה" if v.upper() == "PASS" else v

def merge_fields(text):
    """Pure: the why and why-you of a merge card, read from its own text: why = the review result and the test state, why_you = the rule that sent it to him
    (owner_cards.reason in Hebrew, the 'אצלך כי' part of the card). Not a merge card -> ('', '')."""
    import merge_ok
    if not merge_ok.is_merge_ok(text): return "", ""
    w, y = MERGE_WHY_RE.search(text or ""), MERGE_YOU_RE.search(text or "")
    why = f"סקירת הקוד: {verdict_he(w[1])}; הבדיקות האוטומטיות: {plain(w[2], 40)}" if w else ""
    return why, plain(y[1], 400) if y else MERGE_YOU_DEFAULT

def blocks_of(gates, title_of=None):
    """Pure: {n, titles} of the tasks behind a gate: the count of distinct gate issues and the titles that could be read (a title that cannot be read is left out, never invented)."""
    nums = list(dict.fromkeys(int(str(g).lstrip("#")) for g in gates or [] if str(g).lstrip("#").isdigit()))
    titles = []
    for n in nums:
        try: t = plain(title_of(n), 80) if title_of else ""
        except Exception: t = ""
        if t: titles.append(f"#{n} {t}")
    return {"n": len(nums), "titles": titles[:8]}

def make(why="", keep="", why_you="", blocks=None, card=None):
    """The card fields, trimmed; empty fields are left out. keep must be a KEEP kind (else dropped)."""
    m = {"why": plain(why), "keep": keep if keep in KEEP else "", "why_you": plain(why_you), "blocks": blocks or {}, "card": {k: plain(v, 200) for k, v in (card or {}).items() if k in CARD_KEYS and plain(v, 200)}}      # #3737: card = title, asked, reco, yes, no
    if m["keep"] and not m["why_you"]: m["why_you"] = KEEP[m["keep"]]
    if not (m["blocks"] or {}).get("n"): m["blocks"] = {}
    return {k: v for k, v in m.items() if v}

def lines_he(meta):
    """Pure: the Hebrew lines of a card: why, why-you, what it blocks. No fields at all -> [NO_REASON] (an old card; nothing is invented)."""
    m = meta or {}
    out = []
    if m.get("why"): out.append(f"{WHY_LABEL}: {m['why']}")
    if m.get("why_you"): out.append(f"{YOU_LABEL}: {m['why_you']}")
    b = m.get("blocks") or {}
    if b.get("n"): out.append(f"{BLOCKS_LABEL}: " + ("משימה אחת" if b["n"] == 1 else f"{b['n']} משימות") + (": " + "; ".join(b.get("titles") or []) if b.get("titles") else ""))
    return out or [NO_REASON]

def scrubbed(meta):
    """The fields with every string scrubbed (#783/#876): what leaves the private state (console, board.json). {} stays {}."""
    import scrub as SC
    m = meta or {}
    out = {k: SC.scrub(m[k]) for k in ("why", "keep", "why_you") if isinstance(m.get(k), str) and m[k]}
    b = m.get("blocks") or {}
    if b.get("n"): out["blocks"] = {"n": int(b["n"]), "titles": [SC.scrub(t) for t in b.get("titles") or []]}
    c = {k: SC.scrub(m["card"][k]) for k in CARD_KEYS if isinstance((m.get("card") or {}).get(k), str) and m["card"][k]}
    if c: out["card"] = c
    return out
