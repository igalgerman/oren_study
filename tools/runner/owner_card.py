"""#3737 an owner question card in good Hebrew with every field (the 'Owner load' rule of CLAUDE.md, in code).
A card has: title (at most 60 characters), what is asked, the recommendation, why (the recommendation's reason), what happens on yes, what happens on no, why it needs the owner.
Each is short (one sentence) and Hebrew (a text that is mostly Latin letters is refused). the CLI `ask` of owner_q refuses a question that misses a field or breaks these rules and raises an alarm
to the orchestrator (never to the owner). The fields live in the PRIVATE owner_q state (card + why + why_you), go to the console scrubbed, and the page draws them in this order:
title, what is asked, the recommendation and why, yes, no, why it needs him. Pure functions only; the CLI wiring is in owner_q.main, the alarm in owner_q.card_alarm."""
import re

TITLE_MAX, SENTENCE_MAX = 60, 160
LABELS = {"title": "כותרת", "asked": "מה שואלים", "reco": "ההמלצה", "why": "למה ממליצים", "yes": "אם כן", "no": "אם לא", "why_you": "למה זה אצלך"}
FLAGS = {"--title": "title", "--reco": "reco", "--yes": "yes", "--no": "no", "--why-you": "why_you"}      # --why (the reason of the recommendation) is the one #3399 flag; the question text is 'what is asked'
HE, LAT = re.compile(r"[א-ת]"), re.compile(r"[A-Za-z]")
CARD_KEYS = ("title", "asked", "reco", "yes", "no")        # the fields kept in meta['card']; why = meta['why'], why_you = meta['why_you'] (the #3399 fields)

def split_flags(argv):
    """Pure: take --title / --reco / --yes / --no / --why-you (each with a value) out of an argv list -> (rest, {field: text}). A flag without a value gives ''."""
    a, got = list(argv), {}
    for flag, name in FLAGS.items():
        while flag in a:
            i = a.index(flag); got[name] = a[i + 1] if i + 1 < len(a) else ""; del a[i:i + 2]
    return a, got

def mostly_latin(text):
    """True when more than half of the letters are Latin (a Hebrew card with a PR number or a file name is fine; an English card is not)."""
    h, l = len(HE.findall(text or "")), len(LAT.findall(text or ""))
    return l > h

def clean(text):
    return re.sub(r"\s+", " ", re.sub(r"^QUESTION:\s*", "", text or "")).strip()

def problems(fields):
    """Pure: -> the list of what is wrong with a card, in Hebrew-free plain English for the alarm ([] = a good card).
    `fields` = {title, asked, reco, why, yes, no, why_you}; why_you may be '' only when the caller fills it from the KEEP kind first."""
    out = []
    for k in ("title", "asked", "reco", "why", "yes", "no", "why_you"):
        t = clean((fields or {}).get(k))
        if not t: out.append(f"missing {k}"); continue
        n = TITLE_MAX if k == "title" else SENTENCE_MAX
        if len(t) > n: out.append(f"{k} too long ({len(t)} > {n})")
        if not HE.search(t) or mostly_latin(t): out.append(f"{k} is not Hebrew")
    return out

def card_of(fields):
    """The five card fields, cleaned (the rest, why and why_you, are the #3399 fields)."""
    return {k: clean((fields or {}).get(k)) for k in CARD_KEYS if clean((fields or {}).get(k))}

def usage():
    return ('ask needs the card fields: --title "<up to 60 chars>" --reco "<the recommendation>" --why "<why, one sentence>" --yes "<what happens on yes>" '
            '--no "<what happens on no>" [--why-you "<why it needs him>"; default: the KEEP kind] --keep <kind>; the question text is what is asked. All Hebrew, each one short sentence.')

def generic(ref=""):
    """#3737 the card of a question a running session asked (a free text we cannot split into fields): fixed Hebrew fields about WHAT HAPPENS next, never invented content.
    `ref` = '#12' or a window name for the title. The question text itself is what is asked; why it is his comes from the KEEP kind."""
    r = clean(ref)[:20]
    return {"title": ("שאלה מהמשימה " + r if r else "שאלה מהמערכת")[:TITLE_MAX], "reco": "לענות לפי ההמלצה שכתובה בשאלה", "yes": "העבודה ממשיכה לפי התשובה שלך", "no": "העבודה נשארת מושהית עד תשובה אחרת"}

def lines_he(card, why="", why_you=""):
    """Pure: the card as the Hebrew lines the owner reads, in the fixed order: title, what is asked, the recommendation and why, yes, no, why it needs him."""
    c = card or {}
    rows = [("title", c.get("title")), ("asked", c.get("asked")), ("reco", " ".join(x for x in (c.get("reco"), why) if x)), ("yes", c.get("yes")), ("no", c.get("no")), ("why_you", why_you)]
    return [f"{LABELS[k]}: {v}" if k != "title" else v for k, v in rows if v]
