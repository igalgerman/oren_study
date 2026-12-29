"""#949 topics.py: grouping (every open P0-P2 issue in exactly one topic), colours, 'needs you' links, ETA only with its basis, the range counts equal
the REST search count, one search only when a merge is new, no model on the refresh path. Fake cache, fake gh, fake console API.
Run: python3 tools/runner/test_topics.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
import json, re
from datetime import datetime, timezone
from pathlib import Path
import console_mirror as CM, topics as T

H = 3600
NOW = 1_800_000_907.0    # not on a half-hour boundary: an ETA label only moves when its half hour does
def iso(t): return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def L(*n): return [{"name": x} for x in n]
def iss(n, title, labels, body="", state="OPEN", closed=None, created=None, url=None):
    d = {"number": n, "title": title, "labels": L(*labels), "body": body, "state": state, "createdAt": iso(created or NOW - 5 * H), "updatedAt": iso(NOW - H),
         "url": url or f"https://github.com/o/r/issues/{n}"}
    if closed: d["closedAt"] = iso(closed)
    return d
def pr(n, merged=None, head=None, state="MERGED", body="", closing=()):
    return {"number": n, "state": state, "headRefName": head or f"lane/{n}", "mergedAt": iso(merged) if merged else None, "body": body, "labels": [],
            "url": f"https://github.com/o/r/pull/{n}", "closingIssuesReferences": [{"number": x} for x in closing]}

REG = {"default": "infra", "project": {"game": {"repo": "o/r", "kind": "game", "labels": ["pack"]}, "infra": {"repo": "o/r", "kind": "infra", "labels": []}}}
OPEN = [
    iss(885, "Owner console in the chat", ["epic:chat-console", "P1", "in-progress"]),
    iss(949, "Topics table with ETA", ["ready-for-agent", "pack", "P1"], "Blocked by: #885"),
    iss(887, "Messages from the chat", ["ready-for-agent", "P2"], "Part of #885"),
    iss(1001, "PC setup 1/4: install", ["ready-for-agent", "P2"]),
    iss(1002, "PC setup 2/4: token", ["ready-for-human", "P2"]),
    iss(1010, "Make mission 4 easier", ["ready-for-agent", "core", "P2"]),
    iss(1011, "Mission 4 sound", ["ready-for-agent", "core", "P2"], "Blocked by: #1010"),
    iss(1012, "Mission 9 chain end", ["ready-for-agent", "core", "P2"], "Blocked by: #1011"),
    iss(1020, "Batch: small things", ["ready-for-agent", "P2"]),
    iss(1021, "Batch: other small things", ["ready-for-agent", "P1"]),
    iss(1030, "Low priority idea", ["ready-for-agent", "P3"]),
    iss(1040, "Waiting on nothing known", ["P2"]),
]
CLOSED = [iss(900, "Console: old thing", [], state="CLOSED", closed=NOW - 3 * H), iss(901, "Ancient", [], state="CLOSED", closed=NOW - 30 * 86400),
          iss(902, "PC setup 3/4: done part", [], state="CLOSED", closed=NOW - 2 * H)]
PRS = [pr(2000, merged=NOW - H, body="Fixes o/r#900"), pr(2001, merged=NOW - 2 * H, body="Fixes #902"),
       pr(2002, head="lane/1002", state="OPEN", closing=[1002]), pr(2003, head="lane/949", state="OPEN")]
CACHE = {"ts": NOW, "open": OPEN, "closed": CLOSED, "prs": PRS}

def ev(n, event, ts, lane="pack"): return {"ts": ts, "issue": n, "lane": lane, "event": event}
EV = []
for i in range(12):                      # 2 merges per hour, cycle 2 h
    m = NOW - i * H // 2 - 60
    EV += [ev(100 + i, "start", m - 2 * H), ev(100 + i, "merged", m)]
EV += [ev(50, "start", NOW - 10 * H, "core"), ev(50, "merged", NOW - 7 * H, "core")]

# ---------- grouping ----------
topics, key_of = T.build_topics(CACHE, EV, NOW, REG)
by = {t["key"]: t for t in topics}
shown = [i["n"] for t in topics for i in t["items"] if i["s"] == "open"]
want = [i["number"] for i in OPEN if T.ETA._rank(i) <= 2]
assert sorted(shown) == sorted(want) and len(shown) == len(set(shown)), (shown, want)          # every open P0-P2 issue in exactly one row
assert 1030 not in shown                                                                        # P3 is not a row
assert key_of[885] == key_of[949] == key_of[887] == "epic:chat-console", key_of                      # label, 'Part of #', blocked-by an epic member
assert key_of[1001] == key_of[1002] == key_of[902] == "p:pc setup", key_of                      # title prefix 'n/4', done part too
assert key_of[1010] == key_of[1011] == key_of[1012], key_of                                     # a blocked-by chain without a topic: one row
assert key_of[1020] != key_of[1021] and key_of[1040] != key_of[1010], key_of                    # 'Batch:' is a kind of work, not a topic
assert by["epic:chat-console"]["title"] == "chat-console"
assert by["p:pc setup"]["project"] == "infra" and by[key_of[1010]]["project"] == "game", (by["p:pc setup"]["project"], by[key_of[1010]]["project"])
assert by["p:console"]["state"] == "done" and by["p:console"]["open"] == 0 and by["p:console"]["items"][0]["n"] == 900      # done in the window
assert 901 not in [i["n"] for t in topics for i in t["items"]]                                  # closed 30 days ago: not in the window

# ---------- colours and links ----------
assert by["p:pc setup"]["state"] == "need" and by["p:pc setup"]["status"] == "מחכה לך"          # one issue waits for the owner
assert by["p:pc setup"]["link"] == "https://github.com/o/r/pull/2002", by["p:pc setup"]["link"]  # straight to its PR
assert by["epic:chat-console"]["state"] == "run" and by["epic:chat-console"]["link"] is None
assert by[key_of[1010]]["state"] == "wait"
assert [t["state"] for t in topics] == sorted((t["state"] for t in topics), key=T.STATES.index)    # need, run, wait, done
assert set(t["state"] for t in topics) <= set(T.STATES)
n = [t for t in topics if t["state"] == "need"][0]; assert n["eta"] is None                      # an owner step is never hidden inside a guess

# ---------- ETA: only with its basis ----------
e = by[key_of[1010]]["eta"]
assert e and (e["label"].startswith("היום") or e["label"] == "מחר" or e["label"].startswith("בערך יום")), e
assert "2.0 מיזוגים בשעה" in e["basis"] and "מחזור" in e["basis"] and "לפניו" in e["basis"], e
assert by["epic:chat-console"]["eta"] is not None and by["epic:chat-console"]["eta"]["basis"]
assert all(t["eta"] is None or t["eta"]["basis"] for t in topics)                              # never a time without a basis
nodata, _ = T.build_topics(CACHE, [], NOW, REG)
assert all(t["eta"] is None for t in nodata), "no merge data -> no ETA anywhere"
assert T.eta_text(NOW, NOW).startswith("היום בערך ") and re.fullmatch(r"היום בערך \d\d:(00|30)", T.eta_text(NOW + 10, NOW))
assert T.eta_text(NOW + 26 * H, NOW) in ("מחר",) or T.eta_text(NOW + 26 * H, NOW).startswith("בערך יום")
assert T.eta_text(NOW + 3 * 86400, NOW).startswith("בערך יום")

# ---------- the range = the search ----------
class GH:
    """fake gh: `gh api search/issues` over the merged PRs below (the real filter: merged_at >= the date in q)."""
    def __init__(s, prs): s.prs, s.calls, s.rc = prs, [], 0
    def __call__(s, cmd, **k):
        s.calls.append(cmd)
        if s.rc: return s.rc, "boom"
        q = cmd[cmd.index("-f", cmd.index("search/issues")) + 1]
        assert "is:pr is:merged" in q and "repo:" in q, q
        since = T._ts(re.search(r"merged:>=(\S+)", q)[1])
        page = int(cmd[cmd.index("-f", cmd.index("per_page=100")) + 1].split("=")[1])
        hit = [p for p in s.prs if p["mergedAt"] and T._ts(p["mergedAt"]) >= since]
        chunk = hit[(page - 1) * 100: page * 100]
        return 0, json.dumps({"total": len(hit), "items": [{"n": p["number"], "ts": p["mergedAt"], "body": p["body"], "labels": []} for p in chunk]})
many = [pr(3000 + i, merged=NOW - i * 1800, body=f"Fixes #{900 if i % 2 else 902}") for i in range(130)]      # 130 > one page
gh = GH(many)
c2 = dict(CACHE, prs=many)
st = {}
rows = T.merged_rows_of(c2, st, NOW, gh, ["o/r"])
assert len(rows) == len([p for p in many if T._ts(p["mergedAt"]) >= NOW - T.WINDOW_DAYS * 86400]) == 130 and len(gh.calls) == 2, len(gh.calls)    # 2 pages
v = T.view(c2, rows, EV, NOW, REG)
for a, b in [(NOW - 3600, NOW), (NOW - 20 * H, NOW - 10 * H), (NOW - 100, NOW)]:
    want_n = len([p for p in many if a <= T._ts(p["mergedAt"]) <= b])          # what `gh search prs --merged-at A..B` counts
    assert T.range_counts(v["events"], a, b)["merged"] == want_n, (a, b)
r = T.range_counts(v["events"], NOW - 6 * H, NOW)
assert r["closed"] == 2 and r["opened"] == len(OPEN) + len(CLOSED), r                  # 900 and 902 closed in the last 4 h
assert v["events"]["merged"][0][1] in ("p:console", "p:pc setup")                               # a merged PR knows its topic (Fixes #n)

# ---------- the window: a range that starts before it is cut to the window start and says so (review of #1173, RED 1) ----------
start = NOW - T.WINDOW_DAYS * 86400
assert start <= v["since"] < start + 3600 and v["since"] % 3600 == 0 and v["days"] == T.WINDOW_DAYS, (v["since"], v["days"])   # pushed: the card cuts to it
assert T.window_start(NOW + 60) == v["since"], "the window start does not move every minute (no push only for the clock)"
old = T.range_counts(v["events"], NOW - 30 * 86400, NOW, v["since"])
assert old["cut"] is True and old["from"] == v["since"] and old["merged"] == T.range_counts(v["events"], v["since"], NOW)["merged"], old
assert T.range_counts(v["events"], NOW - 3 * 86400, NOW, v["since"])["cut"] is False                # inside the window: nothing to say

# ---------- one search only when a merge is new ----------
gh = GH(PRS); st = {}
T.merged_rows_of(CACHE, st, NOW, gh, ["o/r", "o/other"]); assert len(gh.calls) == 2 and st["searches"] == 2     # one per repo
T.merged_rows_of(CACHE, st, NOW + 60, gh, ["o/r", "o/other"]); assert len(gh.calls) == 2, "unchanged merged set: no gh call at all"
T.merged_rows_of(dict(CACHE, prs=PRS + [pr(2999, merged=NOW)]), st, NOW + 120, gh, ["o/r"]); assert len(gh.calls) == 3, "a new merge: one search"
gh.rc = 1; before = list(st["merged"])
assert T.merged_rows_of(dict(CACHE, prs=PRS + [pr(2998, merged=NOW)]), st, NOW + 180, gh, ["o/r"]) == before, "unreadable search keeps the last rows"

# ---------- the tick: push when changed (+ heartbeat), nothing leaves on a stale cache ----------
sent = []
def http(method, url, key, body=None): sent.append((url, key, body)); return 200, {"ok": True}
CM.http = http
CONF = {"url": "https://x.test", "push_key": "pk", "read_key": "rk"}
gh = GH(PRS); T.STATE.unlink(missing_ok=True)
def tick(now, **k): return T.tick(now=now, run=gh, c=CONF, cache=k.get("cache", dict(CACHE, ts=now)), events=EV, reg=REG, repos_=["o/r"])
assert tick(NOW) is False and len(sent) == 1 and sent[0][0] == "https://x.test/api/console/topics" and sent[0][1] == "pk"
body = sent[0][2]; assert body["topics"] and set(body["events"]) == {"merged", "closed", "opened"} and body["projects"] == ["game", "infra"]
calls = len(gh.calls)
assert tick(NOW + 60) is False and len(sent) == 1 and len(gh.calls) == calls, "nothing changed: no push, no gh call"
assert tick(NOW + 400) is False and len(sent) == 2 and len(gh.calls) == calls, "heartbeat after 5 min: pushed again, still no gh call"
assert tick(NOW + 500, cache=dict(CACHE, ts=NOW - 1000)) is False and len(sent) == 2, "a stale cache pushes nothing"
CM.http = lambda *a, **k: (500, {}); assert tick(NOW + 900) is True, "a failed push counts as a failure (retried next tick)"
st = json.loads(T.STATE.read_text()); assert st["refreshes"] == 2 and "0 model tokens" in T.summary_line() and "2 refreshes" in T.summary_line(), T.summary_line()
assert T.tick(now=NOW, c=None) is False
assert T.tick(now=NOW, c=CONF, cache=CACHE, events=EV, reg={"bad": 1}) is True, "a broken registry never raises"

# ---------- no model on the refresh path (owner 28 Nov: zero Claude tokens per refresh) ----------
src = Path(T.__file__).read_text(encoding="utf-8")
code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
for bad in ("anthropic", "claude -p", "R.hc(", "hc send", "Artifact", "messages.create", "subprocess"):
    assert bad not in code, f"topics.py must not call a model or a session: {bad!r}"
gh = GH(PRS); T.STATE.unlink(missing_ok=True); CM.http = http
tick(NOW)
assert gh.calls and all(c[:2] == ["gh", "api"] and "search/issues" in c for c in gh.calls), "the only external call is the REST search"
wd = (Path(T.__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert 'bg_step("topics_tick", topics_tick)' in wd, "the watchdog runs the topics refresh"
import nightly as N
assert "TOPICS:" in N.topics_line() and "{topics}" in N.PROMPT, "the night report shows refresh count and 0 tokens"

# ---------- the CLI `range` = `gh search prs --merged-at A..B` (review of #1173, RED 2: a date-only end is that whole day) ----------
assert T._when("2026-11-25", end=True) == T._ts("2026-11-25T23:59:59Z") and T._when("2026-11-25") == T._ts("2026-11-25T00:00:00Z")
assert T._when("2026-11-25T08:00:00Z", end=True) == T._ts("2026-11-25T08:00:00Z")                  # a given time is kept as it is
import contextlib, io, time
real = time.time()                                                                                  # main() works on the real clock
day0 = (int(real) // 86400 - 3) * 86400                                                             # 00:00Z three days ago
cli_prs = [pr(4000, merged=day0 - 60), pr(4001, merged=day0 + 60), pr(4002, merged=day0 + 18 * H), pr(4003, merged=day0 + 86400 - 30),
           pr(4004, merged=day0 + 86400 + 30), pr(4005, merged=real - 20 * 86400)]
def gh_search(a, b):
    """what `gh search prs --merged-at A..B` counts for date-only A and B: from A 00:00Z to the end of day B."""
    lo, hi = T._ts(a + "T00:00:00Z"), T._ts(b + "T00:00:00Z") + 86400
    return len([p for p in cli_prs if lo <= T._ts(p["mergedAt"]) < hi])
T.ghcache.load = T.ghcache.view = lambda: dict(CACHE, ts=real, prs=cli_prs); T.P.load = lambda: REG; T.stats.read_events = lambda: []
T.R.run = GH(cli_prs); T.STATE.unlink(missing_ok=True)
def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = T.main(list(args))
    return rc, json.loads(out.getvalue()), err.getvalue()
dd = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
for a, b, want_n in [(dd(day0 - 86400), dd(day0), 4), (dd(day0), dd(day0), 3), (dd(day0 + 86400), dd(day0 + 86400), 1)]:
    rc, got, err = cli("range", a, b)
    assert rc == 0 and got["merged"] == gh_search(a, b) == want_n and got["cut"] is False and not err, (a, b, got, err)
a, b = dd(real - 30 * 86400), dd(real)                                                             # starts before the 14-day window
rc, got, err = cli("range", a, b)
assert rc == 0 and got["cut"] is True and got["merged"] == 5 and gh_search(a, b) == 6, (got, gh_search(a, b))
assert f"only the last {T.WINDOW_DAYS} days are kept" in err, err                                  # the short count is said, not silent
print("test_topics: OK")
