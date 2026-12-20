"""#4827 (part of #4788): where an observer finding goes. Wake only for P0 / SOS; everything else is told ONCE.
- P0 / SOS finding: wakes the orchestrator at once (tell).
- Any other finding: if an open tracked issue for it exists (title marker [observer-finding <key>]) it is dropped; else ONE issue is filed
  (tools/file.py through observer_streak.LiveIO.create, which dedups) and it counts on the board.
- The orchestrator gets ONE board line with the counts (notes.board), never a wake.
io: tell(text) wake / find_open(marker) -> n or 0 / create(title, body, labels) -> n or 0 / board(text). Pure apart from io."""
import re

P0 = re.compile(r"\bP0\b|\bSOS\b")

def is_p0(finding): return bool(P0.search(finding or ""))

def key(finding):
    import observer_streak as S
    return S.item(finding) or S.text_key(finding)

def marker(k): return f"[observer-finding {k}]"

def route(findings, io, feed=""):
    """-> {"wake": [...], "filed": [(key, n)], "tracked": [keys], "failed": [keys]}"""
    import scrub
    out = {"wake": [], "filed": [], "tracked": [], "failed": []}
    for f in findings or []:
        if is_p0(f): out["wake"].append(f); continue
        k = key(f)
        if io.find_open(marker(k)): out["tracked"].append(k); continue
        n = io.create(scrub.scrub(f"Observer finding {marker(k)}: {re.sub(r'^OBSERVER:\s*', '', f)[:70]}"),
                      scrub.scrub(f"The AI observer reported (told once; it is not told again while this issue is open):\n\n{f}\n\n{feed}\n\nClose this issue when the problem is fixed."), [])
        (out["filed"].append((k, n)) if n else out["failed"].append(k))
    if out["wake"]: io.tell("AI OBSERVER (P0/SOS, wake):\n" + "\n".join(out["wake"]))
    if out["filed"] or out["tracked"] or out["failed"]:
        io.board(f"OBSERVER round: {len(out['filed'])} new tracked issue(s) {' '.join('#' + str(n) for _, n in out['filed'])}, "
                 f"{len(out['tracked'])} already tracked, {len(out['failed'])} not filed")
    return out

class LiveIO:
    """Real: issue filing and the marker search from observer_streak.LiveIO, the board file from notes.py, the wake from the given tell."""
    def __init__(self, tell):
        import observer_streak as S
        self._s = S.LiveIO(); self._tell = tell
    def find_open(self, mk): return self._s.find_open(mk)
    def create(self, title, body, labels): return self._s.create(title, body, labels)
    def tell(self, text): self._tell(text)
    def board(self, text):
        import notes; notes.board(text)
