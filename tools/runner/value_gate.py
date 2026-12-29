"""#5716 value gate: a factory (non-game) task an agent opens must show its value before it enters the queue (owner, 24 Dec). No model, no gh.
Called by tools/file.py before the create of an issue. The body lines:
  Problem: <what it solves>   Gain: <quality or speed, what gets better>   Measured: <log, count or incident>   (all three, else DROPPED: nothing filed)
  Stopper: <what stands still now>   (or the label P0 / main-red)                                               -> tier stopper
  Repeated: <3 or more> times + Target: <number> + Check date: YYYY-MM-DD (not past)                            -> tier proven gain
  anything else                                                                                                -> nice to have: PARKED (a rolling list, no worker starts it)
The script places the tier from those facts; a tier the filer writes is not read. A new alarm / step / setting, or a repair of one, also needs `Why not remove: <reason>` (else parked).
The tier sets the rung of the priority ladder (#5712, rung_labels): stopper = `showstopper` + `Reason:`, proven gain = P1 / P2, nice to have = P3.
At most 5 accepted a day (rolling 24 h); a stopper is counted and the cap never parks it. #6534: the cap does not apply while the startable count is under the floor
(the larger of 5 and two per allowed worker; the watchdog's reading in .runs/week_fill.json, older than 15 min or unknown = the cap applies); a task parked only by the cap
keeps a hidden `cap-parked` marker on its list line, which week_fill.promote() files again under the floor. Not gated: owner orders, game tasks, needs-triage (the inbox triages it), lists, hands-off
(money, privacy, security) and the owner's own tasks, and machine creators (alarms, groomer parts). Switch: hygiene flag `value-gate` off | on.
State: .runs/value_gate.json, only times, verdicts and tiers."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atomic_io as AW
import no_lane as NL
import task_class as TC
import task_hygiene as TH

GATED_CREATORS = ("agent", "retro", "followup")     # models that open tasks; scripts' alarms keep their own gates (intake_cap, alarm_text)
FREE_LABELS = {"owner-order", "owner-reported", "owner-now", "owner", "keep-owner", "owner-worker", "needs-triage", "goal", "core", "game", "area:game"} | NL.SYSTEM
CAP_DAY, MIN_TIMES, DAY = 5, 3, 86400
FLOOR_MIN, READING_S = 5, 15 * 60                   # #6534
LABEL = "value:"                                    # value:stopper | value:gain on an accepted task: the cap is counted across machines from it

def _line(body, name):
    """The text of the line `name: text` (list and bold marks allowed), else ''."""
    m = re.search(rf"^[ \t>]*(?:[-*][ \t]+)?(?:\*\*)?{name}(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*(.*)$", body or "", re.I | re.M)
    return m.group(1).strip() if m else ""

# a value that only says "there is none": `no`, `n/a`, `none (nice)`, an unfilled `<...>`. "no lane can start" is a real one.
NOTHING = re.compile(r"(?:(?:no|none|nothing|n/?a|tbd|todo|unknown)(?=$|\s*(?:[.,;:(–—]|-(?!\w)))|none\b|no stopper\b|not a stopper\b|nothing (?:stands still|is (?:stuck|blocked))|<[^>]*>$)", re.I)

def _said(body, name):
    """The line's text when it says something, else ''."""
    v = _line(body, name)
    return "" if NOTHING.match(v) or TH.PLACEHOLDER.match(v) else v

_EXTRA = r"(?:alarm|alert|step|setting|flag|gate|switch|timer)s?"
ADDS = re.compile(rf"\b(?:add|create|introduce|new)s?\b[^.\n]{{0,40}}\b{_EXTRA}\b|\b(?:fix|repair|broken|false|noisy)\b[^.\n]{{0,40}}\b{_EXTRA}\b|\b{_EXTRA}\b[^.\n]{{0,40}}\b(?:is |are )?(?:broken|fails|noisy)\b", re.I)
BODY_ADDS = re.compile(rf"(?<!not )(?<!never )(?<!n't )\b(?:add|create|introduce)s?\b[^.\n]{{0,40}}\b{_EXTRA}\b", re.I)
REMOVES = re.compile(r"^\s*(?:remove|delete|drop|retire)\b", re.I)

def adds_complexity(title, body):
    declared = _line(body, "Adds")
    if declared: return not re.match(r"(?:nothing|none|no)\b", declared, re.I)
    if REMOVES.match(title or ""): return False
    return bool(ADDS.search(title or "") or BODY_ADDS.search(body or ""))

def _future_day(text, now):
    m = re.search(r"\b(\d{4}-\d\d-\d\d)\b", text)
    return bool(m) and m.group(1) >= time.strftime("%Y-%m-%d", time.gmtime(now))

def gated(title, body, labels, creator):
    names = set(labels)
    if creator not in GATED_CREATORS or names & FREE_LABELS or TH.GOAL_CHILD.search(body or ""): return False
    return TC.classify({"title": title, "body": body, "labels": sorted(names)}) not in ("hands-off", "owner")

def floor(allowed):
    """#6534: the startable count the daily cap may not starve. 0 allowed workers = no floor."""
    return max(FLOOR_MIN, 2 * allowed) if allowed and allowed > 0 else 0

def short(now=None, runs=None):
    """How many tasks the startable count is under the floor; 0 when unknown. Tasks accepted here since the reading count toward it."""
    now = time.time() if now is None else now
    try:
        s = json.loads((Path(runs or runs_dir()) / "week_fill.json").read_text(encoding="utf-8"))["stock"]
        ts, startable, allowed = float(s["ts"]), int(s["startable"]), int(s["allowed"])
    except (OSError, ValueError, TypeError, KeyError): return 0
    if now - ts > READING_S: return 0
    since = sum(1 for e in _events(runs) if e[1] == "accepted" and e[0] >= ts)
    return max(0, floor(allowed) - startable - since)

# a task parked only by the cap rides along on its list line, so a script can file it again as it was
_MARK = re.compile(r"<!-- cap-parked: (\{[^<>]*\}) -->")

def cap_marker(entry):
    return "<!-- cap-parked: " + json.dumps(entry, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e") + " -->"

def cap_entry(text):
    """The entry of the last marker in `text` (the task's own text may quote one), else None."""
    found = _MARK.findall(text or "")
    try: e = json.loads(found[-1]) if found else None
    except ValueError: return None
    return e if isinstance(e, dict) else None

def judge(title, body, labels, creator, used=0, now=None, short=0):
    """-> None (not gated) or {"verdict": accepted|parked|dropped, "tier": stopper|gain|nice|'', "why": str}. used = tasks accepted in the last 24 h,
    short = how far the startable count is under the floor (#6534). "cap": True marks a task parked only by the daily cap."""
    if not gated(title, body, labels, creator): return None
    now = time.time() if now is None else now
    body = TH.strip_card(body)
    def out(verdict, tier, why): return {"verdict": verdict, "tier": tier, "why": why}
    missing = [n for n, ok in (("Problem", _line(body, "Problem")), ("Gain (quality or speed)", re.search(r"qualit|speed|fast", _line(body, "Gain"), re.I)),
                               ("Measured (a log, a count or an incident, with its number)", TH.MEASURED.search(body))) if not ok]
    if missing: return out("dropped", "", "no value shown: add the line(s) " + ", ".join(f"`{m}:`" for m in missing))
    def heavy(): return adds_complexity(title, body) and not _said(body, "Why not remove")
    weigh = "it adds or repairs an alarm / step / setting: remove it instead, or add `Why not remove: <reason>`"
    if {"P0", "main-red"} & set(labels): return out("accepted", "stopper", "stopper")      # urgent: never held
    if _said(body, "Stopper"): return out("parked", "nice", weigh) if heavy() else out("accepted", "stopper", "stopper")
    times = re.search(r"(?<![#\w.-])(\d+)\s*\+?\s*(?:times\b|x\b|×)", _line(body, "Repeated"), re.I)      # a date or an issue number is no count
    if not (times and int(times[1]) >= MIN_TIMES and re.search(r"\d", _line(body, "Target")) and _future_day(_line(body, "Check date"), now)):
        return out("parked", "nice", f"nice to have: not a stopper and no `Repeated: {MIN_TIMES}+ times` with `Target: <number>` and `Check date: YYYY-MM-DD`")
    if heavy(): return out("parked", "nice", weigh)
    if used >= CAP_DAY and short <= 0: return {**out("parked", "gain", f"the {CAP_DAY} a day are used up"), "cap": True}
    return out("accepted", "gain", "proven gain")

# ---------- the rung (#5712) ----------
def rung_labels(labels, tier, title=""):
    """The labels with the priority that puts the tier on its rung of the ladder (prio_ladder.py): stopper = showstopper (P0 / main-red are rung 1 already),
    gain = P1 or P2, nice = P3. The verdict decides: a showstopper, P1 or P2 the filer gave to a lower tier is taken off."""
    if tier == "stopper": return list(labels) if {"P0", "main-red", "showstopper"} & set(labels) else [*labels, "showstopper"]
    keep = [l for l in labels if l != "showstopper" and l not in TH.PRIOS]
    if tier == "nice": return [*keep, "P3"]
    given = [l for l in labels if l in ("P1", "P2")] or [l for l in TH.priority_for(title, keep) if l != "P3"]
    return [*keep, *(given[:1] or ["P2"])]

def with_reason(body, labels):
    """A showstopper needs a `Reason: <why>` line (express_cap.py): taken from the `Stopper:` line when the filer wrote none."""
    import express_cap
    why = _said(body, "Stopper")
    if "showstopper" not in labels or express_cap.reason_of(body) or not why: return body
    return f"{body.rstrip()}\n\nReason: {why}"

# ---------- the counts ----------
def runs_dir():
    import rundir
    return rundir.runs()

def _events(runs=None):
    try:
        d = json.loads((Path(runs or runs_dir()) / "value_gate.json").read_text(encoding="utf-8"))
        return [e for e in d if isinstance(e, list) and len(e) == 3]
    except (OSError, ValueError, TypeError): return []

def record(verdict, tier, now=None, runs=None):
    now = time.time() if now is None else now
    runs = Path(runs or runs_dir())
    try:
        runs.mkdir(parents=True, exist_ok=True)
        AW.write_text(runs / "value_gate.json", json.dumps([e for e in _events(runs) if now - e[0] < 8 * DAY] + [[now, verdict, tier]]))
    except OSError: pass

def used_today(items, now=None, runs=None):
    """Accepted in the last 24 h: the larger of this machine's log and the `value:` labels on GitHub (other machines)."""
    now = time.time() if now is None else now
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - DAY))
    seen = sum(1 for i in items or [] if str(i.get("created_at") or "") >= since
               and any(str(l.get("name") if isinstance(l, dict) else l).startswith(LABEL) for l in i.get("labels") or []))
    return max(seen, sum(1 for e in _events(runs) if e[1] == "accepted" and now - e[0] < DAY))

def weekly_line(now=None, runs=None):
    now = time.time() if now is None else now
    n = dict.fromkeys(("accepted", "parked", "dropped"), 0)
    for ts, verdict, _ in _events(runs):
        if now - ts < 7 * DAY and verdict in n: n[verdict] += 1
    return "VALUE GATE (7 days): " + ", ".join(f"{k} {v}" for k, v in n.items())
