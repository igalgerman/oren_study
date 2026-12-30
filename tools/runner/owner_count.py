"""#5487 #5723 How many things reach the owner per Israel day, in ONE number, each ask counted once: question / merge-ok cards, to-do steps, owner scripts, login requests,
chat lines that need him (a role's NEEDS OWNER / NEEDS YOU ASK, TASK or ALARM, msg.py). A chat line and a card or step about the same issue on the same day are one ask.
Above the limit (config `owner_asks_day_max`, default 1) ONE alarm a day goes to the agents through alerts.py (never a message to the owner); it lists every ask outside the
owner-only kinds as a fault to fix, and a fault that comes later the same day repeats that alarm with the longer list. Counting only: nothing is blocked or allowed here.
Numbers, kinds and ids only, never words.
State: <runner runs>/owner_count.json. Each day stores counted keys and kinds, fault keys,
issue/PR references, alternate route keys and the number of withdrawn asks.
CLI: python3 tools/runner/owner_count.py  (the last 14 days)."""
import collections, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io
import israel_time

DEFAULT_LIMIT = 1
KEEP_DAYS = 14

# the owner-only kinds (CLAUDE.md 'Owner load', owner_why.KEEP without owner_why.DECIDED)
OWNER_ONLY = ("money", "secret", "privacy", "delete", "account-click", "settings")
_ACCOUNT_CLICK = (r"\bonly (?:you|your account) can (?:click|approve)\b|"
                      r"\b(?:you|your account) (?:alone can|can exclusively) (?:click|approve)\b|"
                      r"\b(?:click|approve)\b[^.!?]*\bonly (?:you|your account) can\b|"
                      r"רק (?:אתה|החשבון שלך) יכול[^.!?]*(?:ללחוץ|לאשר)|לחיצה שרק החשבון שלך יכול לעשות")
_WORDS = (
    ("secret", r"secret|\bkeys?\b|token|login|password|סוד|מפת(?:ח|חות)|סיסמ|התחבר"),
    ("money", r"money|paid|budget|\bUSD\b|\$|credit|limit|כסף|תשלום"),
    ("privacy", r"privacy|פרטיות"),
    ("delete", r"delete|irreversible|(?:cannot|can['’]t) be undone|אי אפשר להחזיר|מחיק|מחוק"),
    ("account-click", _ACCOUNT_CLICK),
    ("settings", r"settings|permission|הגדר|הרשא"),
)
_LOGIN_CHECKS = ("cloud-login", "console-login", "drive-connected", "login-days")

def keep_of_text(text):
    """The owner-only kind a chat line or a to-do names, '' when none (= a fault to fix)."""
    return next((k for k, rx in _WORDS if re.search(rx, text or "", re.I)), "")

def keep_of_merge(why_you):
    """Classify the merge card's own reason, including the approver's reason on rejection cards."""
    reason = why_you or ""
    if re.search(r"\bsecrets?\b|\bbackup keys?\b|סודות|מפתחות גיבוי", reason, re.I):
        return "secret"
    if re.search(r"(?:cannot|can['’]t) be undone|אי אפשר להחזיר|מחיקה|\birreversible delet(?:e|ion)\b", reason, re.I):
        return "delete"
    if re.search(_ACCOUNT_CLICK, reason, re.I):
        return "account-click"
    if any(phrase in reason for phrase in ("הגדרות", "הרשאות", "חוקי האישור")):
        return "settings"
    return ""

def of_script(entry):
    """The owner-only kind of an owner script from its registry `reason` ('gate' = an approval rule = permissions)."""
    r = (entry or {}).get("reason") or ""
    return "settings" if r == "gate" else r if r in OWNER_ONLY else ""

def _registry():
    sys.path.insert(0, str(HERE.parent)); import owner_run
    return owner_run.load_registry()

def of_step(item, registry=None):
    """One to-do item -> (kind 'script' | 'login' | 'step', key, owner-only kind). A script has ONE key however it reaches him (card or `owner_run.py --cmd`)."""
    keep = (item.get("why") or {}).get("keep")
    keep = keep if keep in OWNER_ONLY else ""
    check, steps = item.get("check") or "", " ".join(item.get("steps_he") or [])
    if check.split(":")[0] in _LOGIN_CHECKS: return "login", item["key"], keep or "secret"
    file = check.partition(":")[2] if check.startswith("script-done:") else ""
    ref, path = re.search(r"owner_run\.py --(?:only|cmd) (\d+)", steps), re.search(r"owner_scripts/([\w-]+\.py)", steps)
    file = file or (path[1] if path else "")
    if file or ref:
        try: rows = _registry() if registry is None else registry
        except Exception: rows = []
        e = next((x for x in rows if x.get("file") == file or (ref and not file and x.get("id") == ref[1])), None)
        return "script", f"script:{(e or {}).get('file') or file or ref[1]}", keep or of_script(e)
    if keep: return "step", item["key"], keep
    if check.startswith("secret:"): return "step", item["key"], "secret"
    return "step", item["key"], keep_of_text(f"{item.get('title_he') or ''} {steps}")

def _runner():
    import runner as R
    return R

def _path(path): return Path(path) if path else _runner().RUNS / "owner_count.json"
def _limit(limit): return int(_runner().CFG.get("owner_asks_day_max", DEFAULT_LIMIT)) if limit is None else limit

def _load(path):
    try: d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _kinds(rows):
    return ", ".join(f"{n} {k}" for k, n in sorted(collections.Counter(rows.values()).items()))

def _fault_key(cards, root):
    card = cards.get(root, {})
    return card["key"] if card.get("kind") == "merge-ok" else root

def _alarm(day, text):
    if os.environ.get("OREN_TEST") == "1": return
    import alerts; alerts.raise_alarm("OWNER-ASKS-HIGH", day, text)

# Supplement the old state with the latest card key, PR numbers, and chat
# evidence for each counted ask. Aliases also remember withdrawn keys.
_DAY_FIELDS = ("days", "faults", "issues", "aliases", "cards", "prs", "chats", "withdrawn")

def _save(path, state):
    for name in _DAY_FIELDS:
        if name in state:
            state[name] = {d: v for d, v in state[name].items() if d in state["days"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(path, json.dumps(state), retries=0)

def _matches(kind, issue, pr, ref, number, prs, chat):
    if ref is not None:
        return ref == number or ref in prs
    if chat is not None:
        # A chat-only group can carry a bare reference or an explicit PR
        # reference. A step may only have its single issue/PR number.
        if chat.get("ref") and chat["ref"] in (issue, pr):
            return True
        if not pr and issue in prs:
            return True
    if kind == "merge-ok" and issue and number and issue != number:
        return False
    return bool((issue and issue == number) or (pr and (pr in prs or not prs and pr == number)))

def _matches_refs(refs, issue, prs):
    return any(_matches("chat", number if label == "issue" else None,
                        number if label == "pr" else None,
                        number if label == "ref" else None, issue, prs, None)
               for label, number in refs)

def note(kind, key, now=None, path=None, limit=None, alarm=None, keep="", issue=None, pr=None, ref=None, refs=()):
    """Count a delivered ask. A bare #N or card N is an issue or PR reference."""
    try:
        p, limit = _path(path), _limit(limit)
        day = israel_time.day(time.time() if now is None else now)
        st = _load(p)
        days = st.setdefault("days", {})
        today = days.get(day, {})
        if any(key in rows for part in (days, st.get("aliases", {})) for rows in part.values()):
            return len(today)
        days[day] = today
        for expired in sorted(days)[:-KEEP_DAYS]:
            del days[expired]
        bad, seen, also, cards, prs, chats = (
            st.setdefault(name, {}).setdefault(day, default)
            for name, default in (("faults", []), ("issues", {}), ("aliases", {}),
                                  ("cards", {}), ("prs", {}), ("chats", {}))
        )
        issue = int(issue) if issue else None
        fault = keep not in OWNER_ONLY

        # A legacy row has no separate route metadata.
        def card_kind(k):
            return cards.get(k, {}).get("kind", today[k] if today[k] != "chat" else "")

        matched = [
            k for k in today
            if _matches(kind, issue, pr, ref, seen.get(k), prs.get(k, []),
                        chats.get(k) if not card_kind(k) else None)
            or _matches_refs(refs, seen.get(k), prs.get(k, []))
            or (kind != "chat" and not card_kind(k)
                and _matches_refs(chats.get(k, {}).get("refs", ()), issue, [pr] if pr else []))
        ]
        if kind == "chat":
            same = matched[:1]
        else:
            chat_only = [k for k in matched if not card_kind(k)]
            merge = [k for k in matched if kind == card_kind(k) == "merge-ok"]
            same = merge[:1] + chat_only
        root = same[0] if same else key
        was_bad = any(k in bad for k in same)
        if root != key:
            also[key] = root
        else:
            today[root] = kind
        if kind == "chat":
            if root not in chats:
                chats[root] = {"fault": int(fault)}
                if ref is not None:
                    chats[root]["ref"] = ref
                if refs:
                    chats[root]["refs"] = refs
        else:
            if same and not card_kind(root):
                chats.setdefault(root, {"fault": int(root in bad)})
            cards[root] = {"key": key, "kind": kind}
            # A chat can have both its issue and its PR called out in separate
            # messages before the card arrives.
            for other in same[1:]:
                if other in chats:
                    chats.setdefault(root, chats.pop(other))
                for alias, target in list(also.items()):
                    if target == other:
                        also[alias] = root
                also[other] = root
                today.pop(other)
                seen.pop(other, None)
                prs.pop(other, None)
        if issue and (kind != "chat" or not card_kind(root)):
            seen[root] = issue
        if pr and pr not in prs.get(root, []):
            prs.setdefault(root, []).append(pr)
        if kind != "chat" or not same:
            if not fault:
                bad[:] = [k for k in bad if k not in same]
            else:
                bad[:] = [k for k in bad if k not in same[1:]]
                if root not in bad:
                    bad.append(root)

        over = len(today) > limit and ((fault and not was_bad and (kind != "chat" or not same))
                                      or (not same and st.get("alarmed") != day))
        if over: st["alarmed"] = day
        _save(p, st)
        if over:
            listed = ", ".join(f"{today[k]} {_fault_key(cards, k)}" for k in bad if k in today)
            tail = f"Faults to fix (not an owner-only kind): {listed}. Orchestrator: fix each at its source and decide it yourself." if listed else "Each is an owner-only kind, no fault to fix: they already reached him, never ask them again."
            (alarm or _alarm)(day, f"OWNER ASKS: {len(today)} today, above the limit {limit} ({_kinds(today)}). {tail}")
        return len(today)
    except Exception: return 0

def withdraw(key, path=None, answered=()):
    """Remove a retired card's ask unless it was answered, replaced or also sent by chat."""
    try:
        p = _path(path)
        st = _load(p)
        for day, rows in st.get("days", {}).items():
            aliases = st.setdefault("aliases", {}).setdefault(day, {})
            root = aliases.get(key, key)
            if root not in rows:
                continue
            cards = st.get("cards", {}).get(day, {})
            if cards.get(root, {}).get("key", root) != key or any(aliases.get(k, k) == root for k in answered):
                return
            bad = st.get("faults", {}).get(day, [])
            chat = st.get("chats", {}).get(day, {}).get(root)
            # Old state can identify a chat alias by its message id, but
            # never recorded its separate classification.
            if chat is None and (rows[root] == "chat" or any(
                target == root and re.fullmatch(r"m(?:[0-9a-f]{6}|[0-9a-f]{12})", alias)
                for alias, target in aliases.items()
            )):
                chat = {"fault": int(root in bad)}
            if root in bad:
                bad.remove(root)
            cards.pop(root, None)
            if chat is not None:
                rows[root] = "chat"
                if chat["fault"]:
                    bad.append(root)
            else:
                del rows[root]
                aliases[root] = root
                for field in ("issues", "prs"):
                    st.get(field, {}).get(day, {}).pop(root, None)
                withdrawn = st.setdefault("withdrawn", {})
                withdrawn[day] = withdrawn.get(day, 0) + 1
            _save(p, st)
            return
    except Exception: pass

def report(now=None, path=None, limit=None):
    limit = _limit(limit)
    st = _load(_path(path))
    lines = []
    for day, rows in sorted(st.get("days", {}).items()):
        line = f"{day}: {len(rows)}"
        if rows:
            line += f" ({_kinds(rows)})"
        if len(rows) > limit:
            line += f" OVER LIMIT {limit}"
        if bad := st.get("faults", {}).get(day):
            cards = st.get("cards", {}).get(day, {})
            line += " faults: " + ", ".join(_fault_key(cards, key) for key in bad)
        if withdrawn := st.get("withdrawn", {}).get(day):
            line += f" withdrawn: {withdrawn}"
        lines.append(line)
    return "\n".join(lines) or "no owner asks counted yet"

if __name__ == "__main__": print(report())
