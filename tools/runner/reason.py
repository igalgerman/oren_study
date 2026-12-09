"""#2747: the real reason a runner pass starts nothing, as a CODE saved with the pass (.runs/pass.json, via dot_snapshot.write_pass).
classify() is pure (first matching branch wins); saved()/alarm_why() read the saved code back for the stall alarms (starve_tick)."""
import json, time
from pathlib import Path

MAX_AGE_S = 30 * 60      # a saved reason older than this is not a reason

def classify(gv, ready, refused, skipped, disk, dead, pause, pc_busy, core_full):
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
    return out("GOV-LANES", gv.get("why") or "no free lane")

def saved(runs, now=None):
    """-> (code, [issues]) of the last pass that started nothing; ('', []) when none, started, or older than MAX_AGE_S."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        if (time.time() if now is None else now) - d.get("at", 0) > MAX_AGE_S: return "", []
        return str(d.get("code") or ""), [int(n) for n in d.get("issues") or []]
    except (OSError, ValueError, TypeError): return "", []

def alarm_why(runs, fallback=""):
    """The reason text of a stall alarm: the saved code (+ issues) when the last pass saved one, else the fallback."""
    code, iss = saved(runs)
    if not code: return fallback
    return code + (": " + " ".join(f"#{n}" for n in iss[:5]) if iss else "")

def refine(runs, refusal):
    """#2747: the SOS stall alarm's refusal: the runner's live code, or, when it only knows 'other', the saved pass reason (PR-WAIT, STALE-SESSION, ...)."""
    return alarm_why(runs, refusal) if refusal == "other" else refusal
