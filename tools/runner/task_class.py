"""#4344 part 2B (design sections 4.5 and 5.4): whose task is it? A PURE function of the issue dict: no gh, no model, no file, no owner channel.
classify(issue) -> "hands-off" | "owner" | "careful" | "ordinary"   (the script decides, never the model)
  hands-off: the kid's privacy or play data, kid-safety (unsafe or harmful content, outside links), money or a paid limit, security or a secret named in the text or a label; or an owner's task with a game label
             (`game`, `area:game`, `core`: the script cannot tell a design choice from a bug, so every game task of his counts). Gets no skeptic call and no flag.
  owner:     an owner label, an owner path, a body that quotes him (only on an issue opened by the owner's or the bot's account), the creator tag `owner`.
             An issue the script cannot place (not a dict, no label list, no creator tag and no machine title family) counts as the OWNER's.
  careful:   a factory task with `core`, `game`, `area:game`, `P0`, `express`, `in-progress` or `manual`, an epic parent, or an open PR.
  ordinary:  every other factory task (filed by a script, an alarm, a reviewer, the retro, the groomer, or a role session with the creator tag).
Helpers: flag_line() = the one hint line a worker gets for a flag; owner_flag_mark(); assumed_line(); doubt_rate() / owner_flags_narrowed() = the 20 percent rule."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

GROUPS = ("hands-off", "owner", "careful", "ordinary")
OWNER_LABELS = {"owner-order", "owner-decision", "owner-reported", "owner-now", "owner-worker", "keep-owner", "ready-for-human"}
GAME_LABELS = {"game", "area:game", "core"}
CAREFUL_LABELS = GAME_LABELS | {"P0", "express", "in-progress", "manual"}
OWNER_PATH_LABELS = {"owner-task", "dot-owner"}              # filed through the console "new task", the Dot owner path or the owner-task skill
HANDS_OFF_LABELS = {"privacy", "security", "money", "secret", "play-data", "kid-safety"}
OWNER_QUOTE = re.compile(r"^\s*(?:>\s*)?(?:\*\*)?(?:Owner order|Owner report|Owner,\s*\d)", re.I | re.M)
HANDS_OFF_TEXT = re.compile(
    r"play[- ]?(?:data|log)|playlog|session recordings?|\bprivacy\b|\bthe kid'?s? (?:name|answers?|words|privacy)|\bkid'?s? privacy"       # the kid's privacy or play data
    r"|\bmoney\b|paid limits?|\bbilling\b|\bpayments?\b|credit card|\bpaid (?:plan|tier|api)\b"                                              # money or a paid limit
    r"|\bsecurity\b|vulnerabilit|\bsecrets?\b|\bpasswords?\b|\bcredentials?\b|\b(?:api|access|auth|bearer)[- ]?(?:key|token)s?\b|private key"
    r"|\bkid[- ]?safe(?:ty)?\b|\bchild[- ]?safe(?:ty)?\b|\bunsafe\b|harmful (?:content|words?)|inappropriate content|\boutside links?\b", re.I)   # security or a secret; kid-safety (D5)
MACHINE_CREATORS = ("diagnosis", "followup", "retro", "deploy", "groom", "health", "main-red", "canary", "alarm", "groomer")

def _names(labels): return {(l.get("name") if isinstance(l, dict) else l) for l in labels or [] if l}
def _creator(labels): return {n[8:] for n in _names(labels) if isinstance(n, str) and n.startswith("creator:")}

def _text(issue): return f"{issue.get('title') or ''}\n{issue.get('body') or ''}"

def _trusted_author(issue):
    try:
        import trust; return trust.ok(issue)
    except Exception: return False

def is_owner_task(issue):
    """True when the script finds ANY sign that the owner's own task is meant, or cannot tell (then it counts as his)."""
    if not isinstance(issue, dict) or not isinstance(issue.get("labels"), (list, tuple)): return True        # cannot place it
    names, cre = _names(issue["labels"]), _creator(issue["labels"])
    if names & (OWNER_LABELS | OWNER_PATH_LABELS) or "owner" in cre: return True
    if OWNER_QUOTE.search(issue.get("body") or "") and _trusted_author(issue): return True                    # a quote counts only on an issue opened by the owner or the bot
    if issue.get("part_of_owner_task"): return True                                                          # a part or a split keeps his label: the caller marks it
    if cre: return False                                                                                     # a factory creator tag
    try:
        import intake_cap; fam = intake_cap.title_family(issue.get("title"))
    except Exception: fam = None
    return fam not in MACHINE_CREATORS                                                                       # no tag and no machine title family: cannot tell = his

def is_hands_off_text(issue):
    if not isinstance(issue, dict): return False
    return bool(HANDS_OFF_TEXT.search(_text(issue)) or _names(issue.get("labels")) & HANDS_OFF_LABELS)

def classify(issue):
    """-> one of GROUPS. Pure; an odd input never raises: it counts as the owner's."""
    try:
        if not isinstance(issue, dict): return "owner"
        owner = is_owner_task(issue); names = _names(issue.get("labels"))
        if is_hands_off_text(issue) or (owner and names & GAME_LABELS): return "hands-off"
        if owner: return "owner"
        if names & CAREFUL_LABELS or issue.get("epic_parent") or issue.get("open_pr"): return "careful"
        return "ordinary"
    except Exception: return "owner"

def never_held(issue):
    """The issues that start as today, whatever any hold says: the owner's own, careful and hands-off tasks, top priority (P0), `express`, `bug`, red main, the canary."""
    if classify(issue) != "ordinary": return True
    names, cre = _names(issue.get("labels")), _creator(issue.get("labels"))
    return bool(names & {"P0", "express", "bug", "main-red", "canary"} or cre & {"main-red", "canary"})

# ---------- what a flag looks like on each group (no card, no question, no message) ----------
def owner_flag_mark(group): return " OWNER" if group == "owner" else ""

def flag_line(group, code, text):
    """The ONE hint line a worker gets for a flag on a careful task or an owner's task (the task is never held). '' for any other group."""
    if group not in ("owner", "careful"): return ""
    return f"Skeptic hint ({'owner order' if group == 'owner' else 'careful task'}, not a hold): {code} {str(text or '').strip()[:240]}"

def assumed_line(text):
    """A reversible doubt is not flagged: the issue gets `ASSUMED: <line>` (and the line goes to the action log for the daily summary)."""
    return "ASSUMED: " + " ".join(str(text or "").split())[:200]

# ---------- the 20 percent rule (design 5.4, 9.4): too many doubts = the skeptic is noisy on his orders ----------
DOUBT_N, DOUBT_SHARE = 20, 0.20

def doubt_rate(last_owner_lines):
    """last_owner_lines: skeptic results on owner orders, oldest first, each {"doubtful": bool}. -> (doubtful share of the last 20, how many counted)."""
    last = list(last_owner_lines or [])[-DOUBT_N:]
    return (sum(1 for x in last if x.get("doubtful")) / len(last) if last else 0.0), len(last)

def owner_flags_narrowed(last_owner_lines):
    """True when more than 20 percent of the last 20 owner orders were sorted as doubtful: owner orders are then flagged only on script-found conflicts."""
    share, n = doubt_rate(last_owner_lines)
    return n >= DOUBT_N and share > DOUBT_SHARE
