"""Worker-end grace helpers (#4870; #4912 split: moved out so runner.py stays under its ceiling). runner.py re-exports every name here
(`from runner_grace import *`). Runner names (config, log, remote, usage_monitor) are read through _R() at call time, so a fake set on
runner reaches this code (test_runner_split.py checks it)."""
import re, sys

def _R(): return sys.modules["runner"]

__all__ = ['log_fix_first', '_skills_evidence', 'token_grace']

def log_fix_first(lines, said=[()]):
    """#4694: the fix-first decision lines, logged once per decision (#4870: not again on every start pass while the same fix round waits; `said` = the last one)."""
    key = tuple(re.sub(r"waited \d+ min", "waited", l) for l in lines)      # #6823: the growing minutes are no new decision
    for l in (lines if key != said[0] else ()): _R().log_line(f"{_R().now()} {l}")
    said[0] = key

def _skills_evidence(comments):
    """#4870: do these run comments say anything about the skills used? A SKILLS-USED line, or a TOKENS line (the worker's last comment: no SKILLS-USED = used nothing)."""
    return any("SKILLS-USED" in str(b) for b in comments or []) or bool(_R().usage_monitor.parse_tokens(comments or []))

def token_grace(st, get_status, sleep, clock, grace_s=None, poll_s=30):
    """#4884: give a completed run time to post a missing TOKENS line, including quiet PRs and runs closed or merged under it.
    Keep the original outcome and any SKILLS-USED evidence (#5177)."""
    R = _R()
    grace_s = min(R.TOKEN_GRACE_S if grace_s is None else grace_s, R.TOKEN_GRACE_CAP_S)    # #4976: capped
    comments = st.get("comments") or [st.get("body") or ""]
    if grace_s <= 0 or st.get("state") not in ("done", "stuck", "ended") or R.usage_monitor.parse_tokens(comments):
        return st
    end = clock() + grace_s
    for _ in range(-int(-grace_s // poll_s)):                    # bounded by polls: a frozen clock cannot hang it
        if clock() >= end: break
        sleep(max(1, min(poll_s, end - clock())))                # #4976: the last sleep ends at the cap, not up to poll_s past it
        try: new = get_status()
        except Exception: continue
        comments = new.get("comments") or [new.get("body") or ""]
        if R.usage_monitor.parse_tokens(comments):
            return {**st, "comments": comments}
        if _skills_evidence(comments): st = {**st, "comments": comments}     # #5177: TOKENS may still come
    return st
