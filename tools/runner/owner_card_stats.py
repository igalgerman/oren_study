"""#3596 point 1: how many merge-OK cards the owner gets per day, by class, from the owner_q record (the questions issue comments, their private text in the
state). One more line counts the cards asked again for the SAME PR because its head moved. Numbers only: days, classes, counts (no titles, no PR numbers, no play data).
  python3 tools/runner/owner_card_stats.py [days]      default 7. Read-only: GitHub reads of the questions issue only.
Classes (from the plain reason on the card): merge system, money-or-keys (one reason on the card, #2644), deletes, privacy, other."""
import calendar, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

CLASSES = (("חוקי האישור", "merge system"), ("מנגנון המיזוג", "merge system"), ("הוראות, הרשאות או הגדרות", "merge system"), ("בתהליכי GitHub", "merge system"),
           ("סודות, מפתחות", "money-or-keys"), ("כסף", "money-or-keys"), ("מחיקה", "deletes"), ("פרטיות", "privacy"))

def class_of(why):
    """Pure: the plain Hebrew reason of a card ('אצלך כי' part) -> merge system | money-or-keys | deletes | privacy | other."""
    for k, c in CLASSES:
        if k in (why or ""): return c
    return "other"

def stats(cards):
    """Pure: cards [{day, pr, head, why}] -> {days: {day: {total, by_class}}, repeat: {day: n}, repeat_total}. A card = a distinct (pr, head); the SAME head asked twice is one card.
    repeat = the cards of a PR that already had a card for another head (the head moved): per day of the later card."""
    seen, days, repeat = {}, {}, {}
    for c in sorted(cards or [], key=lambda x: (x["day"], x["pr"])):
        k = (c["pr"], c["head"])
        if k in seen: continue
        if any(p == c["pr"] for p, _ in seen): repeat[c["day"]] = repeat.get(c["day"], 0) + 1
        seen[k] = 1
        d = days.setdefault(c["day"], {"total": 0, "by_class": {}}); d["total"] += 1
        cl = class_of(c.get("why")); d["by_class"][cl] = d["by_class"].get(cl, 0) + 1
    return {"days": days, "repeat": repeat, "repeat_total": sum(repeat.values())}

def render(st):
    """Pure: one line per day (`day: N cards | class n, ...`), then the repeat line on its own."""
    lines = [f"{day}: {d['total']} cards | " + ", ".join(f"{c} {n}" for c, n in sorted(d["by_class"].items(), key=lambda x: (-x[1], x[0]))) for day, d in sorted(st["days"].items())]
    if not lines: lines = ["no merge-OK cards in the period"]
    return "\n".join(lines + [f"asked again for the same PR because the head moved: {st['repeat_total']}"])

def cards_from(comments, texts=None, whys=None):
    """Pure: the question comments of the owner_q issue (+ the private texts {key: {text}}) -> [{day (Israel), pr, head, why}] for the merge-OK cards, oldest first.
    The marker (`merge-ok PR #n head <sha>`) says PR and head; the reason is the 'אצלך כי' part of the card text, which is NOT on GitHub (#877): it comes from the private
    state (`texts`, else `whys` = the stored why_you); a card whose text left the store counts as 'other'."""
    import merge_ok, owner_q as OQ, trust, israel_time
    out = []
    for c in trust.only(comments or []):
        b = c.get("body") or ""; mk = merge_ok.mark_of(b); m = OQ.KEY_RE.search(b)
        if not mk: continue
        key = m[1] if m else ""
        y = re.search(r"אצלך כי: (.*?)\. 1\)", ((texts or {}).get(key) or {}).get("text") or "", re.S)
        why = y[1].strip() if y else ((whys or {}).get(key) or {}).get("why_you") or ""
        try: t = calendar.timegm(time.strptime(c.get("createdAt") or "", "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError: continue
        out.append({"day": israel_time.now_il(t).strftime("%Y-%m-%d"), "pr": mk[0], "head": mk[1], "why": why})
    return out

def main(argv):
    import owner_q as OQ, israel_time
    days = int(argv[0]) if argv and argv[0].isdigit() else 7
    cs = OQ.question_comments()
    if cs is None: print("unreadable, retry: GitHub could not be read"); return 1
    cut = israel_time.now_il(time.time() - days * 86400).strftime("%Y-%m-%d")
    print(render(stats([x for x in cards_from(cs, OQ._state().get("texts", {}), OQ._state().get("why") or {}) if x["day"] >= cut]))); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
