"""#4594 owner questions to almost zero: his recommendation applies by itself when it is safe.
Written class list (docs/agents/owner-auto.md; the owner approves THIS list once, `owner_q.py gate '#4594' --yes` OPEN, then `approve`):
  CLASSES: design (reversible kid-facing choice), tuning (lanes, max_core, governor numbers inside the config bounds), groom (close/merge/re-prioritise proposals of the groomer; closing an issue is reversible).
  A card in a class is applied WITHOUT a question only when: it has a recommendation, the review is PASS by an Opus approver, CI is green, the head is unchanged since the review, and nothing in EXCLUDED matches.
  EXCLUDED (always asked): settings/permissions, CLAUDE.md/FLOW.md/HOWTO.md, secrets/keys/logins, money, irreversible deletes, force pushes, stable release, hardware, external sends (+ the kid's privacy).
Every applied item goes into ONE daily digest (what, why, undo) with the metric 'questions asked today' (target under 3). The questions that remain leave in ONE round a day (09:00 Israel);
a card already forwarded is never forwarded again (orchestrator and watchdog ask `already_forwarded`). Private state: <data folder>/owner_auto/ (never GitHub).
#4601: process() = the caller (evidence -> decide -> apply -> log_applied).
CLI: owner_auto.py digest | round (prints the keys released now, reads cards as JSON on stdin) | approve (needs the gate OPEN)."""
import hashlib, json, re, subprocess, sys
from datetime import timedelta
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import approver
import israel_time
import owner_why

ISSUE = 4594
CLASSES = ("design", "tuning", "groom")
TARGET = 3          # questions a day: under this
ROUND_HOUR = 9      # Israel time, the fixed hour of the one daily round
EXCLUDED = (        # (name, regex over the card text/title) ; the order is the order of the reason
    ("settings", r"settings(\.local)?\.json|\.claude/|\bsettings\b"),
    ("permissions", r"\bpermissions?\b|\ballow[- ]?list\b"),
    ("claude-md", r"CLAUDE\.md|FLOW\.md|HOWTO\.md"),
    ("secrets", r"\bsecrets?\b|\bapi[- ]?keys?\b|\btokens?\b|\bpasswords?\b|\blogins?\b|\bcredentials?\b"),
    ("money", r"\bmoney\b|\bpaid\b|\bspend(ing)?\b|\bbilling\b|\bbudget\b|\bpay(ment)?\b|\bcost[s]? (him|you)\b|\bsubscription\b"),
    ("delete", r"\bdelet(e|ing|ion)\b|irreversible|\bpurge\b|\bwipe\b"),
    ("force-push", r"force[- ]?push|--force|push -f\b|force-with-lease"),
    ("release", r"stable release|\brelease OK\b|\bgo live\b|\bpublish the stable\b"),
    ("hardware", r"\bhardware\b|\busb\b|\bsensor\b|\b(buy|plug|connect|install|new|order)\w* (a |the |new )?(device|phone)\b|\b(device|phone) (hardware|driver)\b"),
    ("external-send", r"\be-?mail\b|\bslack\b|\bsms\b|\bsend (a|an|the) (message|mail|letter)\b|\btweet\b|\bpost (to|on) (twitter|facebook|a public)"),
    ("privacy", r"\bprivacy\b|\bplay log\b|\bkid'?s (answers|words|play)\b|\brecordings?\b"),
)
# every KEEP kind of owner_why (secret, delete, account-click, money, merge-system, ...) is always asked; only `judgment` may be auto
EXCLUDED_KEEP = frozenset(k for k in owner_why.KEEP if k != "judgment")
EXCLUDED_PATHS = re.compile(r"(^|/)(CLAUDE\.md|FLOW\.md|HOWTO\.md)$|(^|/)\.claude/|merge_rules\.py|(^|/)\.githooks/|(^|/)\.github/|(^|/)ghauth\.py|owner_apply_allow\.json|(^|/)config\.toml$")

def excluded(text):
    """-> the name of the first excluded thing the text is about, else None."""
    for name, rx in EXCLUDED:
        if re.search(rx, text or "", re.I): return name
    return None

def list_digest():
    return hashlib.sha256(json.dumps({"classes": CLASSES, "excluded": [e[0] for e in EXCLUDED], "target": TARGET, "hour": ROUND_HOUR}, sort_keys=True).encode()).hexdigest()

# ---------- the class check ----------
def evidence_problem(ev):
    """-> why the evidence is not complete (review PASS by an Opus approver, CI green, head unchanged), else ''."""
    ev = ev or {}
    if ev.get("review") != "PASS": return f"review is {ev.get('review') or 'missing'}, not PASS"
    if "opus" not in str(ev.get("approver") or "").lower(): return "the approver is not Opus"
    if ev.get("ci") != "green": return f"CI is {ev.get('ci') or 'missing'}, not green"
    if not ev.get("head") or ev.get("head") != ev.get("head_now"): return "the head changed since the review"
    return ""

def decide(card, evidence, enabled):
    """card {key, text, title, keep, reco, cls, paths}; -> {apply, ask, class, why}. apply = the recommendation goes ahead with no question; ask = it stays a question."""
    cls = card.get("cls")
    def ask(why): return {"apply": False, "ask": True, "class": cls, "why": why}
    if not enabled: return ask("the owner has not approved the class list yet")
    ex = excluded(f"{card.get('title') or ''} {card.get('text') or ''}")
    if ex: return ask(f"excluded: {ex}")
    if card.get("keep") in EXCLUDED_KEEP: return ask(f"excluded: keep kind {card['keep']}")
    # #5924: also the files that decide who may approve (approver.approval_path)
    if any(EXCLUDED_PATHS.search(p) or approver.approval_path(p) for p in card.get("paths") or []): return ask("excluded: touches an instruction, settings or approval file")
    if cls not in CLASSES: return ask("not in the class list")
    if not (card.get("reco") or "").strip(): return ask("no recommendation")
    p = evidence_problem(evidence)
    if p: return ask("evidence incomplete: " + p)
    return {"apply": True, "ask": False, "class": cls, "why": "recommended, review PASS by an Opus approver, CI green, head unchanged"}

# ---------- private state ----------
def _dir(home=None):
    d = Path(home or __import__("playlog").HOME) / "owner_auto"; d.mkdir(parents=True, exist_ok=True); return d

def _rows(home, name):
    f = _dir(home) / name
    out = []
    for l in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
        try: r = json.loads(l)
        except ValueError: continue          # a bad line is skipped
        if isinstance(r, dict): out.append(r)
    return out

def _add(home, name, row):
    with open(_dir(home) / name, "a", encoding="utf-8") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")

def approved(home=None):
    try: return json.loads((_dir(home) / "approved.json").read_text())["digest"] == list_digest()
    except (OSError, ValueError, KeyError): return False

def approve(home=None, gate_open=False):
    """The owner's one word for THIS class list; only while his gate on #4594 is open."""
    if not gate_open: return False
    (_dir(home) / "approved.json").write_text(json.dumps({"digest": list_digest(), "at": __import__("time").time()})); return True

def self_managed(home=None):
    """#5487: the owner's self-managed rules are on: he ran tools/owner_scripts/5487_self_managed.py (the class list approved AND its mark). A test never reads the real folder."""
    if home is None and __import__("os").environ.get("OREN_TEST") == "1": return False
    try: return (Path(home or __import__("playlog").HOME) / "owner_auto" / "self_managed.json").is_file() and approved(home)   # reading creates no folder
    except Exception: return False

def turned_on_at(home=None):
    '''#5487: when the switch was turned on (0 = off).'''
    if not self_managed(home): return 0
    try: return float(json.loads((Path(home or __import__('playlog').HOME) / 'owner_auto' / 'self_managed.json').read_text(encoding='utf-8'))['at'])
    except Exception: return 0

def turn_on(home=None):
    """The owner's script only (running it is his word)."""
    approve(home, gate_open=True)
    (_dir(home) / "self_managed.json").write_text(json.dumps({"at": __import__("time").time()}))

def turn_off(home=None):
    for name in ("self_managed.json", "approved.json"): (_dir(home) / name).unlink(missing_ok=True)

def gate_open():
    try: return subprocess.run([sys.executable, str(HERE / "owner_q.py"), "gate", f"#{ISSUE}", "--yes"], capture_output=True, timeout=60, creationflags=(0x08000000 if __import__("os").name == "nt" else 0)).returncode == 0
    except (OSError, subprocess.SubprocessError): return False

def log_applied(home, key, cls, what, why, undo, now):
    _add(home, "applied.jsonl", {"at": int(now), "day": israel_time.day(now), "key": key, "class": cls, "what": what, "why": why, "undo": undo})

def log_asked(home, key, now):
    _add(home, "asked.jsonl", {"at": int(now), "day": israel_time.day(now), "key": key})

def asked_count(home, now):
    """Distinct cards asked on this Israel day."""
    d = israel_time.day(now); return len({r["key"] for r in _rows(home, "asked.jsonl") if r["day"] == d})

def digest(home, now):
    """The ONE daily digest text: what was decided by itself (why, how to undo) and the questions-per-day metric."""
    d = israel_time.day(now); rows = [r for r in _rows(home, "applied.jsonl") if r["day"] == d]; n = asked_count(home, now)
    lines = [f"Owner digest {d}: {len(rows)} decided by the written rule, no question asked"]
    lines += [f"- [{r['class']}] {r['what']} | why: {r['why']} | undo: {r['undo']}" for r in rows]
    lines.append(f"questions asked today: {n} (target: under {TARGET})" + (" OVER TARGET" if n >= TARGET else ""))
    return "\n".join(lines)

# ---------- #4601 the caller: evidence -> decide -> apply -> log ----------
def _read_live(pr):
    import merge_ok; return merge_ok.pr_live(pr)

def _read_checks(pr):
    import runner as R
    return R.read_checks(pr)

def gather_evidence(card, runs=None, live=None, checks=None):
    """The evidence decide() needs for a card about a PR (card {pr, head}; head = the head the review judged): review PASS (strict: PASS-NOTES is not PASS) by an Opus
    run of the review log, CI green (at least one check, all passed), and the head now = the reviewed head on an OPEN PR. `live` / `checks` are readers (tests inject them).
    A reader that fails gives incomplete evidence (the card stays a question), never a crash. -> the dict of decide()."""
    pr, head = card.get("pr"), card.get("head") or ""
    ev = {"review": "", "approver": "", "ci": "", "head": head, "head_now": ""}
    if not pr or not head: return ev
    try:
        import review_log
        v = review_log.pass_on_head(pr, head, runs)
        ev["review"] = {"pass": "PASS", "notes": "PASS-NOTES"}.get(v, "")
        if review_log.opus_pass(pr, head, runs): ev["approver"] = "opus"
    except Exception: pass
    try:
        import runner as R
        try: ev["ci"] = "green" if R.checks_green((checks or (lambda: _read_checks(pr)))()) else "not green"
        except R.pr_rest.ChecksUnread: ev["ci"] = "unreadable"      # #5949
    except Exception: pass
    try:
        got = (live or (lambda: _read_live(pr)))()
        if got and got[0] == "OPEN": ev["head_now"] = got[1]
    except Exception: pass
    return ev

def applied_keys(home):
    return {r.get("key") for r in _rows(home, "applied.jsonl")}

def process(cards, apply, gather=gather_evidence, home=None, now=None):
    """The caller of decide() (#4601). For each card {key, title, text, keep, cls, reco, paths, pr, head, undo}: gather the evidence, decide; when apply=True and the card
    names its `undo` text, call apply(card) -> a short 'what was done' text (falsy = it failed), then log_applied(what, why, undo) for the daily digest.
    A card that is not applied stays a question (the one round a day); a card already applied is skipped. -> {applied: [keys], asked: [(key, why)]}."""
    import time
    now = time.time() if now is None else now
    out = {"applied": [], "asked": []}; done = applied_keys(home); on = approved(home)
    for c in cards:
        k = c.get("key")
        if k in done: continue
        try: ev = gather(c)
        except Exception as e: ev = {}
        d = decide(c, ev, on)
        if not d["apply"]: out["asked"].append((k, d["why"])); continue
        undo = (c.get("undo") or "").strip()
        if not undo: out["asked"].append((k, "no undo text: an applied item must be undoable")); continue
        try: what = apply(c)
        except Exception as e: out["asked"].append((k, f"apply failed: {type(e).__name__}")); continue
        if not what: out["asked"].append((k, "apply failed")); continue
        log_applied(home, k, d["class"], str(what), d["why"], undo, now); out["applied"].append(k); done.add(k)
    return out

# ---------- ONE round a day ----------
def round_time(): return ROUND_HOUR

def round_held(p, now):
    """Pure (#5953): True while the pending owner_q entry `p` waits for its daily round: held, and no round hour passed since it was held (`held_at`).
    An entry with no `held_at` (queued before #5953) counts only before today's round hour."""
    if not p.get("held_until_round"): return False
    il = israel_time.now_il(now); last = il.replace(hour=ROUND_HOUR, minute=0, second=0, microsecond=0)
    if il < last: last -= timedelta(days=1)
    at = p.get("held_at")
    return israel_time.now_il(at) >= last if isinstance(at, (int, float)) else il.hour < ROUND_HOUR

def _state(home):
    try: return json.loads((_dir(home) / "round.json").read_text())
    except (OSError, ValueError): return {}

def _save_state(home, st): (_dir(home) / "round.json").write_text(json.dumps(st))

def already_forwarded(home, key):
    """The orchestrator and the watchdog ask this before they forward a card: a card is forwarded once."""
    return key in (_state(home).get("forwarded") or {})

def mark_forwarded(key, now=None, home=None):
    """Called by owner_q.post only AFTER the card was really posted: from then on it is never forwarded again."""
    import time
    now = time.time() if now is None else now
    st = _state(home); st.setdefault("forwarded", {})[key] = israel_time.day(now); _save_state(home, st)

def release(home, cards, now):
    """Opens the ONE round of the day: nothing before the fixed hour or after today's round was opened; else every card not forwarded before. -> list of cards
   . A card counts as forwarded only when mark_forwarded is called after its post worked."""
    il = israel_time.now_il(now); d = israel_time.day(now); st = _state(home)
    if il.hour < ROUND_HOUR or st.get("round_day") == d: return []
    fw = st.get("forwarded") or {}
    out = [c for c in cards if c["key"] not in fw]
    for c in out: log_asked(home, c["key"], now)
    st["round_day"] = d; st["round_keys"] = [c["key"] for c in out]; _save_state(home, st); return out

def open_round(cards, now=None, home=None):
    """The caller of release (owner_q.flush_pending): only while the class list is approved. -> the cards released now."""
    import time
    now = time.time() if now is None else now
    return release(home, cards, now) if approved(home) else []

def main(argv):
    import time
    cmd = argv[0] if argv else ""; now = time.time()
    if cmd == "digest": print(digest(None, now)); return 0
    if cmd == "round": print("\n".join(c["key"] for c in release(None, json.load(sys.stdin), now))); return 0
    if cmd == "approve": ok = approve(None, gate_open()); print("approved" if ok else "gate closed: nothing recorded"); return 0 if ok else 1
    print("usage: owner_auto.py digest | round | approve", file=sys.stderr); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
