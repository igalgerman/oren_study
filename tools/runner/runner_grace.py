"""Worker-end grace helpers (#4870; #4912 split: moved out so runner.py stays under its ceiling). runner.py re-exports every name here
(`from runner_grace import *`). Runner names (config, log, remote, usage_monitor) are read through _R() at call time, so a fake set on
runner reaches this code (test_runner_split.py checks it)."""
import sys

def _R(): return sys.modules["runner"]

__all__ = ['log_fix_first', '_skills_evidence', 'token_grace']

def log_fix_first(lines, said=[()]):
    """#4694: the fix-first decision lines, logged once per decision (#4870: not again on every start pass while the same fix round waits; `said` = the last one)."""
    for l in (lines if tuple(lines) != said[0] else ()): _R().log_line(f"{_R().now()} {l}")
    said[0] = tuple(lines)

def _skills_evidence(comments):
    """#4870: do these run comments say anything about the skills used? A SKILLS-USED line, or a TOKENS line (the worker's last comment: no SKILLS-USED = used nothing)."""
    return any("SKILLS-USED" in str(b) for b in comments or []) or bool(_R().usage_monitor.parse_tokens(comments or []))

def token_grace(st, get_status, sleep, clock, grace_s=None, poll_s=30):
    """#4884: a run ended by the quiet-PR rule (remote.BY_PR: it posted no RESULT yet, it may still be running its last checks) gets grace_s to post its
    TOKENS line before its run line is written, else that line is a model call with no tokens (the 2 of 2 zero-token first builds on 20 Dec).
    #2051: 'ended' too (closed / merged under it).
    -> st, with the newer comments when a TOKENS or SKILLS-USED line came (#4870); unchanged when none came, when the run ended neither way, or when the status cannot be read."""
    R = _R()
    grace_s = min(R.TOKEN_GRACE_S if grace_s is None else grace_s, R.TOKEN_GRACE_CAP_S)    # #4976: capped
    if grace_s <= 0 or (st.get("state") != "ended" and R.remote.BY_PR not in str(st.get("line") or "")) or R.usage_monitor.parse_tokens(st.get("comments") or []): return st
    end = clock() + grace_s
    for _ in range(-int(-grace_s // poll_s)):                    # bounded by polls: a frozen clock cannot hang it
        if clock() >= end: break
        sleep(max(1, min(poll_s, end - clock())))                # #4976: the last sleep ends at the cap, not up to poll_s past it
        try: new = get_status()
        except Exception: continue
        if _skills_evidence(new.get("comments")): return {**st, "comments": new["comments"]}
    return st
