"""#4344 part 2A: the skeptic. Run: python3 tools/runner/test_skeptic.py
Checks of design section 16, part 2A. A fake claude and fake clocks only; never the real model, gh or the owner channel."""
import json, os, subprocess, sys, tempfile, time
RUNS = tempfile.mkdtemp(prefix="runs-test-")
os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import skeptic as S, task_class as TC

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

NOW = 1_800_000_000
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
GOOD = "## Acceptance\n- [ ] the button shows the count. Test: `tools/runner/test_x.py`.\n- [ ] one more checkable point.\nOut of scope: x"
WORDS = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda omicron sigma tau upsilon phi chi psi omega".split()
def issue(n, title=None, labels=("creator:agent", "pack", "P2"), body=GOOD, age_min=3, author="x"):
    title = title or f"Add the {WORDS[n % 19]} counter to screen {n} for {WORDS[(n * 7) % 19]}"
    return {"number": n, "title": title, "body": body, "labels": [{"name": l} for l in labels], "createdAt": iso(NOW - age_min * 60), "author": {"login": author}}
def cache(*issues, closed=(), prs=()): return {"open": list(issues), "closed": list(closed), "prs": list(prs)}
def rd(): return tempfile.mkdtemp(prefix="sk-")

class Fake:
    """A fake model: calls recorded; answers PASS to every task unless a script says otherwise."""
    def __init__(self, answer=None, ok=True): self.calls, self.answer, self.ok = [], answer, ok
    def __call__(self, text):
        self.calls.append(text)
        if not self.ok: return False, "timeout after 60 s"
        nums = [int(x) for x in __import__("re").findall(r"--- task (\d+) ", text)]
        return True, (self.answer(nums, text) if self.answer else "\n".join(f"PASS task {n}: needed; no twin; done is checkable." for n in nums))

# ---- call shape: Sonnet, medium, no tools, 60 seconds ----
cmd = S.command()
check("Sonnet medium no tools", "sonnet" in cmd and "medium" in cmd and cmd[cmd.index("--tools") + 1] == "" and S.TIMEOUT_S == 60, cmd)
check("constants", (S.MODEL, S.EFFORT, S.MAX_CAND) == ("sonnet", "medium", 5))

# ---- 1. one call for all new issues of a tick; an owner order gets its own call at once ----
r = rd(); f = Fake()
c = cache(issue(1), issue(2), issue(3), issue(4, labels=("owner-order", "creator:owner", "pack", "P1"), title="Owner order: show the missions"))
out = S.tick(NOW, r, ask_fn=f, cache=c, mode="on")
check("two calls: one shared, one owner", out and out["calls"] == 2 and len(f.calls) == 2, out)
shared = [t for t in f.calls if "--- task 1 " in t]
check("the shared call holds the three ordinary issues", shared and all(f"--- task {n} " in shared[0] for n in (1, 2, 3)) and "--- task 4 " not in shared[0])
own = [t for t in f.calls if "--- task 4 " in t]
check("the owner order has its own call", own and "--- task 1 " not in own[0])
lines = [d for d in S.read_log(r) if d.get("issue")]
check("one line per issue with its fingerprint", sorted(d["issue"] for d in lines) == [1, 2, 3, 4] and all(len(d["fp"]) == 16 and d["result"] == "PASS" for d in lines), lines)
check("a second tick asks nothing new", S.tick(NOW + 60, r, ask_fn=Fake(), cache=c, mode="on")["calls"] == 0)
check("off: no call at all", S.tick(NOW, rd(), ask_fn=Fake(), cache=c, mode="off") is None)

# ---- 2. bad output means no line; no ASK result ----
r2 = rd(); fb = Fake(lambda nums, t: "I think this is fine.\nASK task 1: what do you mean?\nFLAG task 1 NOPE: x\nPASS task 999: other")
S.tick(NOW, r2, ask_fn=fb, cache=cache(issue(1)), mode="on")
check("garbage gives no line", not [d for d in S.read_log(r2) if d.get("issue")])
check("parse: only PASS or FLAG, only the asked tasks", S.parse("PASS task 5: ok\nFLAG task 6 Q2: twin\nASK task 5: x\nFLAG task 7 Q9: x\nPASS task 8: x", {5, 6, 7}) == {5: {"result": "PASS", "code": "", "owner": False, "text": "ok"}, 6: {"result": "FLAG", "code": "Q2", "owner": False, "text": "twin"}})
check("a dead model leaves no line and no raise", S.tick(NOW, rd(), ask_fn=Fake(ok=False), cache=cache(issue(1)), mode="on")["ok"] == 0)
def boom(t): raise RuntimeError("model exploded")
check("a raising model never raises out of tick", S.tick(NOW, rd(), ask_fn=boom, cache=cache(issue(1)), mode="on") is None)

# ---- 3. at most 5 candidates; the facts: a near twin, a stale alarm issue, an uncheckable point are flagged; a clear small task passes ----
many = [issue(100 + k, title="Show the home screen missions list", body="## Acceptance\n- [ ] x\nsee tools/runner/shared.py") for k in range(9)]
w = S.world_from_cache(cache(*many), NOW)
fa = S.facts({**issue(1, title="Show the home screen missions list", body="## Acceptance\n- [ ] x\nsee tools/runner/shared.py"), "labels": ["creator:agent", "pack"]}, w, NOW)
check("at most 5 candidates", len(fa["candidates"]) == 5, len(fa["candidates"]))
w2 = S.world_from_cache(cache(issue(50, title="Add a rolling list per area for follow-ups")), NOW)
twin = S.facts({**issue(51, title="Add a rolling list per area for follow ups"), "labels": ["creator:agent", "pack"]}, w2, NOW)
check("a near twin is flagged Q2 by script", ("Q2" in [c for c, _ in twin["script_flags"]]) and twin["candidates"][0]["kind"] == "twin", twin)
w3 = S.world_from_cache(cache(), NOW); w3["still_true"] = {60: False}
stale = S.facts({**issue(60, title="Seen on day 9: alarm X"), "labels": ["creator:alarm", "pack"]}, w3, NOW)
check("a stale alarm issue is flagged Q1", "Q1" in [c for c, _ in stale["script_flags"]], stale["script_flags"])
vague = S.facts({**issue(61, body="## Acceptance\n- [ ] it works well on the phone\n"), "labels": ["creator:agent", "pack"]}, w3, NOW)
check("an uncheckable point is flagged READY", "READY" in [c for c, _ in vague["script_flags"]], vague["script_flags"])
clear = S.facts({**issue(62), "labels": ["creator:agent", "pack", "P2"]}, w3, NOW)
check("a clear small task has no script flag", clear["script_flags"] == [], clear["script_flags"])
big = S.facts({**issue(63, body="## Acceptance\n" + "".join(f"- [ ] point {k}\n" for k in range(9))), "labels": ["creator:agent", "pack"]}, w3, NOW)
check("more than 7 points = SIZE", "SIZE" in [c for c, _ in big["script_flags"]])
check("no lane label = TAGS", "TAGS" in [c for c, _ in S.facts({**issue(64), "labels": ["creator:agent"]}, w3, NOW)["script_flags"]])
# end to end: a near twin is flagged even when the model says PASS; a clear task passes
r3 = rd(); fp3 = Fake()
S.tick(NOW, r3, ask_fn=fp3, cache=cache(issue(50, title="Add a rolling list per area for follow-ups"), issue(51, title="Add a rolling list per area for follow ups"), issue(62, title="A clear and quite different small task")), mode="on")
res = {d["issue"]: d for d in S.read_log(r3) if d.get("issue")}
check("end to end: the near twin is flagged although the model passed it", res[51]["result"] == "FLAG" and res[51]["code"] == "Q2" and res[51]["source"] == "script", res.get(51))
check("end to end: a clear small task passes", res[62]["result"] == "PASS", res.get(62))
check("the prompt carries the candidates", any("twin" in t and "#50" in t for t in fp3.calls))

# ---- 4. an owner order: one comment, flag carries OWNER, never held, hint line for the worker ----
r4 = rd(); posted = []
fo = Fake(lambda nums, t: f"FLAG task {nums[0]} Q2 OWNER: would undo the change merged on 12 Dec that limits the home screen to 3 missions.")
S.tick(NOW, r4, ask_fn=fo, cache=cache(issue(7, labels=("owner-order", "creator:owner", "pack", "P1"), title="Show all missions")), mode="on", comment=lambda n, t: posted.append((n, t)))
d = S.line_for(7, r4)
check("owner flag carries OWNER and the group", d and d["result"] == "FLAG" and d["owner"] and d["group"] == "owner" and d["doubtful"], d)
check("one comment on the owner order", len(posted) == 1 and posted[0][0] == 7 and "Q2 OWNER" in posted[0][1], posted)
h = S.hint_for(7, r4)
check("the worker gets one hint line", h.startswith("Skeptic hint (owner order") and "\n" not in h, h)
check("an ordinary flag gives no hint", S.hint_for(51, r3) == "")
# reversible doubt = ASSUMED, in the action log
r5 = rd(); posted5 = []
fa5 = Fake(lambda nums, t: f"PASS task {nums[0]}: needed. ASSUMED: take the newer wish and keep 3 missions as the default.")
S.tick(NOW, r5, ask_fn=fa5, cache=cache(issue(8, labels=("owner-order", "creator:owner", "pack", "P1"))), mode="on", comment=lambda n, t: posted5.append(t))
import hygiene_log
acts = hygiene_log.read(0, Path(RUNS) / hygiene_log.NAME)
check("ASSUMED goes to the issue and the action log", any("ASSUMED:" in t for t in posted5) and any("ASSUMED:" in a["why"] and a["owner_task"] and a["issue"] == 8 for a in acts), (posted5, acts))
check("an ASSUMED doubt is a PASS, not a flag", S.line_for(8, r5)["result"] == "PASS")

# ---- 5. hands-off: no call and no flag ----
r6 = rd(); f6 = Fake()
hands = [issue(20, labels=("owner-order", "game", "pack")), issue(21, body=GOOD + "\nsecurity hole in the proxy"), issue(22, title="Lower the paid limit"), issue(23, body=GOOD + "\nthe kid's play data")]
out6 = S.tick(NOW, r6, ask_fn=f6, cache=cache(*hands), mode="on")
check("hands-off tasks get no call", f6.calls == [] and out6["calls"] == 0, f6.calls)
check("hands-off tasks get no line, so no flag", not [d for d in S.read_log(r6) if d.get("issue")])

# ---- 6. calls are logged per caller in the headless usage log ----
import usage_entities as UE
class P: returncode = 0; stdout = json.dumps({"result": "PASS task 1: ok", "usage": {"input_tokens": 100, "output_tokens": 20}, "total_cost_usd": 0.01}); stderr = ""
seen = []
S.RUN = lambda cmd, **kw: (seen.append((cmd, kw)), P())[1]
ok, text = S.ask("prompt")
S.RUN = subprocess.run
check("ask returns the reply text", ok and text == "PASS task 1: ok", text)
check("the call used a 60 s timeout and no tools", seen and seen[0][1]["timeout"] == 60 and seen[0][0][seen[0][0].index("--tools") + 1] == "")
starts = [json.loads(l) for l in (Path(RUNS) / "headless_starts.jsonl").read_text().splitlines()]
check("logged per caller in headless_starts.jsonl", any(s["entity"] == "skeptic" and s["model"] == "sonnet" for s in starts), starts)
rows = [r_ for r_ in UE.headless_rows(0) if r_["entity"] == "skeptic"]
check("usage recorded in the headless usage log", rows and rows[0]["tokens"] >= 100, rows)
class Slow(P): pass
def timeout(cmd, **kw): raise subprocess.TimeoutExpired(cmd, 60)
S.RUN = timeout; ok2, why = S.ask("p"); S.RUN = subprocess.run
check("a timeout is a failed call, not a raise", not ok2 and "timeout" in why)

# ---- 7. over 20 percent of a day's new issues with no line: ONE alarm ----
r7 = rd(); sent = []
(Path(r7) / S.STATE).write_text(json.dumps({"since": NOW - 3 * 3600}))
six = [issue(30 + k, age_min=30) for k in range(6)]
dead = Fake(ok=False)
S.tick(NOW, r7, ask_fn=dead, cache=cache(*six), mode="on", send=lambda subj, t: sent.append((subj, t)))
check("20 percent with no line: ONE alarm", len(sent) == 1 and "HYGIENE" in sent[0][1] and "Owner:" in sent[0][1], sent)
S.tick(NOW + 600, r7, ask_fn=dead, cache=cache(*six), mode="on", send=lambda subj, t: sent.append((subj, t)))
check("not a second alarm the same day", len(sent) == 1)
r7b = rd(); sent2 = []; (Path(r7b) / S.STATE).write_text(json.dumps({"since": NOW - 3 * 3600}))
S.tick(NOW, r7b, ask_fn=Fake(), cache=cache(*six), mode="on", send=lambda subj, t: sent2.append(t))
check("lines present: no alarm", not sent2)

# ---- 8. a flag rate over 30 percent for 3 days cuts the skeptic to owner orders and script-flagged issues ----
r8 = rd()
DAYS = 86400
with open(Path(r8) / S.LOG, "w") as fh:
    for k in (1, 2, 3):
        for j in range(10):
            fh.write(json.dumps({"ts": NOW - k * DAYS + j, "issue": 1000 * k + j, "result": "FLAG" if j < 5 else "PASS", "code": "Q3" if j < 5 else "", "group": "ordinary", "text": "x"}) + "\n")
S.tick(NOW, r8, ask_fn=Fake(), cache=cache(), mode="on")          # the guard runs at the end of a tick and writes the cut
f8 = Fake()
c8 = cache(issue(70), issue(71, labels=("owner-order", "creator:owner", "pack", "P1")), issue(72, labels=("creator:agent",)))      # 72: no lane label = script-flagged
S.tick(NOW + 60, r8, ask_fn=f8, cache=c8, mode="on")
st8 = json.loads((Path(r8) / S.STATE).read_text())
check("3 days over 30 percent: narrowed for 7 days", st8.get("narrow_until", 0) > NOW + 6 * DAYS, st8)
asked = sorted(int(x) for t in f8.calls for x in __import__("re").findall(r"--- task (\d+) ", t))
check("narrowed: owner orders and script-flagged only", asked == [71, 72], asked)
os.environ["HYGIENE_SKEPTIC"] = "on"
check("mode_now says narrow", S.mode_now(NOW + 60, r8) == "narrow" and S.mode_now(NOW + 8 * DAYS, r8) == "full")
os.environ.pop("HYGIENE_SKEPTIC")
r8b = rd()
with open(Path(r8b) / S.LOG, "w") as fh:
    for k in (1, 2, 3):
        for j in range(10): fh.write(json.dumps({"ts": NOW - k * DAYS + j, "issue": 1000 * k + j, "result": "FLAG" if (j < 5 and k < 3) else "PASS", "group": "ordinary", "text": "x"}) + "\n")
S.tick(NOW, r8b, ask_fn=Fake(), cache=cache(issue(73)), mode="on"); S.tick(NOW + 60, r8b, ask_fn=Fake(), cache=cache(issue(73)), mode="on")
check("one quiet day: not narrowed", json.loads((Path(r8b) / S.STATE).read_text()).get("narrow_until", 0) == 0)

# ---- 9. over 20 percent of 20 owner orders doubtful: owner orders flagged only on script-found conflicts ----
r9 = rd()
with open(Path(r9) / S.LOG, "w") as fh:
    for j in range(20): fh.write(json.dumps({"ts": NOW - 3600 - j, "issue": 5000 + j, "result": "FLAG", "code": "Q2", "group": "owner", "doubtful": j < 6, "text": "x"}) + "\n")
f9 = Fake(lambda nums, t: f"FLAG task {nums[0]} Q3 OWNER: no measurable gain.")
S.tick(NOW, r9, ask_fn=f9, cache=cache(issue(80, labels=("owner-order", "creator:owner", "pack", "P1"))), mode="on")
check("narrowed owner flags: the model's own doubt becomes a PASS", S.line_for(80, r9)["result"] == "PASS", S.line_for(80, r9))
check("the nightly note says so", "only on script-found conflicts" in S.note(NOW + 10, r9), S.note(NOW + 10, r9))

# ---- 10. the nightly HYGIENE note: calls, tokens, pass and flag counts, flags on owner tasks ----
os.environ["HYGIENE_SKEPTIC"] = "on"
n10 = S.note(NOW + 60, r4)
check("note: calls, tokens, pass, flag, owner flags", all(w in n10 for w in ("calls", "tokens", "pass", "flag", "flags on owner tasks")) and "1 flags on owner tasks" in n10, n10)
os.environ.pop("HYGIENE_SKEPTIC"); check("note empty when off and never ran", S.note(NOW, rd()) == "")

# ---- 11. no owner card, question or message: static and live ----
src = (HERE / "skeptic.py").read_text(encoding="utf-8")
check("skeptic imports no owner channel", not any(f"import {m}" in src for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo", "owner_action", "msg", "dot_")))
import importlib
poisoned = []
for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo"):
    try: mod = importlib.import_module(m)
    except Exception: continue
    for name in dir(mod):
        fn = getattr(mod, name)
        if callable(fn) and not name.startswith("_") and getattr(fn, "__module__", "") == m: setattr(mod, name, lambda *a, _n=f"{m}.{name}", **k: poisoned.append(_n))
S.tick(NOW, rd(), ask_fn=Fake(lambda nums, t: "\n".join(f"FLAG task {n} Q2 OWNER: x" for n in nums)), cache=cache(issue(90, labels=("owner-order", "creator:owner", "pack")), issue(91)), mode="on", comment=lambda n, t: None)
check("the owner channel is never called", not poisoned, poisoned)
check("the skeptic never holds anything", "refuse" not in src and "REFUSED" not in src)

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
