"""#6188 the weekly read of model grades (site_grades.py) against a fake MCP server on localhost: requests, checks, bounds, the Opus check, undo, the 14-day alarm. No real network."""
import os; os.environ["OREN_TEST"] = "1"
import copy, http.server, json, sys, tempfile, threading, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import providers as P, site_grades as S

fails = []
def check(ok, what):
    if not ok: fails.append(what); print("FAIL:", what)

RAW = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
C = {**RAW, "site_grades": {**RAW["site_grades"], "author_ok": "2026-12-30"}, "model_pins": {}}
NOW, DAY = 1_800_000_000.0, 86400
START = C["grades"]["start"]
def tmp(): return Path(tempfile.mkdtemp())

# ---- the fake server: refuses what an MCP server over HTTP refuses
SITE = {"claude": "Claude Code", "codex": "Codex"}
NAME = {"opus": "Claude Opus 5.6", "sonnet": "Claude Sonnet 5.6", "sol": "GPT-6.2 Sol", "astra": "gpt-6.3-astra"}
def rows(field="score", **change):
    out = []
    for key, v in START.items():
        m, e = key.split(".")
        if m in NAME: out.append({"model": NAME[m], "effort": e, "harness": SITE["claude" if m in ("opus", "sonnet") else "codex"], field: change.get(key.replace(".", "_"), v if field == "score" else 10)})
    return out + [{"model": "Other 1", "effort": "high", "harness": "Elsewhere", field: 50}]
class Fake(http.server.BaseHTTPRequestHandler):
    grades, usage, seen, sse, mode = rows(), rows("usage"), [], False, ""
    def log_message(self, *a): pass
    def say(self, code, body=None, **h):
        data = b"" if body is None else json.dumps(body).encode()
        if body is not None and Fake.sse: data = b"event: message\ndata: " + data + b"\n\n"
        self.send_response(code); self.send_header("Content-Type", "text/event-stream" if Fake.sse else "application/json"); self.send_header("Content-Length", str(len(data)))
        for k, v in h.items(): self.send_header(k.replace("_", "-"), v)
        self.end_headers(); self.wfile.write(data)
    def do_GET(self): Fake.seen.append({"path": self.path, "method": "GET"}); self.say(405)
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); Fake.seen.append({"path": self.path, "method": "POST", "headers": dict(self.headers), "body": q})
        accept = self.headers.get("Accept", "")
        if "application/json" not in accept or "text/event-stream" not in accept: return self.say(406)
        if self.headers.get("Content-Type") != "application/json": return self.say(415)
        if Fake.mode == "down": return self.say(503)
        if Fake.mode == "moved": return self.say(302, Location="/login")
        if q["method"] == "initialize":
            if not {"protocolVersion", "capabilities", "clientInfo"} <= set(q["params"]): return self.say(400)
            return self.say(200, {"jsonrpc": "2.0", "id": q["id"], "result": {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}, "serverInfo": {"name": "f", "version": "1"}}}, Mcp_Session_Id="s-1")
        if self.headers.get("Mcp-Session-Id") != "s-1": return self.say(400)
        if self.headers.get("MCP-Protocol-Version") != "2025-03-26": return self.say(400)
        if q["method"] == "notifications/initialized": return self.say(202) if "id" not in q else self.say(400)
        name = q["params"]["name"]; data = {S.GRADES[0]: Fake.grades, S.USAGE[0]: Fake.usage}.get(name)
        if data is None or Fake.mode == "tool": return self.say(200, {"jsonrpc": "2.0", "id": q["id"], "error": {"code": -32602, "message": "unknown tool"}})
        if Fake.mode == "html": return self.say(200, {"jsonrpc": "2.0", "id": q["id"], "result": {"content": [{"type": "text", "text": "<html>new page</html>"}]}})
        self.say(200, {"jsonrpc": "2.0", "id": q["id"], "result": {"content": [{"type": "text", "text": json.dumps({"rows": data})}]}})
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/mcp/leaderboard"
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"

class Run:
    """One runs folder and what a tick said."""
    def __init__(self, c=C, answer="VERDICT: APPROVE fine"): self.r, self.c, self.told, self.alarms, self.asked, self.answer = tmp(), c, [], [], [], answer
    def tick(self, day=0, grades=None, usage=None, **k):
        Fake.grades, Fake.usage = rows() if grades is None else grades, rows("usage") if usage is None else usage
        def ask(t):
            self.asked.append(t)
            if self.answer is None: raise OSError("no model")
            return self.answer
        S.tick(self.told.append, lambda *a: self.alarms.append(a), lambda t: None, now=NOW + day * DAY, c=self.c, runs=self.r, ask=ask, fetch=lambda: S.fetch(URL)); return self
    @property
    def live(self): return P.live_grades(self.c, self.r)
    def grade(self, key): return P.grade_of(self.c, key, self.live)

# ---- off by default: no request, and saved numbers do nothing
Fake.seen.clear(); f = Run(RAW); f.tick()
check(RAW["site_grades"]["author_ok"] == "" and Fake.seen == [] and not (f.r / "site_grades.json").exists(), "shipped off: no request at all")
for bad in ("", "yes", True, None): check(not S.on({"site_grades": {"author_ok": bad}}), f"only a date switches it on: {bad!r}")
# ---- the requests
for Fake.sse in (False, True):
    Fake.seen.clear(); f = Run().tick(grades=rows(opus_medium=93.0))
    check(f.grade("opus.medium") == 93.0 and f.grade("sol.low") == START["sol.low"], f"the scores are read (sse={Fake.sse})")
Fake.sse = False
check({(x["method"], x["path"]) for x in Fake.seen} == {("POST", "/mcp/leaderboard")} and [x["body"]["method"] for x in Fake.seen] == ["initialize", "notifications/initialized", "tools/call", "tools/call"], "only the MCP address, no page, no login")
check([x["body"]["params"] for x in Fake.seen[2:]] == [{"name": "leaderboard", "arguments": {}}, {"name": "subscription_usage", "arguments": {}}], "fixed queries")
text = json.dumps(Fake.seen).lower()
check(Fake.seen[0]["body"]["params"]["clientInfo"] == {"name": "mcp-client", "version": "1.0"} and all(x["headers"]["User-Agent"] == "mcp-client/1.0" for x in Fake.seen), "a generic client name")
check(not any(w in text for w in ("study", "game", "kid", "runner", "authorization", "cookie", "opus", "sol")), "nothing of ours in a request")
check(S.URL == "https://aicodingdaily.com/mcp/leaderboard", "the one address")
try: S.fetch(); check(False, "a test must not reach the site")
except RuntimeError: pass
# ---- once a week
n = len(Fake.seen); f.tick(3); f.tick(6); check(len(Fake.seen) == n, "not again within the week"); f.tick(7); check(len(Fake.seen) == n + 4, "again after a week")
# ---- private: the file is ignored by git, no score in what is said
check(".runs/" in (HERE / ".gitignore").read_text(encoding="utf-8"), "the state folder is never committed")
# ---- matching, new models
check(S.key_of(C, {"model": "Claude Opus 5.6", "effort": "Medium", "harness": "claude-code"}) == "opus.medium" and S.key_of(C, {"model": "Claude Opus 5.6", "effort": "medium", "harness": "Cursor"}) is None
      and S.key_of(C, {"model": "Claude Opus 4.1", "effort": "medium", "harness": "Claude Code"}) is None, "matched by model, effort and our harness")
check(S.key_of({**C, "model_pins": {"opus": "claude-opus-7-1"}}, {"model": "Claude Opus 7.1", "effort": "high", "harness": "Claude Code"}) == "opus.high", "a pinned version is the one that is read")
new = {"model": "GPT-9 `Nova`\n@x", "effort": "high", "harness": "Codex", "score": 99}
f = Run().tick(grades=rows() + [new]); f.tick(7, grades=rows() + [new])
check(len(f.told) == 1 and "GPT-9 Nova" in f.told[0] and "`" not in f.told[0] and "\n" not in f.told[0] and "99" not in f.told[0], f"a new model is reported once, cleaned, without its score: {f.told}")
check({k.split(".")[0] for k in P.site(C, f.r)["scores"]} == set(NAME) and {e["model"] for e in P.entries(C, f.live)} == {e["model"] for e in P.entries(C)}, "and not added")
# ---- grade = site score + our own measured adjustment
f = Run(); (f.r / "grades.json").write_text(json.dumps({"opus.medium": {"grade": START["opus.medium"] - 4, "start": START["opus.medium"]}}), encoding="utf-8"); f.tick(grades=rows(opus_medium=93.0))
check(f.grade("opus.medium") == 89.0, f"93 on the site, 4 under in our own work: {f.grade('opus.medium')}")
frozen = {**C, "grades": {**C["grades"], "frozen": ["opus"]}}
check(P.grade_of(frozen, "opus.medium", P.live_grades(frozen, f.r)) == START["opus.medium"], "config.toml: a frozen model keeps its config value")
own = {**C, "grades": {**C["grades"], "start": {**START, "opus.medium": 90.0}}}
check(P.grade_of(own, "opus.medium", P.live_grades(own, f.r)) == 86.0, "a start value changed in the config wins over the site; our own adjustment stays")
check(P.grade_of(RAW, "opus.medium", P.live_grades(RAW, f.r)) == START["opus.medium"] - 4 and P.measured(RAW, f.r, NOW)["guess"] == {}, "switched off again: the config value and our own adjustment")
# ---- a bad answer changes nothing
drop = lambda k: [x for x in rows() if not (x["model"] == NAME[k.split(".")[0]] and x["effort"] == k.split(".")[1])]
extra = [{"model": f"O{i}", "effort": "high", "harness": "Elsewhere", "score": 50} for i in range(20)]
good = lambda: Run().tick(grades=rows(opus_medium=93.0) + extra)
again = lambda **k: rows(**{"opus_medium": 93.0, "sol_low": 87.0, **k}) + extra
BAD = {"no list": {"rows": 1}, "a row without a score": [*again(), {"model": "a", "effort": "high", "harness": "Codex"}], "a score as text": again(sol_low="88"), "true": again(sol_low=True), "over 100": again(sol_low=100.5), "under 0": again(sol_low=-1),
       "nan": again(sol_low=float("nan")), "a zero grade": again(sol_low=0), "the same model twice": again() + [again()[0]], "a model we use is missing": [x for x in drop("sol.low")] + extra, "21% fewer rows": again()[:-(len(again()) * 21 // 100 + 1)],
       "5.1 points in a week": again(opus_medium=98.1), "empty": []}
for what, g in BAD.items():
    f = good(); was = f.live; f.tick(7, grades=g); check(f.live == was and f.grade("opus.medium") == 93.0 and not f.asked[1:], f"nothing changes: {what}")
f = good(); f.tick(7, grades=again()[:-4]); check(f.grade("sol.low") == 87.0, "up to 20% fewer rows is fine, and 5 points or less too")
f = Run(); [f.tick(7 * i, grades=rows(sol_low=86.0 + 5 * min(i, 2))) for i in range(3)]; check(f.grade("sol.low") == 96.0, "5 a week, twice")
far = {**C, "grades": {**C["grades"], "start": {**START, "sol.low": 70.0}}}; f = Run(far); [f.tick(7 * i, grades=rows(sol_low=70.0 + 5 * i)) for i in range(5)]
check(f.grade("sol.low") == 85.0, f"never more than 15 from the start value: {f.grade('sol.low')}")
f = good(); was = f.live; f.tick(7, grades=again(), usage=[{**x, "usage": "a lot"} for x in rows("usage")]); check(f.live == was, "bad usage rows: nothing changes")
# ---- error, changed layout: the last good values stay; no good read for 14 days = ONE alarm
for mode in ("down", "moved", "tool", "html"):
    f = good(); was = f.live; Fake.mode = mode
    f.tick(7); f.tick(13); check(f.live == was and not f.alarms, f"{mode}: the last good values stay, no alarm yet")
    f.tick(14); f.tick(15); f.tick(21); check(f.live == was and len(f.alarms) == 1 and f.alarms[0][0] == "SITE-GRADES", f"{mode}: one alarm: {f.alarms}")
    Fake.mode = ""; f.tick(28, grades=again()); Fake.mode = mode; f.tick(35); f.tick(42); check(len(f.alarms) == 2, f"{mode}: a good read ends the episode"); Fake.mode = ""
Fake.mode = "down"; f = Run(); f.tick(0); f.tick(14); check(len(f.alarms) == 1 and f.live == {}, "never a good read: the clock starts with the first try, the config values stay"); Fake.mode = ""
# ---- a change of the model a tier picks waits for the Opus check
swap = rows(sonnet_medium=90.0, sol_low=90.5)      # the cheapest known order of the tiers changes
f = Run(answer="VERDICT: DENY looks odd").tick(grades=swap)
check(len(f.asked) == 1 and f.live == {} and len(f.told) == 1 and "refused" in f.told[0] and "\n" not in f.told[0], f"denied: nothing changes, one line: {f.told}")
f = Run(answer="hmm, fine I guess").tick(grades=swap); check(f.live == {}, "no clear verdict = no")
f = Run(answer=None).tick(grades=swap); check(f.live == {} and f.told == [], "the check could not run: it waits"); f.tick(0.5); check(len(f.asked) == 1, "not asked again at once")
f.answer = "VERDICT: APPROVE ok"; f.tick(1.1); check(f.grade("sonnet.medium") == 90.0 and len(f.told) == 1 and "undo" in f.told[0] and "\n" not in f.told[0] and "90" not in f.told[0], f"approved a day later: applied, one line, no numbers: {f.told}")
check(S.undo(f.c, f.r) and f.live == {} and not S.undo(f.c, f.r), "undone, once")
f = Run().tick(grades=rows()); check(not f.asked and not f.told and P.site(C, f.r)["scores"], "the same picks: no check, no line, the scores are kept")
f = Run(); f.tick(usage=rows("usage", sonnet_medium=99, sol_low=99)); check(len(f.asked) == 1, "usage numbers that change a pick wait for the check too")
f = Run().tick(grades=rows(opus_medium=91.7)); f.tick(7, grades=swap); S.undo(f.c, f.r); check(f.grade("opus.medium") == 91.7, "the undo goes back to the read before")
# ---- the site's usage is a first cost guess, never a stop line
f = Run().tick(usage=rows("usage", sonnet_medium=100, sol_low=100)); use = {"claude": {"pct": 10}, "codex": {"pct": 10}}
check(P.measured(C, f.r, NOW)["guess"]["sol.low"] == 100, "kept as the guess")
check(len(P.usable(C, {}, use, "worker", NOW, f.live)) == len(P.usable(C, {}, use, "worker", NOW)) and P.word(C, {}, use, "codex", NOW) == "working" and P.view(C, f.r, NOW, use)["rows"] == P.view(C, tmp(), NOW, use)["rows"], "no stop line moves")
e = P.choose(1, "worker", ["tier:standard"], C, f.r, NOW, use); check((e["model"], e["effort"]) != ("sol", "low"), f"the live pick reads the guess: {e}")
r = Run(); q = lambda ok, key: [{"model": key.split(".")[0], "effort": key.split(".")[1], "tier": "strong", "first_pass": ok, "fix_rounds": 0 if ok else 2}] * 10
P._save(r.r / "grades_proposal.json", {"at": NOW, "rows": P.propose(C, q(False, "opus.medium") + q(True, "sol.low"))}); P.approve(r.r, NOW); r.tick(grades=rows(opus_medium=93.0))
check(r.grade("opus.medium") == 87.97, f"the approved weekly change (-5.03, rounded) is the adjustment: {r.grade('opus.medium')}")
# ---- the real path: the watchdog's nightly step calls it
import inspect, watchdog
check("site_grades.run_if_due(tell, alarm, log)" in inspect.getsource(watchdog.nightly_tick), "called by the watchdog")
import alarm_names; check("SITE-GRADES" in alarm_names.RULE_HE, "the alarm has a Hebrew name")

print(f"{len(fails)} failed" if fails else "test_site_grades: OK"); sys.exit(bool(fails))
