"""#2747: the real reason a runner pass starts nothing, as a CODE saved with the pass (.runs/pass.json, via dot_snapshot.write_pass).
classify() is pure (first matching branch wins); saved()/alarm_why() read the saved code back for the stall alarms (starve_tick)."""
import json, time
from pathlib import Path

MAX_AGE_S = 15 * 60      # #3136: a saved reason older than the starved window (starve.STARVE_MIN) is not a reason

def classify(gv, ready, refused, skipped, disk, dead, pause, pc_busy, core_full, busy=None):
    """-> {code, text, issues}. refused = {issue: 'pr-wait'|'stale-session'} (issues dropped by the start checks)."""
    gv = gv or {}
    iss = sorted(refused)
    def out(code, text): return {"code": code, "text": text, "issues": iss}
    if disk: return out("DISK", disk)
    if skipped: return out("GH-REFUSED", "; ".join(f"step {s} skipped (GitHub read refused)" for s in skipped))
    if pause: return out("CLOUD-PAUSE", pause)
    if dead: return out("DEAD-SESSIONS", dead)
    if gv.get("stop"): return out("GOV-STOP", gv.get("why") or "governor stop")
    if pc_busy and not refused: return out("PC-LOAD", "PC load: no local start")
    kinds = set(refused.values())
    if kinds == {"pr-wait"}: return out("PR-WAIT", "ready issues wait on their PR: " + " ".join(f"#{n}" for n in iss))
    if "start-guard" in kinds: return out("START-GUARD", "the start guard refused: " + " ".join(f"#{n}" for n in iss))
    if "stale-session" in kinds: return out("STALE-SESSION", "ready issues have a fresh branch or live session: " + " ".join(f"#{n}" for n in iss))
    if core_full: return out("CORE-FULL", "core limit full: only core issues are ready")
    if not ready: return out("NO-READY", "no ready issue")
    lanes = gv.get("lanes")
    if busy is not None and isinstance(lanes, int) and lanes > busy:      # #3206: a free lane, ready work and no refusal recorded: say so, never the generic "no free lane"
        return out("NO-START", f"{lanes} lane(s) allowed, {busy} working, {ready} ready issue(s) and no refusal recorded, yet nothing started (unexplained: check the start path)")
    return out("GOV-LANES", gv.get("why") or "no free lane")

def pc_blocks(pc_busy, local_lanes, cloud_lanes):
    """#3136: PC load is the reason only when it stopped a LOCAL start that was wanted: local lanes exist and no cloud lane could have taken the work."""
    return bool(pc_busy) and local_lanes > 0 and cloud_lanes <= 0

def age_s(runs, now=None):
    """#3136: seconds since the last runner pass wrote pass.json; None when there is no file."""
    try: return max(0, (time.time() if now is None else now) - json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8")).get("at", 0))
    except (OSError, ValueError, TypeError, AttributeError): return None

def saved(runs, now=None):
    """-> (code, [issues]) of the last pass that started nothing; ('', []) when none, started, or older than MAX_AGE_S."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        if (time.time() if now is None else now) - d.get("at", 0) > MAX_AGE_S: return "", []
        return str(d.get("code") or ""), [int(n) for n in d.get("issues") or []]
    except (OSError, ValueError, TypeError): return "", []

def alarm_why(runs, fallback="", now=None):
    """The reason text of a stall alarm. #3136: no pass for 15+ min -> 'no runner pass for N min' (never an old reason); else the saved code (+ issues) with its age."""
    age = age_s(runs, now)
    if age is not None and age >= MAX_AGE_S: return f"no runner pass for {int(age // 60)} min"
    code, iss = saved(runs, now)
    if not code: return fallback
    return code + (": " + " ".join(f"#{n}" for n in iss[:5]) if iss else "") + f" (saved {int((age or 0) // 60)} min ago)"

def refine(runs, refusal):
    """#2747: the SOS stall alarm's refusal: the runner's live code, or, when it only knows 'other', the saved pass reason (PR-WAIT, STALE-SESSION, ...)."""
    return alarm_why(runs, refusal) if refusal == "other" else refusal
