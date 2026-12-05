#!/usr/bin/env python3
"""#2440 the Factory delivers a finished report into the PRIVATE Slack channel (the Dot has no plain HTTPS GET; owner rule 5 Dec: kid data OK in private Slack, never GitHub).
deliver(report_id, text, post, read_back, state, scan=None, retries=2, save=None):
- state is a dict (the bridge's persisted state; `save()` is called after a change);
- text is cut into numbered parts `REPORT <id> part N of M` (no cut, no limit on M), each <= CAP characters;
- a part the privacy scan blocks is NOT posted and NOT dropped silently: a `BLOCKED` line lists part number + reason (never the text);
- every post is read back (read_back() -> list of message texts); only missing parts are retried (`retries` extra rounds);
- not complete -> one `INCOMPLETE` line listing missing and blocked parts, and NO receipt; complete -> one `RECEIPT` line;
- one `READY` notification per report and one receipt, kept by a marker per report in `state`: a second send posts nothing.
The channel must be the verified private one (slack_bridge data_ok, #2425); the caller passes post/read_back bound to it. Play data stays out of GitHub: only the status dict goes back."""
import re
CAP = 900

def _split(text, room):
    chunks, cur = [], ""
    for line in str(text).replace("\r", "").split("\n"):
        while len(line) > room:
            if cur: chunks.append(cur); cur = ""
            chunks.append(line[:room]); line = line[room:]
        if cur and len(cur) + 1 + len(line) > room: chunks.append(cur); cur = line
        else: cur = f"{cur}\n{line}" if cur else line
    if cur or not chunks: chunks.append(cur)
    return chunks

def build_parts(report_id, text):
    room = CAP - len(f"REPORT {report_id} part 99999 of 99999\n")
    ch = _split(text, room); n = len(ch)
    return [f"REPORT {report_id} part {i} of {n}\n{c}" for i, c in enumerate(ch, 1)]

def deliver(report_id, text, post, read_back, state, scan=None, retries=2, save=None):
    rid = re.sub(r"[^\w.-]", "_", str(report_id))
    st = state.setdefault(rid, {})
    save = save or (lambda: None)
    if st.get("receipt"): return {"status": "already", "parts": st.get("parts", 0), "missing": [], "blocked": []}
    parts = build_parts(rid, text); n = len(parts)
    blocked = [(i, w) for i, w in ((i, scan(p) if scan else None) for i, p in enumerate(parts, 1)) if w]
    bset = {i for i, _ in blocked}
    st["parts"] = n
    if not st.get("ready"):
        try: post(f"REPORT {rid} READY: {n} part(s) in this private channel"); st["ready"] = True; save()
        except Exception: pass                          # not marked: the next send notifies again
    def seen():
        try: return set(read_back())
        except Exception: return set()
    have = seen()
    missing = [i for i in range(1, n + 1) if i not in bset and parts[i - 1] not in have]
    for _ in range(retries + 1):
        if not missing: break
        for i in missing:
            try: post(parts[i - 1])
            except Exception: pass
        have = seen(); missing = [i for i in missing if parts[i - 1] not in have]
    if not missing and not blocked:
        post(f"REPORT {rid} RECEIPT: all {n} part(s) read back"); st["receipt"] = True; save()
        return {"status": "delivered", "parts": n, "missing": [], "blocked": []}
    for i, why in blocked: post(f"REPORT {rid} part {i} of {n} BLOCKED: {why}")
    post(f"REPORT {rid} INCOMPLETE: missing {missing or 'none'}; blocked {[i for i, _ in blocked] or 'none'}; no receipt")
    save()
    return {"status": "incomplete", "parts": n, "missing": missing, "blocked": blocked}
