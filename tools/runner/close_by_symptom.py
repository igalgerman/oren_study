#!/usr/bin/env python3
"""#3338 (epic #3309 topic 3, plan step 5): a retro fix issue closes by SYMPTOM, not by merge. Counts only: no play data, no kid name, no retro text in what is written.
The link is the one that exists: RETRO n (day report) -> `ANSWER n: #ticket` -> the later `SYMPTOM: <the RETRO text> | NOW: .. | COUNT: a -> b` lines. No key in the ticket body.
Judging, over the first TWO nights counted after the ticket closed (= its fix merged): night count 0 = gone; lower than when filed (the first SYMPTOM line's `a`) = better; else still there.
Both nights still there -> the PC step (nightly.py cloud_retro, which runs on the PC watchdog once the day's comment appears; the cloud session stays read-only) reopens the ticket ONCE with the evidence, hands it to the orchestrator (not a lane), counts it on the SCOREBOARD line.
`watched(...)` = the symptoms whose SYMPTOM line the retro keeps writing (prompt in docs/agents/cloud-tasks.md). Pure helpers + `step(io)`; `real_io()` is REST only."""
import re, sys, json, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import retro_answers as RA

NIGHTS = 2
STATE = "close_by_symptom.json"
HAND_LABELS = {"add": ["blocked", "needs-orchestrator"], "remove": ["ready-for-agent", "in-progress"]}    # to the orchestrator, never straight to a lane
SYMLINE = re.compile(r"^\s*SYMPTOM:\s*(.*?)\s*\|\s*NOW:.*?\|\s*COUNT:\s*(\d+)\s*->\s*(\d+)\s*$", re.M | re.I)
ANSWER = re.compile(r"^\s*ANSWER\s+(\d+)\s*:\s*#(\d+)\s*$", re.M | re.I)

def _norm(t): return re.sub(r"\s+", " ", (t or "").strip().lower())
def same(sym, rec):
    a, b = _norm(sym), _norm(rec)
    return bool(a and b) and a == b

def parse_reports(comments):
    """Pure: comment bodies (oldest first) -> [{date, recs [text], syms [(name, before, after)], answers {n: ticket}}]."""
    out = []
    for r in RA.day_reports(comments):
        recs = RA.parse_recs(r["body"])
        inline = {x["n"]: int(m[1]) for x in recs for m in [re.match(r"#(\d+)\s*$", x["answer"])] if m}      # `| ANSWER: #n` at the end of the RETRO line
        out.append({"date": r["date"], "recs": [x["text"] for x in recs],
                    "syms": [(m[1], int(m[2]), int(m[3])) for m in SYMLINE.finditer(r["body"])],
                    "answers": {**inline, **{int(m[1]): int(m[2]) for a in r["answers"] for m in ANSWER.finditer(a)}}})
    return out

def tracked(reports):
    """-> [{ticket, name (the RETRO text), date, n}] for every RETRO line whose ANSWER names a ticket."""
    return [{"ticket": r["answers"][i], "name": t, "date": r["date"], "n": i} for r in reports for i, t in enumerate(r["recs"], 1) if i in r["answers"]]

def _night(base, after): return "gone" if after == 0 else "better" if after < base else "still"

def decide(comments, closed_on):
    """Pure -> [{ticket, name, date, n, status, base, nights [(date, count)]}]. closed_on {ticket: 'YYYY-MM-DD' | None}. status: watching | gone | better | still."""
    reports = parse_reports(comments); res = []
    for t in tracked(reports):
        lines = [(r["date"], b, a) for r in reports if r["date"] > t["date"] for (nm, b, a) in r["syms"] if same(nm, t["name"])]
        base = lines[0][1] if lines else None
        closed = closed_on.get(t["ticket"])
        nights = [(d, a) for d, _, a in lines if closed and d > closed][:NIGHTS]
        if base is None or len(nights) < NIGHTS: status = "watching"
        else:
            v = [_night(base, a) for _, a in nights]
            status = "still" if v == ["still", "still"] else "gone" if nights[-1][1] == 0 else "better"
        res.append({**t, "status": status, "base": base, "nights": nights})
    return res

def watched(comments, closed_on):
    """Pure -> the symptom names the retro must keep a SYMPTOM line for tonight: filed or merged-but-not-yet-judged fixes."""
    return [d["name"] for d in decide(comments, closed_on) if d["status"] == "watching"]

def evidence(d):
    nights = ", ".join(f"{day}: {c}" for day, c in d["nights"])
    return (f"The merged fix did not move the number (#3338): the symptom of RETRO {d['n']} of {d['date']} counted {d['base']} when filed and still counts it on both nights after the merge ({nights}). "
            f"Reopened once; the orchestrator decides what happens next (no new issue, no second reopen).")

def reopened_count(st): return len((st or {}).get("reopened", {}))

def step(io, now=None):
    """The PC step. -> the tickets reopened now. Never raises on an unreadable source (then nothing happens)."""
    now = time.time() if now is None else now
    try:
        comments = io.read_comments()
        if not comments: return []
        st = io.load() or {}; st.setdefault("reopened", {}); done = []
        for d in decide(comments, {t["ticket"]: io.closed_on(t["ticket"]) for t in tracked(parse_reports(comments))}):
            n = d["ticket"]
            if d["status"] != "still" or str(n) in st["reopened"]: continue
            if not io.reopen(n, evidence(d)): continue            # not counted: tried again next tick
            st["reopened"][str(n)] = now; io.save(st); done.append(n)
            io.notify(f"RESULT: fix #{n} was reopened: its symptom did not move on two nights after the merge (#3338). Decide: fix again, split, or accept.")
        return done
    except Exception:
        return []

def real_io():
    """REST io for the PC (nightly.py cloud_retro)."""
    import runner as R, nightly as N, projects
    def api(*a):
        rc, out = R.gh("api", *a); return rc, out
    class IO:
        def read_comments(self):
            st = N.standing_in(N.list_retro_items(rest=True))
            return [c.get("body") or "" for c in N.issue_comments(st["number"])] if st else None
        def closed_on(self, n):
            rc, out = api(f"repos/{R.REPO}/issues/{n}")
            try: i = json.loads(out)
            except ValueError: return None
            return str(i.get("closed_at") or "")[:10] if rc == 0 and i.get("state") == "closed" else None
        def reopen(self, n, text):
            rc1, _ = api("-X", "POST", f"repos/{R.REPO}/issues/{n}/comments", "-f", f"body={text}")
            rc2, _ = api("-X", "PATCH", f"repos/{R.REPO}/issues/{n}", "-f", "state=open")
            for l in HAND_LABELS["remove"]: api("-X", "DELETE", f"repos/{R.REPO}/issues/{n}/labels/{l}")
            api("-X", "POST", f"repos/{R.REPO}/issues/{n}/labels", *[x for l in HAND_LABELS["add"] for x in ("-f", f"labels[]={l}")])
            return rc2 == 0
        def notify(self, text):
            import msg; msg.send("close-by-symptom", "orchestrator", "RESULT", text)
        def load(self):
            try: return json.loads((R.RUNS / STATE).read_text(encoding="utf-8"))
            except (OSError, ValueError): return {}
        def save(self, s):
            (R.RUNS / STATE).parent.mkdir(parents=True, exist_ok=True); (R.RUNS / STATE).write_text(json.dumps(s), encoding="utf-8")
    return IO()

def count_now():
    """-> reopened tickets so far (the SCOREBOARD number), None when unreadable."""
    try: return reopened_count(real_io().load())
    except Exception: return None

if __name__ == "__main__":
    print("reopened:", step(real_io()))
