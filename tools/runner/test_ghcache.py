# Unit test for ghcache.py (#329: one GitHub reader + cache, retry on rate limit) with fakes: python tools/runner/test_ghcache.py
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import json, sys, time
from pathlib import Path
import ghcache as G

R = "igalgerman/oren_study"
NOW = 1_800_000_000

# ---------- rate-limit text -> retry, not exit ----------
assert G.rate_limited("GraphQL: API rate limit already exceeded for user ID 1.")
assert G.rate_limited("HTTP 403: You have exceeded a secondary rate limit. Please wait a few minutes")
assert G.rate_limited("abuse detection mechanism")
assert not G.rate_limited("HTTP 404: Not Found")
assert G.wait_s("Retry-After: 17") == 17 and G.wait_s("nothing") == 60 and G.wait_s("retry after 9999 s") == 300

calls, slept = [], []
answers = [(1, "GraphQL: API rate limit already exceeded"), (1, "secondary rate limit"), (0, "[]")]
def once():
    calls.append(1); return answers[len(calls) - 1]
rc, out = G.with_retry(once, sleep=slept.append)
assert (rc, out) == (0, "[]") and len(calls) == 3 and slept == [60, 60], (rc, out, calls, slept)
calls.clear(); slept.clear()
rc, out = G.with_retry(lambda: (calls.append(1), (1, "HTTP 404: Not Found"))[1], sleep=slept.append)
assert rc == 1 and len(calls) == 1 and slept == [], "a real error is not retried"
calls.clear(); slept.clear()
rc, out = G.with_retry(lambda: (calls.append(1), (1, "API rate limit exceeded"))[1], sleep=slept.append, tries=3)
assert rc == 1 and len(calls) == 3 and len(slept) == 2, "gives up after `tries`, the caller decides (never a crash)"
print("ok rate limit -> retry with backoff")

# ---------- writes vs reads ----------
assert not G.is_write(["gh", "issue", "list", "--repo", R])
assert not G.is_write(["gh", "pr", "view", "5", "--json", "comments"])
assert not G.is_write(["gh", "api", f"repos/{R}/branches/lane/5", "--jq", "."])
assert not G.is_write(["gh", "api", "graphql", "-f", "query=query{viewer{login}}"])
assert G.is_write(["gh", "issue", "edit", "7", "--add-label", "x", "--repo", R]) and G.write_target(["gh", "issue", "edit", "7"]) == "7"
assert G.is_write(["gh", "issue", "comment", "7", "--body", "b"]) and G.is_write(["gh", "pr", "merge", "12", "--squash"])
assert G.is_write(["gh", "label", "create", "x", "--force"]) and G.write_target(["gh", "label", "create", "x"]) == "", "label writes change no issue: cache stays valid"
assert G.is_write(["gh", "api", "-X", "POST", f"repos/{R}/issues/9/comments", "-f", "body=x"])
assert G.write_target(["gh", "api", "-X", "POST", f"repos/{R}/issues/9/comments"]) == "9"
print("ok writes are told apart from reads")

# ---------- one batched GraphQL query -> cache ----------
def conn(nodes, more=False, cur="c1", total=None):
    return {"totalCount": len(nodes) if total is None else total, "pageInfo": {"hasNextPage": more, "endCursor": cur}, "nodes": nodes}
OPEN = [{"number": 9, "title": "nine", "body": "b9", "state": "OPEN", "createdAt": "2026-11-26T10:00:00Z", "updatedAt": "2026-11-26T11:00:00Z",
         "closedAt": None, "labels": {"nodes": [{"name": "in-progress"}, {"name": "cloud"}]},
         "comments": {"nodes": [{"body": "Runner: started (pack lane, remote)", "createdAt": "2026-11-26T10:01:00Z", "author": {"login": "o"}}]}},
        {"number": 8, "title": "eight", "body": "b8", "state": "OPEN", "createdAt": "2026-11-26T09:00:00Z", "updatedAt": "2026-11-26T09:00:00Z",
         "closedAt": None, "labels": {"nodes": [{"name": "ready-for-agent"}]}, "comments": {"nodes": []}}]
CLOSED = [{"number": 7, "title": "seven", "state": "CLOSED", "createdAt": "2026-11-25T09:00:00Z", "updatedAt": "2026-11-26T08:00:00Z",
           "closedAt": "2026-11-26T08:00:00Z", "labels": {"nodes": [{"name": "pack"}]}}]
PRS = [{"number": 20, "url": "https://github.com/x/pull/20", "title": "t", "headRefName": "lane/9", "body": "Closes #9", "state": "OPEN", "isDraft": False,
        "mergedAt": None, "createdAt": "2026-11-26T10:30:00Z", "updatedAt": "2026-11-26T10:40:00Z", "closedAt": None, "labels": {"nodes": []},
        "commits": {"nodes": [{"commit": {"committedDate": "2026-11-26T10:35:00Z"}}]},
        "comments": {"nodes": [{"body": "VERDICT: PASS", "createdAt": "2026-11-26T10:50:00Z", "author": {"login": "o"}}]}},
       {"number": 19, "url": "https://github.com/x/pull/19", "title": "old", "headRefName": "lane/7", "body": "", "state": "MERGED", "isDraft": False,
        "mergedAt": "2026-11-26T07:59:00Z", "createdAt": "2026-11-25T10:00:00Z", "updatedAt": "2026-11-26T07:59:00Z", "closedAt": "2026-11-26T07:59:00Z",
        "labels": {"nodes": []}, "commits": {"nodes": []}, "comments": {"nodes": []}}]
REFS = [{"name": "9", "target": {"committedDate": "2026-11-26T10:35:00Z"}}]

def graphql_answer(full=True, closed_nodes=CLOSED, closed_more=False):
    repo = {"open": conn(OPEN), "closed": conn(closed_nodes, closed_more)}
    d = {"data": {"repository": repo}}
    if full:
        repo.update({"prs": {"nodes": PRS}, "openPrs": {"totalCount": 1}, "refs": conn(REFS)})
    return json.dumps(d)

seen = []
def fake_gh(cmd):
    seen.append(cmd)
    line = " ".join(cmd)
    if cmd[:3] == ["gh", "api", "graphql"]: return 0, graphql_answer(full="full=true" in line)
    if cmd[:3] == ["gh", "api", "rate_limit"]:
        return 0, json.dumps({"resources": {"core": {"limit": 5000, "remaining": 4900, "reset": NOW + 900},
                                             "graphql": {"limit": 5000, "remaining": 900, "reset": NOW + 900}}})
    return 1, "unexpected"

c = G.refresh(fake_gh, now=NOW)
assert sum(x[:3] == ["gh", "api", "graphql"] for x in seen) == 1 + bool(G.GAME), "ONE infra GraphQL query per refresh (+ the light game query when a game repo is set, #3834)"
assert [i["number"] for i in c["open"]] == [9, 8] and c["open"][0]["labels"] == [{"name": "in-progress"}, {"name": "cloud"}]
assert c["closed"][0]["number"] == 7 and c["closed_total"] == 1 and c["prs"][0]["commits"] == [{"committedDate": "2026-11-26T10:35:00Z"}]
assert c["rate"] == {"graphql": [900, 5000], "core": [4900, 5000]} and c["ts"] == NOW
assert json.loads((Path(os.environ["RUNNER_RUNS"]) / "gh_cache.json").read_text(encoding="utf-8"))["ts"] == NOW
print("ok refresh: one batched GraphQL query -> .runs/gh_cache.json")

# a later refresh keeps closed issues it saw before (one closed page per minute is enough), drops ones open again
c2 = G.merge_closed([{"number": 7, "closedAt": "x"}, {"number": 6, "closedAt": "2026-11-20T00:00:00Z"}], [{"number": 5, "closedAt": "2026-11-26T09:00:00Z"}], {7})
assert [i["number"] for i in c2] == [5, 6], c2
print("ok closed issues merged across refreshes")

# ---------- answers: reads served from the cache, no gh call ----------
def ans(*cmd, now=NOW + 30): return G.answer(list(cmd), now=now)
rc, out = ans("gh", "issue", "list", "--state", "open", "--limit", "200", "--json", "number,labels,title", "--repo", R)
assert rc == 0 and json.loads(out) == [{"number": 9, "labels": [{"name": "in-progress"}, {"name": "cloud"}], "title": "nine"},
                                       {"number": 8, "labels": [{"name": "ready-for-agent"}], "title": "eight"}], out
rc, out = ans("gh", "issue", "list", "--repo", R, "--state", "open", "--label", "cloud", "--limit", "50", "--json", "number,title,createdAt,comments")
assert [i["number"] for i in json.loads(out)] == [9] and json.loads(out)[0]["comments"][0]["body"].startswith("Runner: started")
rc, out = ans("gh", "issue", "list", "-R", R, "--state", "closed", "--limit", "300", "--json", "number,title,labels,closedAt")
assert [i["number"] for i in json.loads(out)] == [7]
rc, out = ans("gh", "issue", "list", "--state", "all", "--limit", "300", "--json", "number,state,labels")
assert [(i["number"], i["state"]) for i in json.loads(out)] == [(9, "OPEN"), (8, "OPEN"), (7, "CLOSED")]
assert ans("gh", "issue", "list", "--state", "all", "--limit", "1000", "--json", "number,body") is None, "closed issues have no body in the cache -> real gh"
rc, out = ans("gh", "issue", "view", "9", "--repo", R, "--json", "number,labels,createdAt,state,title")
assert json.loads(out) == {"number": 9, "labels": [{"name": "in-progress"}, {"name": "cloud"}], "createdAt": "2026-11-26T10:00:00Z", "state": "OPEN", "title": "nine"}
rc, out = ans("gh", "issue", "view", "7", "--json", "state")
assert json.loads(out) == {"state": "CLOSED"}
assert ans("gh", "issue", "view", "123", "--json", "state") is None, "unknown issue -> real gh"
rc, out = ans("gh", "pr", "list", "--repo", R, "--head", "lane/9", "--state", "all", "--json", "number,url,isDraft,state,commits")
assert json.loads(out) == [{"number": 20, "url": "https://github.com/x/pull/20", "isDraft": False, "state": "OPEN", "commits": [{"committedDate": "2026-11-26T10:35:00Z"}]}]
rc, out = ans("gh", "pr", "list", "--repo", R, "--state", "open", "--json", "headRefName")
assert json.loads(out) == [{"headRefName": "lane/9"}]
rc, out = ans("gh", "pr", "list", "--repo", R, "--state", "merged", "--json", "number,mergedAt")
assert json.loads(out) == [{"number": 19, "mergedAt": "2026-11-26T07:59:00Z"}]
rc, out = ans("gh", "pr", "view", "20", "--repo", R, "--json", "comments")
assert json.loads(out)["comments"][0]["body"] == "VERDICT: PASS"
# #381 (trend 'no open PR'): an EMPTY pr list is not trusted: a cloud worker opens its PR with its own gh, so nothing marks the cache dirty and a
# cache up to MAX_AGE old still says []. The merge step then read 'no open PR' for a PR that was open. Empty -> real gh; a non-empty answer is still cached.
assert ans("gh", "pr", "list", "--repo", R, "--head", "lane/777", "--state", "open", "--json", "number,headRefName") is None, "empty --head list -> real gh"
assert ans("gh", "pr", "list", "--repo", R, "--state", "merged", "--json", "number,mergedAt") is not None, "non-empty stays cached"
# note of PR #2136: the empty-list bypass is for --head lookups only; an empty open-PR poll (watchdog.py) stays cached
assert ans("gh", "pr", "list", "--repo", R, "--state", "open", "--label", "nolabelhere", "--json", "number") is not None, "empty list without --head stays cached"

# #637: comments keep url + reactionGroups (a thumbs-up answers an owner question); > 100 comments -> real gh (it pages)
for sel in (G._COMMENTS, G._Q.split("prs:")[1], G._GATED_C):    # #911: reactions only for the gated issues (G._GATED_C), the rest is slim
    assert "url" in sel.split("comments(")[1] and "totalCount" in sel.split("comments(")[1], sel
assert "reactionGroups{content users(first:20){totalCount nodes{login}}}" in G._GATED_C
import owner_q as OQ
QB = "<!-- owner_q --><!-- owner-q:{k} -->\n**#{n}** חלון `remote-{n}`\n\n**שאלה:** q{n}?\n"
QCS = [{"body": QB.format(k="47df330c6428", n=392), "createdAt": "2026-11-27T10:00:00Z", "author": {"login": "o"},
        "url": "https://github.com/x/issues/205#issuecomment-1", "reactionGroups": [{"content": "THUMBS_UP", "users": {"totalCount": 1}}]},
       {"body": QB.format(k="3381e878897f", n=53), "createdAt": "2026-11-27T10:01:00Z", "author": {"login": "igalgerman"},
        "url": "https://github.com/x/issues/205#issuecomment-2", "reactionGroups": [{"content": "THUMBS_UP", "users": {"totalCount": 0}}]}]
Q205 = {**OPEN[1], "number": 205, "title": "Questions for the owner", "comments": {"totalCount": 2, "nodes": QCS}}
cc = G.load(); G._save({**cc, "open": cc["open"] + [G._flat(Q205)]})
rc, out = ans("gh", "issue", "view", "205", "--json", "comments")
qs = OQ.open_questions(json.loads(out)["comments"])
assert [q["key"] for q in qs] == ["3381e878897f"] and qs[0]["url"] == "https://github.com/x/issues/205#issuecomment-2", qs
G._save({**cc, "open": cc["open"] + [G._flat({**Q205, "comments": {"totalCount": 182, "nodes": QCS}})]})
assert ans("gh", "issue", "view", "205", "--json", "comments") is None, "the cache holds only the last 100 comments -> real gh pages them all"
assert json.loads(ans("gh", "issue", "view", "205", "--json", "title")[1]) == {"title": "Questions for the owner"}, "other fields still cached"
assert ans("gh", "issue", "list", "--state", "open", "--limit", "200", "--json", "number,comments") is None, "a list with a cut comment list -> real gh"
G._save(cc)
print("ok #637 cached comments keep url + reactions; > 100 comments -> real gh")
assert ans("gh", "pr", "list", "--state", "open", "--json", "number,reviewDecision") is None, "a field the cache lacks -> real gh"
cc = G.load(); G._save({**cc, "prs_complete": False})                 # a repo with more PRs than the cache page
assert ans("gh", "pr", "list", "--state", "all", "--limit", "500", "--json", "number") is None, "more than the cache holds -> real gh"
G._save(cc)
assert ans("gh", "issue", "list", "--search", "x", "--json", "number") is None, "unknown flag -> real gh"
assert ans("gh", "issue", "view", "9", "--json", "title", "-q", ".title") is None
rc, out = ans("gh", "api", f"repos/{R}/branches/lane/9", "--jq", ".commit.commit.committer.date")
assert (rc, out.strip()) == (0, "2026-11-26T10:35:00Z")
assert ans("gh", "api", f"repos/{R}/branches/lane/77", "--jq", ".commit.commit.committer.date")[0] != 0, "no such lane branch (refs complete)"
assert G.issue_over_cached(9, "2026-11-26T00:00:00Z", now=NOW + 30) is False
assert G.issue_over_cached(7, "2026-11-26T00:00:00Z", now=NOW + 30) is True
assert G.issue_over_cached(123, "2026-11-26T00:00:00Z", now=NOW + 30) is None
print("ok reads answered from the cache")

# ---------- freshness: stale cache or a newer write -> real gh ----------
assert ans("gh", "issue", "view", "9", "--json", "state", now=NOW + G.MAX_AGE + 1) is None, "stale cache is never used"
G.mark_dirty("9", now=NOW + 10)
assert ans("gh", "issue", "view", "9", "--json", "state") is None, "issue written after the cache: real gh until the next refresh"
assert ans("gh", "issue", "view", "8", "--json", "state") is not None, "other issues still from the cache"
assert ans("gh", "issue", "list", "--state", "open", "--json", "number") is None, "lists after any newer write: real gh"
c = G.refresh(fake_gh, now=NOW + 60)
assert ans("gh", "issue", "list", "--state", "open", "--json", "number", now=NOW + 70) is not None, "a newer refresh covers the write"
# #1246: a write drops only the lists it can change
c = G.refresh(fake_gh, now=NOW + 60)
G.mark_dirty("9", now=NOW + 80, kind="issue")
assert ans("gh", "pr", "list", "--state", "open", "--json", "number", now=NOW + 90) is not None, "an issue write leaves the PR list cached"
assert ans("gh", "issue", "list", "--state", "open", "--json", "number", now=NOW + 90) is None, "an issue write drops the issue list"
assert ans("gh", "issue", "view", "8", "--json", "state", now=NOW + 90) is not None, "other issues stay cached"
G.mark_dirty("*", now=NOW + 85, kind=None)
assert ans("gh", "pr", "list", "--state", "open", "--json", "number", now=NOW + 90) is None, "an unknown write drops every list"
assert G.write_kind(["gh", "pr", "merge", "3"]) == "pr" and G.write_kind(["gh", "issue", "edit", "3"]) == "issue"
assert G.write_kind(["gh", "api", "-X", "POST", f"repos/{R}/pulls/3/comments"]) == "pr"
assert G.write_kind(["gh", "api", "-X", "POST", f"repos/{R}/issues/3/comments"]) is None, "REST issues/n may be a PR: both lists"
G.DIRTY.write_text("", encoding="utf-8")                               # later sections start from a clean log
print("ok #1246 a write drops only the lists it can change")
print("ok stale cache / newer writes go to GitHub")

# ---------- #1106: a stale or missing status file is detected and reported, never silently trusted ----------
c = G.refresh(fake_gh, now=NOW + 60)
assert G.freshness(NOW + 70) == ("ok", 10), G.freshness(NOW + 70)
assert G.freshness(NOW + 60 + G.MAX_AGE + 5)[0] == "stale", "older than MAX_AGE = stale"
G.STALE_LOG.write_text("", encoding="utf-8")
assert ans("gh", "issue", "view", "9", "--json", "state", now=NOW + 60 + G.MAX_AGE + 5) is None
assert "stale" in G.stale_report(NOW, NOW + 10_000), "a read that fell back because the file is stale is logged"
line = G.status_line(G.load(), 3, now=NOW + 60 + G.MAX_AGE + 5)
assert "ALARM cache stale" in line and "fell back" in line, line
assert "fell back" not in G.status_line(G.load(), 3, now=NOW + 70), "fresh file, no fallbacks: no alarm"
G.CACHE.unlink()
assert G.freshness(NOW)[0] == "missing" and G.load() is None
assert ans("gh", "issue", "view", "9", "--json", "state", now=NOW) is None
assert "missing" in G.stale_report(NOW - 1, NOW + 10_000), "a missing file is reported too"
G.refresh(fake_gh, now=NOW + 60)                                # restore for the tests below
G.STALE_LOG.write_text("", encoding="utf-8")
print("ok #1106 stale/missing status file detected and reported")

# ---------- #3824: a GitHub 5xx answer is tried again; all tries fail = old cache stays, one short error line ----------
HTML502 = "<html>\n<head><title>502 Bad Gateway</title></head>\n<body>" + "x" * 3000 + "</body></html>"
assert G.server_error("gh: HTTP 502") and G.server_error(HTML502) and G.server_error("HTTP 503: Service Unavailable")
assert not G.server_error("HTTP 404: Not Found") and not G.server_error('{"data": {}}') and not G.server_error("API rate limit exceeded")
_rec, _old_sleep = [], G._sleep
G._sleep = _rec.append
try:
    G.refresh(fake_gh, now=NOW + 60)
    _n = []
    def flaky(cmd):
        if cmd[:3] == ["gh", "api", "graphql"] and "game:repository" not in " ".join(cmd):     # #3834: the game query is its own call, not counted here
            _n.append(1)
            if len(_n) == 1: return 1, HTML502
        return fake_gh(cmd)
    c = G.refresh(flaky, now=NOW + 120)
    assert len(_n) == 2 and c["ts"] == NOW + 120 and G.load()["ts"] == NOW + 120 and _rec == [2], (len(_n), _rec)
    _rec.clear(); _n.clear()
    def down(cmd):
        if cmd[:3] == ["gh", "api", "graphql"] and "game:repository" not in " ".join(cmd): _n.append(1); return 1, HTML502
        return fake_gh(cmd)
    try: G.refresh(down, now=NOW + 180); raise SystemExit("must raise")
    except RuntimeError as e: _msg = str(e)
    assert G.load()["ts"] == NOW + 120, "old cache stays"
    assert "\n" not in _msg and len(_msg) < 150 and "<html" not in _msg and "502" in _msg, _msg
    assert len(_n) == len(G.BACKOFF_5XX) + 1 and _rec == list(G.BACKOFF_5XX), "bounded tries and backoff"
    _rec.clear(); _n.clear()
    _fake, _old_clock = [1000.0], G._clock
    G._clock = lambda: _fake[0]
    G._sleep = lambda w: (_rec.append(w), _fake.__setitem__(0, _fake[0] + w))
    with G.quick(1):
        try: G.refresh(down, now=NOW + 240)
        except RuntimeError: pass
    assert sum(_rec) <= 1, f"the waits stay within quick(s): {_rec}"
finally: G._sleep = _old_sleep; G._clock = _old_clock
G.refresh(fake_gh, now=NOW + 60)                                # restore for the tests below
print("ok #3824 5xx retried, old cache kept, short error")

# ---------- call(): the one entry point used by runner.run and remote.sh ----------
raw_calls = []
def raw(): raw_calls.append(1); return 0, "done"
assert G.call(["gh", "issue", "view", "9", "--json", "state"], raw, now=NOW + 70)[0] == 0 and raw_calls == []
assert G.call(["gh", "issue", "edit", "8", "--add-label", "x"], raw, now=NOW + 71) == (0, "done") and raw_calls == [1]
assert G.answer(["gh", "issue", "view", "8", "--json", "state"], now=NOW + 72) is None, "the write marked #8 dirty"
assert G.call(["git", "status"], raw, now=NOW + 73) == (0, "done")
assert G.calls_per_min(now=NOW + 75) >= 1, "real gh calls are counted"
print("ok call(): cache first, writes mark dirty, calls counted")

# ---------- dashboard line ----------
line = G.status_line({"ts": NOW, "rate": {"graphql": [900, 5000], "core": [4900, 5000]}}, 12, now=NOW + 20)
assert line == "GitHub: 12 calls/min · graphql 900/5000 (18%) · core 4900/5000 (98%) · cache 20 s old · ALARM GitHub budget < 20%", line
line = G.status_line({"ts": NOW, "rate": {"graphql": [4000, 5000], "core": [4900, 5000]}}, 3, now=NOW + 20)
assert "ALARM" not in line and "graphql 4000/5000 (80%)" in line
assert G.status_line(None, 3, now=NOW) == "GitHub: 3 calls/min · no cache yet (watchdog reads GitHub once a minute)"
assert "ALARM cache" in G.status_line({"ts": NOW, "rate": {}}, 3, now=NOW + 600)
print("ok dashboard line: calls/min, remaining graphql/core, alarm < 20%")
# #363: with the GitHub App the bots and the owner have their own budget: one line, per identity
line = G.status_line({"ts": NOW, "rate": {"graphql": [4000, 5000], "core": [4900, 5000]}, "rate_owner": {"graphql": [800, 5000], "core": [5000, 5000]}}, 3, now=NOW + 20)
assert line == ("GitHub: 3 calls/min · app graphql 4000/5000 (80%) · app core 4900/5000 (98%) · owner graphql 800/5000 (16%) · "
                "owner core 5000/5000 (100%) · cache 20 s old · ALARM GitHub budget < 20%"), line
owner_seen = []
def owner_gh(cmd):
    owner_seen.append(cmd)
    return 0, json.dumps({"resources": {"core": {"limit": 5000, "used": 1000, "remaining": 4000, "reset": NOW + 1800}, "graphql": {"limit": 5000, "used": 2000, "remaining": 3000, "reset": NOW + 1900}}})     # the real answer's fields
c =G.refresh(fake_gh, now=NOW + 61, run_owner=owner_gh)
assert owner_seen == [["gh", "api", "rate_limit"]] and c["rate_owner"] == {"graphql": [3000, 5000], "core": [4000, 5000]}, c.get("rate_owner")
assert c["rate"] == {"graphql": [900, 5000], "core": [4900, 5000]}, "the bots' own budget"
# #6817: that same reading of the login (no new call) is logged on its own line, with the running local and cloud sessions
_line = [l for l in (G.RUNS / "gh_rate.log").read_text(encoding="utf-8").splitlines() if " login " in l][-1]
assert _line.startswith(f"{NOW + 61} login core used=1000 limit=5000 ") and _line.endswith("running local=1 cloud=0"), _line   # #9 is in-progress, no `where` file = local
(G.RUNS / "9").mkdir(exist_ok=True); (G.RUNS / "9" / "where").write_text("remote")
G.refresh(fake_gh, now=NOW + 61, run_owner=owner_gh)
assert (G.RUNS / "gh_rate.log").read_text(encoding="utf-8").splitlines()[-1].endswith("running local=0 cloud=1")
(G.RUNS / "9" / "where").unlink()
assert "rate_owner" not in G.refresh(fake_gh, now=NOW + 62), "no App: one identity, no owner line"
import budget; real_level = budget.level; budget.level = lambda who=None, now=None, path=None: "normal"   # #1104: the fixtures read 18% left; the guard is off for the older tests, my section turns it on
print("ok #363 budget per identity (app / owner)")
# ---------- runner.run: the real entry point, with a fake gh ----------
import subprocess, runner as RN, ghauth
ghauth.token = lambda *a, **k: ""    # config.toml has the App set up: never mint (openssl/network) in a unit test; the patched subprocess.run would be eaten
class P:
    def __init__(self, rc, out): self.returncode, self.stdout, self.stderr = rc, out, ""
outs, waits = [P(1, "GraphQL: API rate limit already exceeded for user ID 1."), P(0, '{"number": 5}')], []
real_sub, real_sleep = RN.subprocess.run, G.time.sleep
RN.subprocess.run = lambda *a, **k: outs.pop(0)
G.time.sleep = waits.append
try:
    rc, out = RN.run(["gh", "issue", "view", "5", "--json", "number"])
    assert (rc, out) == (0, '{"number": 5}') and waits == [60], "rate-limited gh call is retried by runner.run, the run does not exit"
    RN.subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("gh called although the cache knows #9"))
    G._save({**G.load(), "ts": time.time()}); G.DIRTY.unlink()          # NOW above is a future time: start clean at the real clock
    assert json.loads(RN.issue_by_number(9) and RN.gh("issue", "view", "9", "--json", "number,title")[1]) == {"number": 9, "title": "nine"}
    assert RN.issue_by_number(9)["labels"] == ["in-progress", "cloud"], "a run's start reads its issue from the cache"
    assert RN.issue_over(9, "2026-11-26T00:00:00Z") is False and RN.issue_over(7, "2026-11-26T00:00:00Z") is True, "#234 from the cache"
    assert G.rate_limited(str(SystemExit("cannot read #5: GraphQL: API rate limit already exceeded")))   # main(): -> back to ready
finally:
    RN.subprocess.run, G.time.sleep = real_sub, real_sleep
print("ok runner.run: cache first, rate limit retried")
# #363: runner.run gives gh (and only gh) the App token; OWNER marker -> owner login
envs, real_tok = [], ghauth.token
ghauth.token = lambda *a, **k: "ghs_app"
RN.subprocess.run = lambda cmd, **k: (envs.append(k["env"]), P(0, "{}"))[1]
try:
    RN.run(["gh", "api", "repos/x/y/commits", "--jq", "."]); RN.run(["claude", "-p", "x"]); RN.run(["gh", "api", "rate_limit"], env={ghauth.OWNER: "1"})
finally:
    RN.subprocess.run, ghauth.token = real_sub, real_tok
assert envs[0].get("GH_TOKEN") == "ghs_app" and envs[1].get("GH_TOKEN") != "ghs_app" and "GH_TOKEN" not in envs[2] and ghauth.OWNER not in envs[2], [e.get("GH_TOKEN") for e in envs]
import remote as RM
envs.clear(); ghauth.token = lambda *a, **k: "ghs_app"
real_rsub = RM.subprocess.run
RM.subprocess.run = lambda cmd, **k: (envs.append(k["env"]), P(0, "{}"))[1]
try: RM.sh(["gh", "api", "repos/x/y/commits"]); RM.sh(["claude", "--version"], env={"A": "1"})
finally: RM.subprocess.run, ghauth.token = real_rsub, real_tok
assert envs[0].get("GH_TOKEN") == "ghs_app" and (envs[1] or {}).get("GH_TOKEN") != "ghs_app", "remote.py (panel, cloud polls) too; Claude sessions keep the owner"
print("ok #363 runner.run / remote.sh: App token for gh only")
# ---------- watchdog: the one reader, in a thread, never two at once ----------
import watchdog as W
started = []
G._save({**G.load(), "ts": time.time()})
assert W.ghcache_tick(start=started.append) is False and not started, "cache fresh: no read"
G._save({**G.load(), "ts": time.time() - 120})
assert W.ghcache_tick(start=started.append) is True and len(started) == 1
assert W.ghcache_tick(start=started.append) is False, "a refresh is still running: never two"
RN.subprocess.run = lambda cmd, **k: P(*fake_gh(cmd))
try: started[0]()
finally: RN.subprocess.run = real_sub
assert time.time() - G.load()["ts"] < 5 and not W._GH_BUSY.is_set(), "the thread refreshed the cache through runner.run"
print("ok watchdog ghcache_tick")
# #3546: a long failure backoff (60 min) never holds the next try for more than GH_RETRY_MAX_S
import backoff as _BO
W._GH_BUSY.clear(); started.clear()
_BO._save({"gh-cache": {"fails": 6, "next": time.time() + 3600}})
G._save({**G.load(), "ts": time.time() - 5400})      # the cache is 90 min old
W._GH_TRY["at"] = time.time() - 60
assert W.ghcache_tick(start=started.append) is False and not started, "tried 1 min ago, backoff on: wait"
W._GH_TRY["at"] = time.time() - 400
assert W.ghcache_tick(start=started.append) is True and len(started) == 1, "backoff of 60 min, last try 6+ min ago: tries again"
W._GH_BUSY.clear(); _BO._save({})
print("ok #3546 gh cache retry cap")

# ---------- #3459: transient refresh errors retry fast; every refresh is logged; a slow refresh is cut and logged with its cause ----------
alerts3459 = []
real_alarm = W.alarm; W.alarm = lambda *a, **k: alerts3459.append(a)
try:
    _BO._save({}); W._GH_BUSY.clear(); t = 7_000_000.0; W._GH_RUN["at"] = 0.0
    waits = []
    for err in ("gh graphql rc 1: <html><title>502 Bad Gateway</title>", "gh graphql: unexpected answer {\"data\": {\"rep", "[Errno 110] connection timed out", "locked: gh_cache.json", "gh graphql rc 1: <html>"):
        W.gh_refresh_failed(RuntimeError(err), now=t)
        waits.append(_BO.load()["gh-cache"]["next"] - t); t = _BO.load()["gh-cache"]["next"]
    assert waits[0] <= 60 and max(waits) <= 120, waits                    # transient: next try within 60 s, never over 2 min
    for _ in range(12): W.gh_refresh_failed(RuntimeError("<html>"), now=t); t = _BO.load()["gh-cache"]["next"]
    assert len([a for a in alerts3459 if "FAILING" in a[0] or "failing" in str(a)]) <= 1, alerts3459   # the failing alert: once, not per try
    n_alerts = len(alerts3459)
    for _ in range(3): W.gh_refresh_failed(RuntimeError("<html>"), now=t); t = _BO.load()["gh-cache"]["next"]
    assert len(alerts3459) == n_alerts, "no new alert per try"
    _BO._save({}); W.gh_refresh_failed(RuntimeError("GraphQL: API rate limit already exceeded"), now=t)
    assert _BO.load()["gh-cache"]["next"] - t == 120, "a rate-limit answer backs off as before (2 min, then 4, 8 ...)"
    W.gh_refresh_failed(RuntimeError("API rate limit"), now=t + 120); assert _BO.load()["gh-cache"]["next"] - (t + 120) == 240
    _BO._save({})
    # every successful refresh leaves a line (time, duration, age before); the report prints median and 90th percentile age
    G.REFRESH_LOG.write_text("", encoding="utf-8")
    for ts in (1000, 1060, 1120, 1180, 1240, 1300, 1360, 1420, 1480, 1540, 1600, 2200):     # a 10 min gap in the middle
        G.note_refresh(ts, 3, 60, "")
    r = G.age_report(1000, 2200)
    assert "median" in r and "p90" in r, r
    med, p90 = G.age_percentiles(1000, 2200)
    assert 25 <= med <= 65 and 400 <= p90 <= 600, (med, p90)
    old = time.time() - 4 * 86400; G.note_refresh(old, 3, 60, ""); G.note_refresh(time.time(), 3, 60, "")
    assert not any(l.startswith(f"{old:.0f}") for l in G.REFRESH_LOG.read_text().splitlines()), "older than the kept time: dropped"
    kept = time.time() - 30 * 3600; G.note_refresh(kept, 3, 60, "")
    assert any(l.startswith(f"{kept:.0f} ") for l in G.REFRESH_LOG.read_text().splitlines()), "30 h old: still kept (at least 24 h)"
    # a refresh that is only SLOW (no error) is cut after GH_SLOW_S: a second read starts, the cause is logged
    started.clear(); W._GH_BUSY.set(); t = time.time()
    W._GH_RUN.update(at=t - 100, gen=0)
    assert W.ghcache_tick(start=started.append, now=t) is False and not started, "busy 100 s: still waiting"
    W._GH_RUN.update(at=t - W.GH_SLOW_S - 10, gen=0); G.LIVE.update(call="api graphql", at=t - 290)
    G._save({**G.load(), "ts": t - 700})
    assert W.ghcache_tick(start=started.append, now=t) is True and len(started) == 1, "busy for over GH_SLOW_S: read again, the cache must not stay over 10 min old"
    wl = W.LOG.read_text(encoding="utf-8").splitlines()[-1]
    assert "slow" in wl and "api graphql" in wl, wl
    assert any("SLOW" in l and "api graphql" in l for l in G.REFRESH_LOG.read_text().splitlines()), "the cause is in the refresh log"
    gen_now = W._GH_RUN["gen"]; W._GH_BUSY.clear(); W._GH_RUN["gen"] = gen_now + 1   # the cut thread ends later: it must not free the new read's lock
    W._GH_BUSY.set(); W._GH_END(gen_now); assert W._GH_BUSY.is_set(), "an old thread never clears a newer read"
    W._GH_END(gen_now + 1); assert not W._GH_BUSY.is_set()
    # a refresh with a slow call but no error: log line with the cause
    slow_clock = [100.0]
    def slow_gh(cmd, _c=slow_clock):
        _c[0] += 400 if cmd[2] == "graphql" else 0
        return fake_gh(cmd)
    G.REFRESH_LOG.write_text("", encoding="utf-8")
    G.refresh(slow_gh, now=NOW + 5, clock=lambda: slow_clock[0])
    line = G.REFRESH_LOG.read_text().splitlines()[-1]
    assert " SLOW " in line and "graphql" in line, line
finally:
    W.alarm = real_alarm; _BO._save({}); W._GH_BUSY.clear()
print("ok #3459 gh cache fast retry, refresh log, slow refresh")

# ---------- review fix: CI from the cache counts as green for the watchdog (#225 nudge, merge-lock alarm) ----------
def pr_node(n, st):
    return {"number": n, "isDraft": False, "autoMergeRequest": None, "createdAt": "2026-11-26T10:00:00Z", "updatedAt": "2026-11-26T10:00:00Z",
            "commits": {"nodes": [{"commit": {"committedDate": "2026-11-26T10:00:00Z", "statusCheckRollup": {"state": st}}}]}}
cached = [G._flat(pr_node(1, "SUCCESS")), G._flat(pr_node(2, "PENDING")), G._flat(pr_node(3, "FAILURE"))]
assert W.waiting_reviews(cached, time.time()) == [1], "a cached SUCCESS PR waits for review; PENDING/FAILURE do not"
real_gh = W.R.gh
W.R.gh = lambda *a, **k: (0, json.dumps(cached))
try: assert W.green_waiting() == [1], "merge-lock alarm lists the cached green PR"
finally: W.R.gh = real_gh
print("ok cached statusCheckRollup is green for watchdog checks")
# ---------- #469: two identities (app / owner), switch on a rate limit, never a long wait for owner questions ----------
G.LIMITED.unlink(missing_ok=True)
clk = [1000.0]; G._clock = lambda: clk[0]
def fsleep(s): slept.append(s); clk[0] += s
def ident(name, answers):
    got = []
    def f(): got.append(1); return answers.pop(0) if answers else (0, name)
    f.got = got; return f
LIM = (1, "GraphQL: API rate limit already exceeded for installation ID 186191764")
slept.clear()
G._save({**G.load(), "rate_owner": {"graphql": [4000, 5000]}})          # #911: the owner login has budget left
app, own = ident("app", [LIM]), ident("owner", [])
rc, out = G.call(["gh", "issue", "comment", "123", "--body", "x"], app, sleep=fsleep, alt=own)     # #911: a WRITE may use the owner login
assert (rc, out) == (0, "owner") and slept == [] and len(app.got) == 1 and len(own.got) == 1, (rc, out, slept)
assert "switched to owner" in (G.RUNS / "ghauth.log").read_text(encoding="utf-8")
app2, own2 = ident("app", []), ident("owner", [])
assert G.call(["gh", "issue", "close", "124"], app2, sleep=fsleep, alt=own2) == (0, "owner") and not app2.got, \
    "the next WRITE starts on the other identity while the app is limited"
w_app, w_own = ident("app", []), ident("owner", [])
assert G.call(["gh", "issue", "comment", "5", "--body", "x"], w_app, sleep=fsleep, alt=w_own) == (0, "owner") and not w_app.got, "a write leaves the app only while it is limited"
G.LIMITED.unlink()
w_app, w_own = ident("app", []), ident("owner", [])
assert G.call(["gh", "issue", "comment", "5", "--body", "x"], w_app, sleep=fsleep, alt=w_own) == (0, "app") and not w_own.got, "writes keep the app"
print("ok #469 app limited -> owner used at once, no 60 s sleep")
G.LIMITED.unlink(missing_ok=True); slept.clear()
app, own = ident("app", [LIM, (0, "app")]), ident("owner", [(1, "You have exceeded a secondary rate limit")])
assert G.call(["gh", "issue", "comment", "125", "--body", "x"], app, sleep=fsleep, alt=own) == (0, "app")
assert slept == [G.BOTH_WAIT] and G.BOTH_WAIT <= 15, slept
print("ok #469 both limited -> short wait, then retry")
G.LIMITED.unlink(missing_ok=True); slept.clear()
app, own = ident("app", [LIM] * 50), ident("owner", [LIM] * 50)
with G.quick(10):
    rc, out = G.call(["gh", "issue", "comment", "193", "--body", "q"], app, sleep=fsleep, alt=own)
assert rc != 0 and sum(slept) <= 10, slept
slept.clear(); one = ident("app", [LIM] * 50)
with G.quick(10): G.call(["gh", "issue", "view", "126", "--json", "milestone"], one, sleep=fsleep)
assert sum(slept) <= 10, "one identity (no App) is bounded too"
assert G.quick_left() is None, "outside quick(): no deadline"
print("ok #469 quick(10): never more than 10 s of waiting")
# caller per call + dashboard: both budgets, calls per identity, alarm at the first secondary-limit hit
lines = [l.split() for l in G.CALLS.read_text(encoding="utf-8").splitlines() if l.strip()]
assert all(len(l) >= 3 for l in lines[-3:]) and lines[-1][1] in ("app", "owner"), lines[-3:]
G.CALLS.write_text("".join(f"{t} {w} {c}\n" for t, w, c in [(NOW, "app", "watchdog:api"), (NOW + 1, "app", "watchdog:api"), (NOW + 2, "owner", "owner_q:issue"),
                                                                 (NOW + 61, "app", "remote:pr")]), encoding="utf-8")
assert G.calls_per_min(now=NOW + 30) == 3 and G.calls_by(now=NOW + 30) == {"app": 2, "owner": 1}
rep = G.top_report(NOW - 1, NOW + 120)
assert rep.splitlines()[0].endswith("3  app 2 watchdog:api · owner 1 owner_q:issue") and "remote:pr" in rep.splitlines()[1], rep
# #848: endpoint per call (numbers replaced, no query/token), old lines parse, top groups by caller + endpoint
assert G.endpoint_of(["gh", "api", "repos/igalgerman/oren_study/issues/848/comments?per_page=100&access_token=SECRET"]) == "repos/{o}/{r}/issues/{n}/comments"
assert G.endpoint_of(["gh", "api", "-X", "GET", "repos/a/b/pulls/7"]) == "repos/{o}/{r}/pulls/{n}" and G.endpoint_of(["gh", "api", "graphql", "-f", "query=x"]) == "graphql"
assert G.endpoint_of(["gh", "issue", "list", "--json", "x"]) == "issue_list" and G.endpoint_of(["gh"]) == ""
G.CALLS.write_text(f"{NOW} app watchdog:api\ngarbage\n{NOW+1} app watchdog:api repos/{{o}}/{{r}}/issues/{{n}}/comments\n{NOW+2} app watchdog:api repos/{{o}}/{{r}}/issues/{{n}}/comments\n{NOW+3} owner x:pr pr_list\n", encoding="utf-8")
assert [c[3] for c in G._calls()] == ["", "repos/{o}/{r}/issues/{n}/comments", "repos/{o}/{r}/issues/{n}/comments", "pr_list"]
tail = G.top_report(NOW - 1, NOW + 120).split("total by caller + endpoint:")[1].split("\n")
assert tail[1].split(None, 1) == ["2", "watchdog:api repos/{o}/{r}/issues/{n}/comments"] and any(l.split(None, 1) == ["1", "watchdog:api"] for l in tail), tail
G.note_call(NOW, "app", "w:api", G.endpoint_of(["gh", "api", "repos/a/b/issues/3"]))
assert G.CALLS.read_text(encoding="utf-8").splitlines()[-1] == f"{NOW} app w:api repos/{{o}}/{{r}}/issues/{{n}}"
print("ok #848 endpoint log + top by caller+endpoint")
G.LIMITED.unlink(missing_ok=True)
G.mark_limited("app", "You have exceeded a secondary rate limit", now=NOW + 5)
line = G.status_line({"ts": NOW, "rate": {"graphql": [4000, 5000]}, "rate_owner": {"graphql": [3000, 5000]}}, 3, now=NOW + 20, by={"app": 2, "owner": 1})
assert "calls/min (app 2 · owner 1)" in line and "ALARM app hit the secondary rate limit" in line, line
assert "ALARM app hit" not in G.status_line({"ts": NOW + 4000, "rate": {}}, 0, now=NOW + 4000), "the alarm ends an hour after the last hit"
print("ok #469 caller log, per-minute report, dashboard alarm")
# runner.run: the App token first; on its limit the same command runs as the owner (no GH_TOKEN)
G.LIMITED.unlink(missing_ok=True)
toks = []
def sub_lim(cmd, **k):
    toks.append(k["env"].get("GH_TOKEN"))
    return P(1, LIM[1]) if k["env"].get("GH_TOKEN") == "ghs_app" else P(0, "owner ok")
ghauth.token = lambda *a, **k: "ghs_app"; RN.subprocess.run = sub_lim; G.time.sleep = lambda s: (_ for _ in ()).throw(AssertionError("slept"))
try: rc, out = RN.run(["gh", "issue", "comment", "127", "--body", "x"])
finally: RN.subprocess.run, ghauth.token, G.time.sleep = real_sub, real_tok, real_sleep
assert (rc, out) == (0, "owner ok") and toks[0] == "ghs_app" and toks[1] != "ghs_app", toks
G.LIMITED.unlink(missing_ok=True); G._clock = time.monotonic
print("ok #469 runner.run switches to the owner login on the app's limit")
# ---------- #726: a garbage log line never fails the refresh; a PermissionError on replace is retried ----------
G.CALLS.write_text(f"e\n\n{NOW + 190}\n{NOW + 190} who cal\n12", encoding="utf-8")
G.DIRTY.write_text("e\n\nxx y\nhalf\n", encoding="utf-8")
c = G.refresh(fake_gh, now=NOW + 200)
assert c and c["ts"] == NOW + 200, "refresh survives garbage lines in gh_calls.log / gh_dirty.log"
kept = G._lines(G.CALLS)
assert kept and all(l.split()[0].replace(".", "").isdigit() for l in kept) and "e" not in kept, kept
assert G._dirty_since(0) == set(), "garbage dirty lines are skipped"
real_replace, n_perm = G.os.replace, []
def flaky(a, b):
    if not n_perm: n_perm.append(1); raise PermissionError(13, "Access is denied")
    return real_replace(a, b)
G.os.replace, G.time.sleep = flaky, lambda s: None
try: G._save({"ts": NOW + 300})
finally: G.os.replace, G.time.sleep = real_replace, time.sleep
assert n_perm and G.load()["ts"] == NOW + 300, "saved after one PermissionError"
print("ok #726 garbage log lines and replace retry")

# ---------- #911 ----------
# 1. a cached PR view without -q: every field the CI wait reads comes from the cache, no gh call
G.LIMITED.unlink(missing_ok=True)
def pr_cache(state, **extra):
    G._save({"ts": NOW, "open": [], "closed": [], "open_complete": True, "prs_complete": True, "lanes": {}, "rate": {}, "closed_total": 0,
             "prs": [{"number": 30, "state": "OPEN", "mergeable": "MERGEABLE", "isDraft": False, "labels": [{"name": "x"}], "body": "Fixes #5",
                      "headRefOid": "a" * 40, "headRefName": "lane/5", "statusCheckRollup": [{"state": state, "conclusion": state}] if state else [], **extra}]})
    if G.DIRTY.exists(): G.DIRTY.unlink()
pr_cache("PENDING")
nogh = lambda: (_ for _ in ()).throw(AssertionError("real gh call"))
for f in ("state,mergeable", "mergeable", "headRefOid", "isDraft,labels,body"):
    rc, out = G.call(["gh", "pr", "view", "30", "--json", f, "--repo", R], nogh, now=NOW + 5)
    assert rc == 0 and set(json.loads(out)) == set(f.split(",")), (f, out)
assert json.loads(G.call(["gh", "pr", "view", "30", "--json", "headRefOid", "--repo", R], nogh, now=NOW + 5)[1])["headRefOid"] == "a" * 40
assert G.call(["gh", "pr", "view", "30", "--json", "mergeable", "-q", ".mergeable", "--repo", R], lambda: (0, "RAW"), now=NOW + 5) == (0, "RAW"), "-q still goes to gh"
print("ok #911 pr view (no -q) answered from the cache")
# 2. the cached rollup
assert G.pr_rollup(30, now=NOW + 5) == "PENDING" and G.pr_rollup(99, now=NOW + 5) is None and G.pr_rollup(30, now=NOW + 999) is None
pr_cache(None); assert G.pr_rollup(30, now=NOW + 5) == ""
pr_cache("SUCCESS"); G.mark_dirty("30", NOW + 6); assert G.pr_rollup(30, now=NOW + 7) is None, "a write to the PR makes the rollup unknown"
print("ok #911 pr_rollup")
# 3. unknown write targets mark only what they can touch
assert G.write_target(["gh", "pr", "merge", "--repo", R, "30", "--squash"]) == "30" and G.write_target(["gh", "issue", "comment", "--repo", R, "911", "--body", "5"]) == "911"
assert G.write_target(["gh", "pr", "merge", "30", "--auto", "--squash", "--match-head-commit", "abc"]) == "30"
assert G.write_target(["gh", "issue", "create", "--title", "t"]) == "new" and G.write_target(["gh", "pr", "create", "--base", "main"]) == "new"
assert G.write_target(["gh", "api", "-X", "POST", f"repos/{R}/issues", "-f", "title=t"]) == "new"
assert G.write_target(["gh", "api", "graphql", "-f", "query=mutation{x}", "-F", "n=7"]) == "7"
assert G.write_target(["gh", "api", "graphql", "-f", "query=mutation{x}"]) == "*", "still unknown: the old behaviour"
pr_cache("SUCCESS"); G.mark_dirty("new", NOW + 6)
assert G.call(["gh", "pr", "view", "30", "--json", "state"], nogh, now=NOW + 7)[0] == 0, "a created issue does not dirty an unrelated PR view"
print("ok #911 write targets")
# 4. the owner login only above 50% and for writes / gate reads
def own_cache(pct, **kw):
    pr_cache("SUCCESS"); c = G.load(); c["rate_owner"] = {"graphql": [pct * 50, 5000]}; G._save(c)
own_cache(40); G.LIMITED.unlink(missing_ok=True); slept.clear()
G.mark_limited("app", "API rate limit already exceeded", now=time.time())
a_, o_ = ident("app", []), ident("owner", [])
assert G.call(["gh", "issue", "comment", "5", "--body", "x"], a_, sleep=fsleep, alt=o_, now=time.time()) [0] == 0 and not o_.got, "owner at 40%: not even a write"
own_cache(80); G.LIMITED.unlink(missing_ok=True); G.mark_limited("app", "API rate limit already exceeded", now=time.time())
a_, o_ = ident("app", []), ident("owner", [])
assert G.call(["gh", "issue", "comment", "5", "--body", "x"], a_, sleep=fsleep, alt=o_, now=time.time()) == (0, "owner") and not a_.got, "owner at 80%: a write goes"
a_, o_ = ident("app", []), ident("owner", [])
assert G.call(["gh", "api", "graphql", "-f", "query=q"], a_, sleep=fsleep, alt=o_, now=time.time()) == (0, "owner"), "#2270: a GraphQL read goes to the owner login at once while the app's GraphQL is refused"
a_, o_ = ident("app", []), ident("owner", [])
assert G.call(["gh", "api", f"repos/{R}/issues/5"], a_, sleep=fsleep, alt=o_, now=time.time()) == (0, "app") and not o_.got, "#2270: a REST read is not blocked by a GraphQL refusal"
with G.gate_read():
    a_, o_ = ident("app", []), ident("owner", [])
    assert G.call(["gh", "api", "graphql", "-f", "query=q"], a_, sleep=fsleep, alt=o_, now=time.time()) == (0, "owner"), "a gate read may"
assert not getattr(G._TICK, "gate", False)
own_cache(30); G.LIMITED.unlink(missing_ok=True); G.mark_limited("app", "API rate limit already exceeded", now=time.time())
with G.gate_read():
    a_, o_ = ident("app", []), ident("owner", [])
    G.call(["gh", "api", "graphql", "-f", "query=q"], a_, sleep=fsleep, alt=o_, now=time.time()); assert not o_.got, "a gate read below 50% waits too"
# limited app + a read the (up to 10 min old) cache can answer: no call at all
own_cache(80); c = G.load(); c["ts"] = time.time() - 400; G._save(c); G.LIMITED.unlink(missing_ok=True); G.mark_limited("app", "API rate limit already exceeded", now=time.time())
assert G.call(["gh", "pr", "view", "30", "--json", "mergeable", "--repo", R], nogh, alt=nogh)[0] == 0, "a 400 s old cache serves a limited app's read"
c["ts"] = time.time() - 700; G._save(c)
a_, o_ = ident("app", [(0, '{"number": 30, "mergeable": true, "state": "open"}')] * 5), ident("owner", [(0, '{"number": 30, "mergeable": true, "state": "open"}')] * 5); assert G.call(["gh", "pr", "view", "30", "--json", "mergeable", "--repo", R], a_, sleep=fsleep, alt=o_)[0] == 0 and a_.got and not o_.got, "older than 10 min: a real call; #2438: a PR view is REST (the core budget), so a GraphQL-limited app still answers it itself (#2270 owner switch is for GraphQL calls)"
G.LIMITED.unlink(missing_ok=True)
print("ok #911 owner login: writes and gate reads only, above 50%")
# 5. dashboard: a recent 'already exceeded' answer is the real state
G.LIMITED.unlink(missing_ok=True); G.mark_limited("app", "API rate limit already exceeded", now=NOW + 20)
line = G.status_line({"ts": NOW, "rate": {"graphql": [4516, 5000], "core": [4900, 5000]}, "rate_owner": {"graphql": [4000, 5000]}}, 3, now=NOW + 21)
assert "app graphql 0/5000 (0%" in line and "limited until" in line and "ALARM GitHub budget" in line and "owner graphql 4000/5000 (80%)" in line, line
assert "limited until" not in G.status_line({"ts": NOW, "rate": {"graphql": [4516, 5000]}}, 3, now=NOW + 200), "the limit ends at its Retry-After"
G.LIMITED.unlink(missing_ok=True)
print("ok #911 dashboard shows the answer's state")
# 6. the refresh query is slim and its cost is logged
assert "reactionGroups" not in G._Q and "comments(last:100)" not in G._Q and "comments(last:50)" not in G._Q and "rateLimit{cost" in G._Q
def costly(cmd):
    d = json.loads(fake_gh(cmd)[1]) if cmd[:3] == ["gh", "api", "graphql"] else None
    if d: d["data"]["rateLimit"] = {"cost": 31, "remaining": 4000}; return 0, json.dumps(d)
    return fake_gh(cmd)
G.CALLS.write_text("", encoding="utf-8"); G.refresh(costly, now=time.time())
assert G.refresh_costs(5) and all(x == 31 for x in G.refresh_costs(5)), G.refresh_costs(5)
assert G.calls_per_min() == 0 and G.calls_by() == {}, "cost lines are not calls"
# the gated issue (an owner question in its comments, or the owner_q questions issue) gets its comments with reaction users in ONE extra query
G.RUNS.joinpath("owner_q.json").write_text(json.dumps({"issue": 8}), encoding="utf-8")
seen.clear()
GC = [{"body": "x", "createdAt": "2026-11-27T10:00:00Z", "url": "u", "author": {"login": "igalgerman"}, "reactionGroups": [{"content": "THUMBS_UP", "users": {"totalCount": 1, "nodes": [{"login": "igalgerman"}]}}]}]
def gated_gh(cmd):
    if cmd[:3] == ["gh", "api", "graphql"] and "i8:issue(number:8)" in " ".join(cmd): seen.append(cmd)
    if cmd[:3] == ["gh", "api", "graphql"] and "i8:issue(number:8)" in " ".join(cmd):
        return 0, json.dumps({"data": {"repository": {"i8": {"comments": {"totalCount": 1, "nodes": GC}}}, "rateLimit": {"cost": 4, "remaining": 1}}})
    return fake_gh(cmd)
assert G.gated_issues([G._flat(i) for i in OPEN]) == [8]
# #1029: an archive issue (answered owner questions moved out of the pinned issue) carries its marker comments too, but its reactions
# are read from the archived-reaction marker, never from reaction users: it is NOT fetched again every minute (~9 points each).
_arch = json.loads(json.dumps(OPEN)); _arch[0]["comments"]["nodes"].append({"body": "<!-- owner-q:abcdef123456 -->\nold question", "createdAt": "2026-11-26T10:02:00Z", "author": {"login": "o"}})
assert G.gated_issues([G._flat(i) for i in _arch]) == [8], "an archive issue with an owner-q marker is not gated (only the pinned questions issue)"
G.RUNS.joinpath("owner_q.json").write_text(json.dumps({"issue": 99}), encoding="utf-8")
assert G.gated_issues([G._flat(i) for i in _arch]) == [], "pinned issue not open in the list: nothing gated"
G.RUNS.joinpath("owner_q.json").write_text(json.dumps({"issue": 8}), encoding="utf-8")
c = G.refresh(gated_gh, now=time.time())
assert [i["number"] for i in c["open"]] == [9, 8] and c["open"][1]["comments"] == GC and "comments_cut" not in c["open"][1], c["open"][1]
assert c["open"][0]["comments"][0]["body"].startswith("Runner: started"), "other issues stay slim"
assert sum(x[:3] == ["gh", "api", "graphql"] for x in seen) == 2 + bool(G.GAME), "main query (+ the game query, #3834) + ONE gated query"
G.RUNS.joinpath("owner_q.json").unlink()
print("ok #911 refresh query slim + cost logged")
# ---------- #911 reopened: GraphQL consumers + reset wait ----------
G.LIMITED.unlink(missing_ok=True)
assert G.reset_wait(now=NOW) == 0
G.mark_limited("app", "API rate limit exceeded, retry-after: 120", now=NOW)
G._save({**G.load(), "rate_owner": {"graphql": [4000, 5000]}})
assert G.reset_wait(now=NOW + 10) == 0, "owner login has budget: no wait"
G._save({**G.load(), "rate_owner": {"graphql": [100, 5000]}})
assert 105 <= G.reset_wait(now=NOW + 10) <= 111, "owner low: wait for the app reset"
G.mark_limited("owner", "API rate limit exceeded, retry-after: 300", now=NOW)
assert 105 <= G.reset_wait(now=NOW + 10) <= 111, "both limited: the earlier reset"
assert G.reset_wait(now=NOW + 1000) == 0
G.LIMITED.unlink(missing_ok=True)
G.CALLS.write_text("\n".join([f"{int(NOW)} app watchdog:pr graphql", f"{int(NOW)} app watchdog:pr graphql", f"{int(NOW)} app runner:pr pr_view",
                              f"{int(NOW)} app remote:api repos/{{o}}/{{r}}/branches/lane/{{n}}", f"{int(NOW)} owner runner:pr pr_view",
                              f"{int(NOW)} cost refresh graphql_cost=30"]) + "\n")
rep = G.graphql_report(NOW - 60, NOW + 60)
assert "watchdog:pr graphql" in rep and "runner:pr pr_view" in rep and "branches" not in rep and "app watchdog:pr graphql" in rep, rep
assert "refresh cost: 30 points" in rep, rep
print("ok #911 reset wait + graphql report")
# ---------- #911 third round: a pass never waits for a rate limit; every GraphQL read logs its cost ----------
G.LIMITED.unlink(missing_ok=True); G.CALLS.write_text("")
slept = []
class LimitedApp:
    got = 0
    def __call__(self): self.got += 1; return 1, "gh: API rate limit already exceeded for installation ID 1. retry-after: 120"
la = LimitedApp()
with G.no_wait():
    rc, out = G.call(["gh", "issue", "comment", "7", "--body", "x"], la, sleep=slept.append)
assert rc == 1 and G.rate_limited(out) and slept == [] and la.got == 1, ("no_wait: one try, no sleep", rc, slept, la.got)
la2 = LimitedApp()
with G.no_wait():
    rc, out = G.call(["gh", "issue", "view", "7", "--json", "milestone"], la2, sleep=slept.append)   # the app is limited now (marked above) and nothing is cached
assert rc == 1 and G.rate_limited(out) and la2.got == 0 and slept == [], "no_wait: a limited app is not called again, the pass just ends"
la3 = LimitedApp()
rc, out = G.call(["gh", "issue", "view", "7", "--json", "milestone"], la3, sleep=slept.append)       # outside no_wait the old retry loop still runs
assert la3.got >= 1, "outside no_wait calls behave as before"
G.LIMITED.unlink(missing_ok=True)
print("ok #911 no_wait: a rate-limited pass returns at once")

G.CALLS.write_text("\n".join([f"{int(NOW)} app owner_q:api graphql", f"{int(NOW)} cost gate graphql_cost=9", f"{int(NOW)} cost gate graphql_cost=9",
                               f"{int(NOW)} cost refresh graphql_cost=11"]) + "\n")
rep = G.graphql_report(NOW - 60, NOW + 60)
assert "refresh cost: 11 points" in rep and "gate cost: 18 points" in rep, rep
G.log_cost("gate", 4, now=NOW)
assert "gate cost: 22 points" in G.graphql_report(NOW - 60, NOW + 60)
print("ok #911 per-reader GraphQL cost logged and reported")
# #2291: points per caller; a synthetic burst of 1501 GraphQL calls in one hour -> exactly one alarm naming the top caller
G.CALLS.write_text("")
G.log_cost("gate", 9, now=NOW, caller="owner_q:api"); G.log_cost("refresh", 11, now=NOW, caller="ghcache:api")
G.log_cost("gate", 4, now=NOW, caller="owner_q:api")
assert G.points_by_caller(NOW - 60, NOW + 60) == {"owner_q:api": 13, "ghcache:api": 11}, G.points_by_caller(NOW - 60, NOW + 60)
assert "13  owner_q:api" in G.graphql_report(NOW - 60, NOW + 60)
G.CALLS.write_text("")
for i in range(1000): G.note_call(NOW - 3000 + i, "app", "console:pr", "pr_list")
for i in range(500): G.note_call(NOW - 1000 + i // 5, "app", "orch:issue", "issue_list")
for i in range(300): G.note_call(NOW - 500, "app", "x:api", "repos/{o}/{r}/issues")   # REST: not counted
_told, _st = [], Path(os.environ["RUNNER_RUNS"]) / "gql_alarm_t.json"
assert G.gql_alarm(NOW, tell=_told.append, state=_st) == "" and not _told, "1500 calls is not above the limit"
G.note_call(NOW - 10, "app", "orch:issue", "issue_list")
assert "1501/h" in G.gql_alarm(NOW, tell=_told.append, state=_st) and "console:pr 1000" in _told[0], _told
assert G.gql_alarm(NOW + 60, tell=_told.append, state=_st) == "" and len(_told) == 1, "exactly one alarm per hour"
print("ok #2291 GraphQL points per caller, one alarm above 1500 calls/h")
# #1120: main CI result from the same refresh query (no extra call)
assert "defaultBranchRef" in G._Q
_mc = G.main_ci_of({"main": {"name": "main", "target": {"oid": "abc", "committedDate": "2026-11-28T10:00:00Z", "statusCheckRollup": {"state": "SUCCESS"}}}}, now=5)
assert _mc == {"state": "SUCCESS", "oid": "abc", "committedDate": "2026-11-28T10:00:00Z", "at": 5}, _mc
assert G.main_ci_of({"main": {"target": {"oid": "x", "statusCheckRollup": None}}}, 1)["state"] == ""
assert G.main_ci_of({}) is None
_mp = Path(os.environ["RUNNER_RUNS"]) / "main_ci_t.json"
G.write_main_ci({"main": {"target": {"oid": "abc", "statusCheckRollup": {"state": "FAILURE"}}}}, now=7, path=_mp)
assert json.loads(_mp.read_text())["state"] == "FAILURE"
print("ok #1120 main_ci.json from the refresh")


# ---------- #1104 budget guard: levels from headers, background readers slow down, the merger keeps reading ----------
import budget as B
B.level = real_level
assert B.parse_headers("HTTP/2 200\nX-Ratelimit-Limit: 5000\nX-Ratelimit-Remaining: 1500\n\n{}") == (1500, 5000) and B.parse_headers("{}") is None
B.STATE.unlink(missing_ok=True); B.LOG.unlink(missing_ok=True)
G.CACHE.unlink(missing_ok=True); G.CALLS.write_text(""); G.LIMITED.unlink(missing_ok=True)
assert B.level() == "normal"
class Fake:
    got = 0
    def __call__(self): Fake.got += 1; return 0, "HTTP/2 200\nX-Ratelimit-Limit: 5000\nX-Ratelimit-Remaining: %d\n\n[]" % REM[0]
REM = [3000]
read = ["gh", "api", "repos/x/y/branches/main"]
def as_caller(name, cmd, now):
    old = sys.argv[0]; sys.argv[0] = name + ".py"
    try: return G.call(cmd, Fake(), now=now)
    finally: sys.argv[0] = old
assert as_caller("watchdog", read, NOW)[0] == 0 and B.level(now=NOW) == "normal"      # 60% left (the answer's headers)
REM[0] = 1800; B.STATE.unlink(missing_ok=True); as_caller("watchdog", read, NOW + 100)                           # headers say 36%: slow
assert B.level(now=NOW + 100) == "slow", B.pct(now=NOW + 100)
assert as_caller("watchdog", read, NOW + 200)[0] == 0, "slow: the first read goes through"
Fake.got = 0
assert as_caller("watchdog", read, NOW + 210)[0] == 1 and Fake.got == 0, "slow: a second read within the gap is refused"
assert as_caller("watchdog", read, NOW + 200 + B.SLOW_GAP + 1)[0] == 0, "slow: one read per gap"
B.observe("app", 500, 5000, now=NOW)                                            # 10%: critical
assert B.level(now=NOW) == "critical"
Fake.got = 0
rc, out = as_caller("watchdog", read, NOW + 900)
assert rc == 1 and "budget guard" in out and Fake.got == 0, "critical: a background reader makes no call"
assert as_caller("merge", read, NOW + 900)[0] == 0 and as_caller("canary", read, NOW + 900)[0] == 0, "critical: the merger and canary still read"
assert as_caller("watchdog", ["gh", "pr", "comment", "5", "--body", "x"], NOW + 900)[0] == 0, "writes are never slowed"
REM[0] = 4900; B.observe("app", 4900, 5000, now=NOW)                          # reset
assert B.level(now=NOW + 1000) == "normal" and as_caller("watchdog", read, NOW + 1000)[0] == 0, "back to normal at the reset"
# the rate log: one line per 5 min, per-reader counts, 14 days kept
B.LOG.unlink(missing_ok=True)
calls = [(NOW + 1000, "app", "watchdog:api", ""), (NOW + 1001, "app", "watchdog:api", ""), (NOW + 1002, "app", "merge:api", "")]
l1 = B.log_line(calls, now=NOW + 1010, prune_now=NOW)
assert l1 and "watchdog:api=2" in l1 and "merge:api=1" in l1 and " normal " in l1, l1
assert B.log_line(calls, now=NOW + 1100) is None and B.log_line(calls, now=NOW + 1010 + 300, prune_now=NOW)
B.LOG.write_text(f"{NOW - 15 * 86400} normal 99% old\n" + B.LOG.read_text())
B.log_line(calls, now=NOW + 1010 + 700, prune_now=NOW)   # #3420: pruning follows REAL time (a test gives it)
assert len(B.LOG.read_text().splitlines()) == 3, "the 14-day-old line is dropped"
# recovery through the REAL path (no `-i` answers): critical / slow, GitHub already back at 100%, the watchdog refresh must clear the level
def real_refresh(pct_left, state_pct, who_level, now):
    B.observe("app", state_pct * 50, 5000, now=now - 60)
    assert B.level(now=now) == who_level, (B.level(now=now), state_pct)
    def fake(cmd):
        if cmd[:3] == ["gh", "api", "rate_limit"]:
            r = {"limit": 5000, "remaining": pct_left * 50, "reset": now + 900}
            return 0, json.dumps({"resources": {"core": r, "graphql": r}})
        return fake_gh(cmd)
    def run(cmd):
        old = sys.argv[0]; sys.argv[0] = "watchdog.py"
        try: return G.call(cmd, lambda: fake(cmd), now=now)
        finally: sys.argv[0] = old
    n0 = len(G._lines(G.CALLS))
    G.CACHE.unlink(missing_ok=True)
    rc, out = run(["gh", "api", "rate_limit"])
    assert rc == 0, "the free rate_limit read is never refused: " + out
    B.observe("app", state_pct * 50, 5000, now=now - 60)
    G.refresh(run, now=now)
    return B.level(now=now)
assert real_refresh(100, 10, "critical", NOW + 5000) == "normal", "critical: the refresh runs and the level recovers"
B.STATE.unlink(missing_ok=True)
assert real_refresh(100, 30, "slow", NOW + 6000) == "normal", "slow: both reads of the refresh go through, the level recovers"
B.observe("app", 500, 5000, now=NOW + 7000)
assert B.level(now=NOW + 7000) == "critical" and B.level(now=NOW + 7000 + B.STALE_S + 1) == "normal", "a reading older than 1 h is unknown"
B.STATE.unlink(missing_ok=True)
# the slow gap is kept in gh_budget.json: a new process (fresh module state) still sees it
B.observe("app", 1500, 5000, now=NOW + 8000)
assert B.allow("x", now=NOW + 8001)[0] and not B.allow("x", now=NOW + 8002)[0] and B.pct(now=NOW + 8002) == 30, "gap persisted next to the readings"
# #1109: a simulated busy hour at 30% left: every background reader is held to its share, the merger is never refused
B.STATE.unlink(missing_ok=True); B.observe("app", 1500, 5000, now=NOW + 9000)
done = {}; refused_merge = 0
for sec in range(0, 3600):
    for rd in ("watchdog", "panel", "dashboard", "ai_observer"):
        if B.allow(rd, now=NOW + 9001 + sec)[0]: done[rd] = done.get(rd, 0) + 1
    refused_merge += not B.allow("merge", now=NOW + 9001 + sec)[0]
assert refused_merge == 0, "the merger is never starved"
assert done["watchdog"] > done["panel"] > 0 and done["panel"] == done["dashboard"] == done["ai_observer"], done
assert all(n <= 3600 / B.gap(rd) + 1 for rd, n in done.items()), "no reader exceeds its share"
B.observe("app", 500, 5000, now=NOW + 9000 + 3700)                    # critical in the same busy hour: background refused, merger reads
assert not B.allow("watchdog", now=NOW + 12700)[0] and B.allow("merge", now=NOW + 12700)[0]
B.STATE.unlink(missing_ok=True)
print("ok #1109 per-reader shares in a busy hour")
print("ok #1104 budget guard: levels, slow-down, merger priority, rate log")

# ---------- #1102: conditional requests (ETag / 304) for every repeated REST read ----------
import shutil, io
B.STATE.unlink(missing_ok=True)                                      # the #1104 tests above left a 'slow' reading behind
def etag_srv(pages, fail=None):
    """A fake GitHub REST endpoint behind `gh api -i`: pages = {n: body}; an If-None-Match that equals the page's current ETag -> 304 (gh: rc 1,
    'gh: HTTP 304'), else 200 with ETag + Link rel=next. Records the conditions it saw, per page."""
    class S: pass
    s = S(); s.pages, s.seen, s.etag, s.fail = pages, [], {n: f'"e-{n}-1"' for n in pages}, fail
    def bump(n, body): s.pages[n] = body; s.etag[n] = '"e-%d-%d"' % (n, len(s.seen) + 1000 + len(body))
    s.bump = bump
    def fn(cmd):
        args = cmd[2:]
        cond = next((args[i + 1].split(": ", 1)[1] for i, a in enumerate(args) if a == "-H" and args[i + 1].startswith("If-None-Match")), None)
        url = next(a for a in args if a.startswith("repos/"))
        n = int(re.search(r"[?&]page=(\d+)", url)[1]) if re.search(r"[?&]page=(\d+)", url) else 1
        s.seen.append((n, cond, "--paginate" in args, "-i" in args))
        if s.fail: return s.fail(cmd, cond)
        hdr = f'etag: {s.etag[n]}\r\ncontent-type: application/json\r\n'
        if cond == s.etag[n]: return 1, f"HTTP/2.0 304 Not Modified\r\n{hdr}\r\ngh: HTTP 304"
        if n + 1 in s.pages: hdr += f'link: <https://api.github.com/{url.split("?")[0]}?page={n + 1}>; rel="next"\r\n'
        return 0, f"HTTP/2.0 200 OK\r\n{hdr}\r\n{s.pages[n]}"
    return s, fn

def rd(cmd, fn, who="app", now=NOW + 9000, alt=None):
    c = list(cmd); before = list(c)
    rc, out = G.call(c, lambda: fn(c), now=now, who=who, alt=alt)
    assert c == before, "call() restores the command it was given"
    return rc, out

U = f"repos/{R}/issues/77/comments"
srv, fn = etag_srv({1: '[{"id":1}]'})
shutil.rmtree(G.ETAGS, ignore_errors=True)
assert rd(["gh", "api", U], fn) == (0, '[{"id":1}]'), "first read: 200, the body without the -i headers"
assert srv.seen == [(1, None, False, True)], srv.seen
assert rd(["gh", "api", U], fn) == (0, '[{"id":1}]') and srv.seen[-1][1] == '"e-1-1"', "second read sends If-None-Match; a 304 returns the stored body, rc 0"
srv.bump(1, '[{"id":1},{"id":2}]')
assert rd(["gh", "api", U], fn) == (0, '[{"id":1},{"id":2}]'), "a 200 replaces the stored copy"
assert rd(["gh", "api", U], fn) == (0, '[{"id":1},{"id":2}]') and srv.seen[-1][1] == srv.etag[1], "...and the next 304 serves the new one"
print("ok #1102 ETag: 200 stores, 304 serves the stored body, a 200 replaces it")

# the same read with --jq: the stored copy is the caller's own (post-jq) output; another command line is another entry
srv2, fn2 = etag_srv({1: '[{"id":5}]'})
J = ["gh", "api", f"repos/{R}/issues/78/comments", "--jq", ".[].id"]
assert rd(J, lambda c: (0, "HTTP/2.0 200 OK\r\netag: \"j1\"\r\n\r\n5") if not any("If-None-Match" in a for a in c) else (1, "HTTP/2.0 304 Not Modified\r\netag: \"j1\"\r\n\r\ngh: HTTP 304")) == (0, "5")
assert rd(J, lambda c: (0, "WRONG") if not any("If-None-Match" in a for a in c) else (1, "HTTP/2.0 304 Not Modified\r\netag: \"j1\"\r\n\r\ngh: HTTP 304")) == (0, "5"), "--jq read: 304 returns the stored jq output"
assert rd(["gh", "api", f"repos/{R}/issues/78/comments", "--jq", ".[].body"], lambda c: (0, "HTTP/2.0 200 OK\r\netag: \"j1\"\r\n\r\nB")) == (0, "B"), "a different --jq is a different entry"

# per identity: the owner login has its own ETag (an App ETag is not sent as the owner)
srv3, fn3 = etag_srv({1: "[]"})
U3 = f"repos/{R}/issues/79/comments"
rd(["gh", "api", U3], fn3, who="app"); rd(["gh", "api", U3], fn3, who="owner")
assert [x[1] for x in srv3.seen] == [None, None], "the owner's first read is unconditional"
rd(["gh", "api", U3], fn3, who="owner"); rd(["gh", "api", U3], fn3, who="app")
assert all(x[1] for x in srv3.seen[2:]), "each identity then sends its own condition"
print("ok #1102 ETag: per --jq command line and per identity")

# paged read (--paginate): one request per page, each with its own ETag; 304 on all pages returns all pages; one changed page is read again
srv4, fn4 = etag_srv({1: '[{"id":1}]', 2: '[{"id":2}]', 3: '[{"id":3}]'})
P = ["gh", "api", f"repos/{R}/issues/80/comments", "--paginate"]
rc, out = rd(P, fn4)
assert (rc, out) == (0, '[{"id":1},{"id":2},{"id":3}]'), (rc, out)    # like gh --paginate: the pages of a JSON array are ONE array
assert [x[0] for x in srv4.seen] == [1, 2, 3] and not any(x[2] for x in srv4.seen), "one request per page, never --paginate (an ETag is per page)"
srv4.seen.clear()
assert rd(P, fn4) == (0, '[{"id":1},{"id":2},{"id":3}]') and all(x[1] for x in srv4.seen) and len(srv4.seen) == 3, "all pages 304 -> all pages from the store"
srv4.bump(3, '[{"id":3},{"id":4}]')                                  # only the LAST page changes (a new comment): page 1 stays 304
srv4.seen.clear()
assert rd(P, fn4) == (0, '[{"id":1},{"id":2},{"id":3},{"id":4}]'), "a changed last page is never hidden by an unchanged first page"
assert rd(P, fn4)[1].endswith('{"id":3},{"id":4}]')
JP = P + ["--jq", ".[].id"]                                         # --paginate --jq: gh joins the per-page jq outputs
srv4b, fn4b = etag_srv({1: "1\n", 2: "2\n"}); shutil.rmtree(G.ETAGS, ignore_errors=True)
assert rd(JP, fn4b) == (0, "1\n2\n") and rd(JP, fn4b) == (0, "1\n2\n") and srv4b.seen[-1][1], "paged --jq read: per-page outputs joined, 304 from the store"
# a last page of exactly 100 items is not stored: the 101st item would open page 2 without changing this page
full = ", ".join('{"id":%d}' % k for k in range(100))
srv4c, fn4c = etag_srv({1: "[" + full + "]"}); shutil.rmtree(G.ETAGS, ignore_errors=True)
rd(P, fn4c); srv4c.seen.clear(); rd(P, fn4c)
assert srv4c.seen[0][1] is None, "a possibly full last page is always read again"
print("ok #1102 ETag: paged read keeps an ETag and a body per page")

# a missing or broken stored copy never serves old data: the read is made again without the condition
srv5, fn5 = etag_srv({1: '[{"id":9}]'})
U5 = ["gh", "api", f"repos/{R}/issues/81/comments"]
rd(U5, fn5)
for f in G.ETAGS.glob("*.json"): f.write_text("{not json", encoding="utf-8")
srv5.seen.clear()
assert rd(U5, fn5) == (0, '[{"id":9}]') and srv5.seen[0][1] is None, "a broken stored copy: read plain"
srv5.seen.clear(); rd(U5, fn5)
assert srv5.seen[0][1], "...and it is stored again"
def vanish(cmd, cond):                                               # the copy disappears between the condition and the 304
    for f in G.ETAGS.glob("*.json"): f.unlink()
    vanish.n = getattr(vanish, "n", 0) + 1
    return (1, 'HTTP/2.0 304 Not Modified\r\netag: "e-1-1"\r\n\r\ngh: HTTP 304') if cond else (0, 'HTTP/2.0 200 OK\r\netag: "e-1-1"\r\n\r\n[{"id":9}]')
srv5.fail = vanish; srv5.seen.clear()
assert rd(U5, fn5) == (0, '[{"id":9}]') and [x[1] is None for x in srv5.seen] == [False, True], "a 304 without a stored copy: read again without the condition"
srv5.fail = None
# a 304 we did not ask for is not data
srv5.fail = lambda cmd, cond: (1, 'HTTP/2.0 304 Not Modified\r\n\r\ngh: HTTP 304') if not cond else (0, 'HTTP/2.0 200 OK\r\n\r\n[{"id":10}]')
shutil.rmtree(G.ETAGS, ignore_errors=True)
rc, out = rd(U5, fn5)
assert rc == 1 and "304" in out and "[{" not in out, "a 304 with nothing stored is returned as the error it is (never as data)"
srv5.fail = None
print("ok #1102 ETag: missing / broken stored copy -> unconditional read")

# an error answer to a conditional read is never old data: read again without the condition and give that answer
srv6, fn6 = etag_srv({1: '[{"id":1}]'})
U6 = ["gh", "api", f"repos/{R}/issues/82/comments"]
rd(U6, fn6)
def boom(cmd, cond):
    return (1, "HTTP/2.0 500 Server Error\r\n\r\n{}\ngh: HTTP 500") if cond else (1, "gh: Not Found (HTTP 404)")
srv6.fail = boom; srv6.seen.clear()
assert rd(U6, fn6) == (1, "gh: Not Found (HTTP 404)"), "the caller gets the plain read's answer (no headers, no old body)"
assert [x[1] is None for x in srv6.seen] == [False, True], srv6.seen
srv6.fail = None; srv6.seen.clear(); rd(U6, fn6)
assert srv6.seen[0][1] is None, "an error clears the stored copy: the next read is plain again"
# a rate-limit answer is still a rate limit (retried by call() as before), the body without headers
rl = etag_srv({1: "[]"})[0]; n_rl = []
def rl_fn(cmd):
    n_rl.append(1)
    return (1, 'HTTP/2.0 403 Forbidden\r\n\r\n{"message":"API rate limit exceeded"}\ngh: API rate limit exceeded (HTTP 403)') if len(n_rl) == 1 else (0, 'HTTP/2.0 200 OK\r\netag: "r1"\r\n\r\n[]')
c = ["gh", "api", f"repos/{R}/issues/83/comments"]
assert G.call(c, lambda: rl_fn(c), now=NOW + 9100, sleep=lambda s: None, who="app") == (0, "[]") and len(n_rl) == 2
print("ok #1102 ETag: an error answer never serves old data; a rate limit is still retried")

# owner-gate / answer-record reads see a new comment on the next read
srv7, fn7 = etag_srv({1: '[{"id":1,"body":"q"}]'})
U7 = ["gh", "api", f"repos/{R}/issues/84/comments"]
with G.gate_read():
    assert rd(U7, fn7)[1] == '[{"id":1,"body":"q"}]'
    srv7.bump(1, '[{"id":1,"body":"q"},{"id":2,"body":"OWNER ANSWER: yes"}]')
    assert rd(U7, fn7)[1].endswith('"OWNER ANSWER: yes"}]'), "a new comment is on the next read (the server's 304 only when nothing changed)"
    assert rd(U7, fn7)[1].endswith('"OWNER ANSWER: yes"}]')
print("ok #1102 ETag: gate and answer-record reads see a new comment at once")

# what is NOT conditional: writes, GraphQL, the free rate_limit read, gh issue/pr commands, a caller's own -i / -H / --input
for cmd in (["gh", "api", "graphql", "-f", "query=query{viewer{login}}"], ["gh", "api", "rate_limit"], ["gh", "issue", "view", "5", "--json", "title"],
            ["gh", "api", "-X", "POST", f"repos/{R}/issues/9/comments", "-f", "body=x"], ["gh", "api", "-i", f"repos/{R}/issues/9"],
            ["gh", "api", "-H", "Accept: x", f"repos/{R}/issues/9"], ["gh", "api", f"repos/{R}/issues/9", "--input", "-"]):
    seen = []
    G.call(list(cmd), lambda c=cmd: (seen.append(list(c)), (0, "x"))[1], now=NOW + 9200)
    assert seen == [cmd] or cmd[:3] == ["gh", "issue", "view"], ("must run exactly as given", cmd, seen)
print("ok #1102 ETag: only plain REST GET reads are conditional")

# #1086 per-reader counts: 200 and 304 calls apart, saved calls per reader
import budget as B2
G.CALLS.write_text("", encoding="utf-8")
srv8, fn8 = etag_srv({1: "[]"})
U8 = ["gh", "api", f"repos/{R}/issues/85/comments"]
old = sys.argv[0]; sys.argv[0] = "watchdog.py"
try:
    for k in range(4): rd(U8, fn8, now=NOW + 9300 + k)
    sys.argv[0] = "merge.py"; rd(U8, fn8, now=NOW + 9310)
finally: sys.argv[0] = old
by = G.saved_by_reader(NOW + 9000, NOW + 9400)
assert by == {"watchdog": (1, 3), "merge": (0, 1)}, by
assert all(t for t, *_ in G._calls()) and len(G._calls()) == 1, "calls/min and the rate log count only the calls that count against the limit (200s)"
assert "watchdog: 1 counted, 3 saved (304)" in G.saved_report(NOW + 9000, NOW + 9400) and "saved 75%" in G.saved_report(NOW + 9000, NOW + 9400), G.saved_report(NOW + 9000, NOW + 9400)
B2.LOG.unlink(missing_ok=True)
line = B2.log_line(G._calls(), NOW + 9400, saved=G._saved_calls())
assert "readers: watchdog:api=1" in line and "304: merge:api=1 watchdog:api=3" in line, line
import budget_watch as BW
assert BW.week_stats({}, [line], NOW + 9401)[0] == 1, "the weekly call count ignores the 304 group"
# #5696 the call log (2 h, 17,000 lines) is parsed only by the call that writes the 5-minute rate line; that line has the numbers of the whole log, as before
T0 = NOW + 9400; parses, real_parse = [], G._parse_calls
G.CALLS.write_text("".join(f"{T0 + 299} app {c}{e}\n" for c, e in (("watchdog:api", ""), ("watchdog:api", ""), ("merge:api", ""), ("watchdog:api", " x 304"))), encoding="utf-8")
G._parse_calls = lambda: parses.append(1) or real_parse()
try:
    for k in range(5): assert G._call(["gh", "issue", "comment", "5", "--body", "x"], lambda: (0, "ok"), now=T0 + 10 + k)[0] == 0
    assert parses == [] and len(B2.LOG.read_text(encoding="utf-8").splitlines()) == 1, "inside 5 minutes: no parse, no line"
    want = f"{T0 + 300} "
    assert G._call(["gh", "issue", "comment", "5", "--body", "x"], lambda: (0, "ok"), now=T0 + 300)[0] == 0
    assert G._call(["gh", "issue", "comment", "5", "--body", "x"], lambda: (0, "ok"), now=T0 + 301)[0] == 0
finally: G._parse_calls = real_parse
due = B2.LOG.read_text(encoding="utf-8").splitlines()[-1]
assert parses == [1], ("the due call: one parse, the next one none", parses)
assert due.startswith(want) and "watchdog:api=2" in due and "merge:api=1" in due and due.endswith("304: watchdog:api=1"), due
print("ok #1102 per-reader counts: 200 and 304 calls apart")

# ---------- #1108: PR lists with checks and merge state come from the one refresh query ----------
assert "mergeStateStatus" in G._PRS and "statusCheckRollup" in G._PRS and "mergeStateStatus" in G._Q, "one query carries the checks and the merge state"
import conflicts as CF
_pr = G._flat({"number": 7, "url": "u", "title": "t", "headRefName": "lane/7", "body": "Fixes #7", "state": "OPEN", "isDraft": False, "mergedAt": None,
               "createdAt": "2026-11-26T10:00:00Z", "updatedAt": "2026-11-26T10:00:00Z", "closedAt": None, "labels": {"nodes": []}, "mergeable": "CONFLICTING",
               "mergeStateStatus": "DIRTY", "autoMergeRequest": None, "closingIssuesReferences": {"nodes": []}, "headRefOid": "a" * 40,
               "commits": {"nodes": [{"commit": {"committedDate": "2026-11-26T10:00:00Z", "statusCheckRollup": {"state": "SUCCESS"}}}]},
               "comments": {"totalCount": 0, "nodes": []}})
_cmd = ["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", CF.FIELDS]
G._save({"ts": time.time(), "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [_pr], "prs_complete": True, "open_prs": 1})
G.DIRTY.write_text("", encoding="utf-8")
_ans = G.answer(_cmd)
assert _ans and json.loads(_ans[1])[0]["mergeStateStatus"] == "DIRTY", "the conflicts reader is answered from the cache (before: one real call a tick)"
_t = time.time()
G.CALLS.write_text(f"{_t:.0f} app conflicts:pr pr_list\n{_t:.0f} app conflicts:pr pr_list\n{_t:.0f} app watchdog:pr pr_view\n{_t:.0f} app watchdog:api graphql\n", encoding="utf-8")
assert G.pr_reads(_t - 5, _t + 5) == {"conflicts:pr": 2, "watchdog:pr": 1}, "counts of the real PR reads per reader"
G.CALLS.write_text("", encoding="utf-8")
assert G.pr_reads(_t - 5, _t + 5) == {}, "after: no real PR read"
print("ok #1108 PR lists with checks from one query; real PR reads counted")

# ---------- #1248: why a PR read still goes to GitHub, and the writes that dropped every PR list for nothing ----------
G.DIRTY.write_text("", encoding="utf-8")
_n = time.time()
G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [_pr], "prs_complete": True, "open_prs": 1})
_why = lambda *c: G.pr_miss_reason(list(c), now=_n + 1)
assert _why("gh", "pr", "view", "7", "--json", "files") == "field:files", "a field the one query lacks is named"
assert _why("gh", "pr", "checks", "7", "--json", "name,bucket") == "checks", "`gh pr checks` has no cached form"
G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [_pr], "prs_complete": False, "open_prs": 1})
assert _why("gh", "pr", "list", "--state", "all", "--limit", "500", "--json", "number") == "incomplete", "more PRs than the query holds"
G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [_pr], "prs_complete": True, "open_prs": 1})
assert _why("gh", "pr", "view", "7", "--json", "number", "-q", ".number") == "flag", "a flag the cache cannot honour"
assert _why("gh", "pr", "view", "8", "--json", "number") == "unknown-pr"
G.mark_dirty("7", now=_n + 2, kind="pr")
assert G.pr_miss_reason(["gh", "pr", "list", "--state", "open", "--json", "number"], now=_n + 3) == "dirty", "a PR write drops the PR lists until the next refresh"
assert G.pr_miss_reason(["gh", "pr", "view", "7", "--json", "number"], now=_n + 3) == "dirty"
G.DIRTY.write_text("", encoding="utf-8")
assert _why("gh", "pr", "list", "--head", "lane/9999", "--state", "open", "--json", "number") == "empty", "note of PR #2136: an empty --head list that goes to GitHub is named 'empty', not 'other'"
assert G.pr_miss_reason(["gh", "pr", "list", "--state", "open", "--json", "number"], now=_n + 500) == "stale"
assert _why("gh", "pr", "list", "--state", "open", "--json", "number") == "", "a read the cache answers has no miss reason"
G.CALLS.write_text("", encoding="utf-8"); G.MISS_LOG.write_text("", encoding="utf-8")
G.call(["gh", "pr", "view", "7", "--json", "reviewDecision"], lambda: (0, "{}"), now=_n + 1)
G.call(["gh", "pr", "view", "7", "--json", "number"], lambda: (0, "{}"), now=_n + 1)
assert [l.split()[1] for l in G.MISS_LOG.read_text(encoding="utf-8").splitlines()] == ["field:reviewDecision"], "only the real PR read is logged, with its reason"   # #2438: files are a REST read now (no GraphQL, nothing to log)
assert "field:reviewDecision 1" in G.pr_miss_report(_n - 5, _n + 5), G.pr_miss_report(_n - 5, _n + 5)
# every PR read the runner and watchdog make in their loops is answered by the one query (a new field in a caller must be added to the query, or this fails)
import re as _re
_cached = G._flat({**{k: None for k in ("number", "url", "title", "headRefName", "body", "state", "isDraft", "mergedAt", "createdAt", "updatedAt", "closedAt",
                      "mergeable", "mergeStateStatus", "autoMergeRequest", "headRefOid", "baseRefName")}, "labels": {"nodes": []}, "closingIssuesReferences": {"nodes": []},
                   "commits": {"nodes": [{"commit": {"committedDate": "x", "statusCheckRollup": {"state": "SUCCESS"}}}]}, "comments": {"totalCount": 0, "nodes": []}})
G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [{**_cached, "number": 7}], "prs_complete": True, "open_prs": 1})
_loop_reads = {}
for _f, _pat in (("watchdog.py", r'R\.gh\("pr", "list"[^\n]*"--json", "([^"]+)"'), ("watchdog.py", r'gh\("pr", "view", str\(pr\), "--json", "([^"]+)"'),
                 ("runner.py", r'gh\("pr", "list"[^\n]*"--json", "([^"]+)"'), ("runner.py", r'gh\("pr", "view", str\(pr\), "--json", "([^"]+)"'),
                 ("conflicts.py", r'gh\("pr", "list"[^\n]*"--json", (FIELDS)\)')):
    for _m in _re.finditer(_pat, Path(__file__).with_name(_f).read_text(encoding="utf-8")):
        _loop_reads[(_f, _m[1])] = _m[1] if _m[1] != "FIELDS" else CF.FIELDS
assert len(_loop_reads) >= 8, ("the scan found the callers", sorted(_loop_reads))
_known_real = {"files"}      # merge_block reads the PR files: a handful of times per merge, never in a poll loop
_bad = sorted((k, v) for k, v in _loop_reads.items() if G.answer(["gh", "pr", "view", "7", "--json", v], now=_n + 1) is None and not (set(v.split(",")) & _known_real))
assert not _bad, ("PR reads of the runner/watchdog the one query cannot answer", _bad)
# a comment edit/delete (REST issues/comments/<id>) used to be an unknown write: every cached list and view dropped until the next refresh
_c = ["gh", "api", "-X", "PATCH", f"repos/{R}/issues/comments/555", "-f", "body=x"]
assert G.write_target(_c) == "?" and G.write_kind(_c) == "issue", (G.write_target(_c), G.write_kind(_c))
G.DIRTY.write_text("", encoding="utf-8")
G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs": [_pr], "prs_complete": True, "open_prs": 1})
G.call(_c, lambda: (0, "{}"), now=_n + 1)
assert G.answer(["gh", "pr", "list", "--state", "open", "--json", "number"], now=_n + 5) is not None, "a comment edit leaves the PR list cached"
assert G.answer(["gh", "pr", "view", "7", "--json", "number"], now=_n + 5) is None, "the one PR/issue view stays careful (the comment may be on it)"
G.DIRTY.write_text("", encoding="utf-8")
print("ok #1248 PR read misses get a reason; comment writes keep the PR lists cached")

# ---------- #1240: a rate-limit error answer is never replayed from the cache ----------
RLB = '{"message":"API rate limit exceeded for installation ID 1.","documentation_url":"x"}'
U6 = f"repos/{R}/issues/90/comments"
shutil.rmtree(G.ETAGS, ignore_errors=True)
G.LIMITED.unlink(missing_ok=True)
# 1) a 200 whose body is a rate-limit error is not stored as a normal result
assert rd(["gh", "api", U6], lambda c: (0, 'HTTP/2.0 200 OK\r\netag: "rl1"\r\n\r\n' + RLB))[0] == 1, "the error body is an error, not data"
assert not list(G.ETAGS.glob("*.json")), "...and it is not stored"
assert G.is_limited("app", NOW + 9000), "a real, current rate limit still backs off (marked limited)"
G.LIMITED.unlink(missing_ok=True)
def plant(cmd, etag, out):                                           # an old cache file written before the fix
    f = G._etag_path("app", cmd, 1); G.ETAGS.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"etag": etag, "out": out, "next": False, "ts": NOW + 9000}), encoding="utf-8")
# 2) a stored error (old cache file) is purged and the call is retried once, without a condition
seen6 = []
def fn6(c):
    seen6.append(any("If-None-Match" in a for a in c))
    return 0, 'HTTP/2.0 200 OK\r\netag: "ok1"\r\n\r\n[{"id":6}]'
plant(["gh", "api", U6], '"rl1"', RLB)
assert len(list(G.ETAGS.glob("*.json"))) == 1
assert rd(["gh", "api", U6], fn6) == (0, '[{"id":6}]') and seen6 == [False], (seen6, "a cached error is purged: one plain retry")
# 3) a runner/watchdog pass (no waiting) does not skip on a stored error
plant(["gh", "api", U6], '"rl2"', RLB)
seen6.clear()
with G.no_wait():
    assert rd(["gh", "api", U6], fn6)[0] == 0, "the pass is not skipped by a cached rate-limit error"
# 4) the watchdog purge removes only the stored errors
plant(["gh", "api", "x"], '"rl3"', RLB)
G._etag_store(G._etag_path("app", ["gh", "api", "y"], 1), '"fine"', '[{"id":1}]', NOW + 9000)
assert G.purge_rate_limited() == 1 and len(list(G.ETAGS.glob("*.json"))) == 2 and not G.is_limited("app"), "other cache files stay"
print("ok #1240 rate-limit error answers are never replayed from the cache")

# ---------- #1247: the guard reads the real GraphQL rateLimit (remaining, limit, resetAt), not only the REST rate_limit ----------
import datetime as _dt
B.STATE.unlink(missing_ok=True); G.LIMITED.unlink(missing_ok=True)
_reset = NOW + 1800
_iso = _dt.datetime.fromtimestamp(_reset, _dt.timezone.utc).isoformat().replace("+00:00", "Z")
B.observe("app", 4300, 5000, now=NOW)                                   # the REST rate_limit says 86% ...
G.observe_gql({"rateLimit": {"cost": 1, "remaining": 1500, "limit": 5000, "resetAt": _iso}}, "app", now=NOW)   # ... the real GraphQL answer says 30%
assert B.pct("app", NOW + 1) == 30 and B.level("app", NOW + 1) == "slow", "the lower real GraphQL value wins; callers slow down before it is empty"
assert B.allow("watchdog", "app", NOW + 2)[0] and not B.allow("watchdog", "app", NOW + 3)[0], "slow: one read per gap"
G.observe_gql({"rateLimit": {"remaining": 0, "limit": 5000, "resetAt": _iso}}, "app", now=NOW + 10)
assert B.level("app", NOW + 11) == "critical" and not B.allow("watchdog", "app", NOW + 11)[0] and B.allow("merge", "app", NOW + 11)[0]
assert int(B.reset_at("app", NOW + 11)) == int(_reset), "the reset time comes from the real answer"
G.mark_limited("app", "API rate limit exceeded", now=NOW + 11)           # no Retry-After text: the retry time is the real reset
assert G._limits()["until"]["app"] == int(_reset - (NOW + 11)) + 1 + NOW + 11, G._limits()
G.mark_limited("owner", "API rate limit exceeded", now=NOW + 11)         # both identities limited (the owner reading is unknown here)
assert G.reset_wait(NOW + 11) == int(_reset - (NOW + 11)) + 1 or G.reset_wait(NOW + 11) == 60, G.reset_wait(NOW + 11)
assert G._limits()["until"]["app"] - (NOW + 11) > 1700, "the app's retry time is the real reset, not the 60 s default"
assert B.level("app", _reset + 1) == "normal", "after the reset the stored reading is unknown = normal"
G.mark_limited("owner", "retry-after: 42", now=NOW); assert G._limits()["until"]["owner"] == NOW + 42, "an explicit Retry-After still wins"
B.STATE.unlink(missing_ok=True); G.LIMITED.unlink(missing_ok=True)
print("ok #1247 guard reads the real GraphQL budget and reset")

# #1610: the merge guard's reads are never held by slow mode; the refusal names the pool; the log line names it
B.STATE.unlink(missing_ok=True); B.observe_rate({"core": [4500, 5000], "graphql": [1500, 5000]}, "app", now=NOW + 20000)
assert B.level(now=NOW + 20000) == "slow" and B.pool("app", NOW + 20000) == "app:graphql", B.pool("app", NOW + 20000)
assert B.allow("runner", "app", NOW + 20001)[0] and B.allow("runner", "app", NOW + 20002, merge_path=True)[0], "merge path passes in slow mode"
ok, why = B.allow("runner", "app", NOW + 20003)
assert not ok and "app:graphql" in why, why
B.observe_rate({"core": [500, 5000]}, "app", now=NOW + 20010)
assert not B.allow("runner", "app", NOW + 20011, merge_path=True)[0], "critical still stops the merge path"
B.observe_rate({"core": [4500, 5000], "graphql": [1500, 5000]}, "app", now=NOW + 20012); B.observe("app", 1500, 5000, now=NOW + 20013)
assert B.pool("app", NOW + 20014) == "app:core", "a later REST header reading is core, not the old graphql name"
B.observe_rate({"core": [1500, 5000]}, "app", now=NOW + 20020); B.LOG.unlink(missing_ok=True)
assert "pool=app:core" in B.log_line([], now=NOW + 20030)
B.observe_gql("app", 1000, 5000, None, now=NOW + 20031)                              # the real GraphQL answer is the low one: named apart
B.allow("lanes", "app", NOW + 20032)
assert B.pool("app", NOW + 20032) == "app:graphql-answer" and "app:graphql-answer" in B.allow("lanes", "app", NOW + 20033)[1], B.pool("app", NOW + 20032)
B.STATE.unlink(missing_ok=True); REM[0] = 1500; B.observe("app", 1500, 5000, now=NOW + 20100)
Fake.got = 0
r2, r3, r4 = (["gh", "api", f"repos/x/y/branches/b{i}"] for i in range(3)); G.CACHE.unlink(missing_ok=True)
as_caller("runner", r2, NOW + 20101)
with G.merge_reads(): assert as_caller("runner", r3, NOW + 20102)[0] == 0, "ghcache: merge_reads exempt in slow mode"
assert as_caller("runner", r4, NOW + 20103)[0] == 1, "a plain runner read is still held"
B.STATE.unlink(missing_ok=True)
print("ok #1610 merge guard reads are never slowed")
# #1610 Acceptance: in slow mode (a fresh runner read just made, so every plain runner read is inside its gap) a ready PR still
# merges in the same run, and a Tier R PR waits for the owner's merge-OK (MergeOkWaiting), never rc 7 / BLOCKED.
# The fake gh applies the real guard (G.read_allowed, the one ghcache.call uses) before it answers.
import contextlib
import fakegh
def _slow_ci(labels, exempt=True):
    B.STATE.unlink(missing_ok=True); B.observe_rate({"core": [1500, 5000], "graphql": [1500, 5000]}, "app")   # 30% left in both: slow (#5758: `gh pr view` is held by the GraphQL budget only)
    d = B._load(); d["_last"] = {"runner": time.time()}; B._save(d)                   # the runner read a moment ago
    assert B.level() == "slow"
    calls, posted = [], []
    pr_json = json.dumps({"isDraft": False, "labels": [{"name": l} for l in labels], "body": "Fixes #5", "title": "t", "files": [], "headRefName": "lane/5", "headRefOid": "a" * 40})
    def g(*a, **k):
        ok, why = G.read_allowed(["gh", *map(str, a)], "app")
        if not ok: calls.append(("refused",) + a); return 1, why
        calls.append(a)
        if reply := fakegh.main_ci_reply(a):
            return reply
        if a[:2] == ("pr", "view"):
            if "state,mergeable" in a: return 0, '{"state":"OPEN","mergeable":"MERGEABLE"}'
            if "headRefOid" in a: return 0, '{"headRefOid":"%s"}' % ("a" * 40)
            return 0, pr_json
        if a[:2] == ("issue", "view"): return 0, '{"labels":[]}'
        if a[:2] == ("pr", "checks"): return 0, '[{"name":"tools","bucket":"pass"}]'
        if a[:2] == ("pr", "merge") and "--auto" in a: return 0, "ok"
        return 0, ""
    saved = (RN.gh, RN.run, RN.remote.pr_where, RN.time.sleep, RN.MERGE_OK, RN.MERGE_OK_POST, RN.GATE, G.merge_reads, sys.argv[0])
    RN.gh, RN.run, RN.time.sleep = g, (lambda *a, **k: (0, "")), (lambda s: None)
    RN.HIS_REASON = lambda pr, log=None: ""      # #5299: tested in test_5299_no_merge_card.py
    RN.REVIEW_OK = lambda *a, **k: True      # #2644: the Opus-review log is tested in test_automerge_gate.py
    RN.remote.pr_where = lambda n, run=None, state="open", repo=None: (251, "lane/5", RN.REPO)
    RN.MERGE_OK = lambda pr, head, issues: "none"
    RN.MERGE_OK_POST = lambda pr, sha, issues, title, log: posted.append(pr)
    RN.GATE = lambda n: "none"
    if not exempt: G.merge_reads = contextlib.nullcontext                             # control: without the exemption the test must fail
    sys.argv[0] = "runner.py"                                                         # the reader is the runner (caller_of)
    try: return RN.ci_integrate(5, "wt", None, None, "a" * 40), calls, posted
    except RN.GateUnreadable as e: return e, calls, posted
    finally: RN.gh, RN.run, RN.remote.pr_where, RN.time.sleep, RN.MERGE_OK, RN.MERGE_OK_POST, RN.GATE, G.merge_reads, sys.argv[0] = saved
res, calls, _ = _slow_ci([])
assert res == (0, "merged PR #251") and ("pr", "merge", "251", "--squash", "--match-head-commit", "a" * 40) in [c[:6] for c in calls], (res, calls)
assert not any(c[0] == "refused" for c in calls), calls
res, calls, posted = _slow_ci(["owner-merge"])
assert isinstance(res, RN.MergeOkWaiting) and not res.unreadable and posted == [251], (res, calls)
assert any(c[:2] == ("pr", "merge") and "--disable-auto" in c for c in calls), "#2972: a Tier R PR waits for the merge-OK: an armed auto-merge is taken off first (it is still not refused, rc 7)"
res, calls, posted = _slow_ci(["owner-merge"], exempt=False)                          # control: the merge-OK read is refused...
assert isinstance(res, RN.GateUnreadable) and not isinstance(res, RN.MergeOkWaiting) and "budget wait" in str(res), res
assert not posted and not any(c[:2] == ("pr", "merge") for c in calls), calls          # ...it waits (GateUnreadable), never rc 7
res, calls, _ = _slow_ci([], exempt=False)
assert res != (0, "merged PR #251"), "without the exemption the ready PR is held: the test bites"
B.STATE.unlink(missing_ok=True)
print("ok #1610 slow mode: a ready PR merges in the same run, a Tier R PR waits for the merge-OK")

# ---------- #2249: a false local App-limited marker must not block writes ----------
G.LIMITED.unlink(missing_ok=True)
G.mark_limited("app", "GraphQL: API rate limit already exceeded for installation ID 1", now=time.time())
W = ["gh", "issue", "comment", "5", "--body", "x"]
REST_W = ["gh", "api", "-X", "POST", f"repos/{R}/issues/5/comments", "-f", "body=x"]
G.RATE_PROBE = lambda who: {"graphql": [4727, 5000], "core": [4989, 5000]}     # GitHub is fine
assert not G.limited_for("app", W) and not G.limited_for("app", REST_W), "healthy real limit: the marker is ignored"
G.RATE_PROBE = lambda who: {"graphql": [100, 5000], "core": [100, 5000]}       # really exhausted
assert G.limited_for("app", W), "a real exhausted limit still blocks"
G.RATE_PROBE = lambda who: {}                                                  # unknown: marker stands for GraphQL, never for REST
assert G.limited_for("app", W) and not G.limited_for("app", REST_W), "a GraphQL marker blocks GraphQL only, never REST"
G.LIMITED.unlink(missing_ok=True); G.mark_limited("app", "GraphQL: API rate limit already exceeded", now=time.time())
G.RATE_PROBE = lambda who: {"graphql": [4727, 5000]}
ran = []
rc, out = G.call(W, lambda: (ran.append(1), (0, "ok"))[1], alt=None)
assert (rc, out) == (0, "ok") and ran, "a write runs with a false marker"
G.LIMITED.unlink(missing_ok=True)
log = G.RUNS / "gh_limited_hits.log"; log.unlink(missing_ok=True)
G.mark_limited("app", "API rate limit exceeded", now=time.time())
assert log.exists() and "app" in log.read_text(encoding="utf-8"), "mark_limited logs its caller"
G.LIMITED.unlink(missing_ok=True)
G.RATE_PROBE = None
print("ok #2249 false limited marker")

print("ALL ghcache tests passed")

# #2185: the guard reads the LIVE remaining count: an old low GraphQL answer is superseded by a newer rate_limit reading, a newer low answer still counts
import budget as B2
B2.STATE.unlink(missing_ok=True)
B2.observe_gql("app", 1000, 5000, None, now=NOW)                 # stale: 20 % left (answer)
B2.observe("app", 4900, 5000, now=NOW + 60)                      # fresh rate_limit reading a minute later: 98 %
assert B2.pct("app", NOW + 61) == 98 and B2.level("app", NOW + 61) == "normal", B2.pct("app", NOW + 61)
B2.observe_gql("app", 1000, 5000, None, now=NOW + 70)            # a newer real answer is low again: it counts
assert B2.pct("app", NOW + 71) == 20, B2.pct("app", NOW + 71)
print("ok #2185 live remaining count")

# ---------- #2270: per-resource limit, owner fallback for reads, CLI mode, caller log ----------
G.LIMITED.unlink(missing_ok=True); G.RUNS.joinpath("gh_limited.log").unlink(missing_ok=True)
own_cache(80)
slept.clear()
rd = ["gh", "issue", "list", "--json", "milestone", "--repo", R + "x"]          # not answerable from the cache
# a GraphQL refusal on the first read: owner answers at once, no sleep, and the marker is graphql only
a_, o_ = ident("app", [LIM]), ident("owner", [])
assert G.call(rd, a_, sleep=fsleep, alt=o_, now=time.time()) == (0, "owner") and slept == [], (slept,)
assert G.is_limited("app", res="graphql") and not G.is_limited("app", res="core") and G.is_limited("app"), "marker per resource"
a_, o_ = ident("app", []), ident("owner", [])
r_ = G.call(["gh", "api", f"repos/{R}/pulls"], a_, sleep=fsleep, alt=o_, now=time.time()); assert r_ == (0, "app"), (r_, G._limits())
log_ = G.RUNS.joinpath("gh_limited.log").read_text(encoding="utf-8")
assert "app graphql" in log_ and "caller=" in log_, log_
# a REST refusal marks core only
G.LIMITED.unlink(missing_ok=True)
G.mark_limited("app", "API rate limit exceeded for user", now=time.time(), res="core", caller="x:y")
assert G.is_limited("app", res="core") and not G.is_limited("app", res="graphql") and "caller=x:y" in G.RUNS.joinpath("gh_limited.log").read_text(encoding="utf-8")
G.LIMITED.unlink(missing_ok=True)
# cli_mode: no sleeps and a deadline
assert G.waiting_allowed()
with G.cli_mode():
    assert not G.waiting_allowed() and G.quick_left() is not None and G.quick_left() <= G.CLI_S
assert G.waiting_allowed() and G.quick_left() is None
print("ok #2270 per-resource limit, owner fallback for reads, cli_mode, caller log")
# #2304: a marker whose res entry is a string (older format) never raises: limited for everything until its time
import json as _j
G.LIMITED.write_text(_j.dumps({"until": {"app": time.time() + 60}, "res": {"app": "graphql"}}), encoding="utf-8")
assert G.is_limited("app", None, "graphql") and G.is_limited("app", None, "core")
G.LIMITED.write_text("", encoding="utf-8"); assert not G.is_limited("app", None, "graphql")
G.LIMITED.unlink(missing_ok=True)
print("ok #2304 malformed marker")
# #2304: the writer repairs a string res entry
G.LIMITED.write_text(_j.dumps({"until": {}, "res": {"app": "graphql"}}), encoding="utf-8")
G.mark_limited("app", "GraphQL: API rate limit already exceeded", time.time(), "graphql")
assert isinstance(_j.loads(G.LIMITED.read_text(encoding="utf-8"))["res"]["app"], dict)
G.LIMITED.unlink(missing_ok=True)
print("ok #2304 writer repairs string entry")

# ---------- #2289: ONE shared PR snapshot serves every `gh pr list` caller ----------
# (1) `files` (mergegap, watchdog merge scan, conflicts) is in the snapshot: no more "field:files" misses
n1 = G._flat({"number": 1, "files": {"totalCount": 2, "nodes": [{"path": "a.py", "additions": 1, "deletions": 0}, {"path": "b.py", "additions": 2, "deletions": 3}]}})
assert n1["files"] == [{"path": "a.py", "additions": 1, "deletions": 0}, {"path": "b.py", "additions": 2, "deletions": 3}] and "files_cut" not in n1
assert G._flat({"number": 2, "files": {"totalCount": 150, "nodes": [{"path": "a"}]}}).get("files_cut"), "a PR with more files than cached is never answered from the snapshot"
assert "files(first:" in G._Q, "the refresh query asks for the files"
# (2) a write dirties the lists; the snapshot is still served: only the written PRs are re-read (one `pr view` each), never the whole list
def snap_cache(**extra):
    prs = [{"number": n, "state": "OPEN", "title": f"t{n}", "labels": [{"name": "x"}], "headRefName": f"lane/{n}", "files": [{"path": f"f{n}"}], **extra} for n in (30, 31, 32)]
    G._save({"ts": NOW, "open": [], "closed": [], "open_complete": True, "prs_complete": True, "lanes": {}, "rate": {}, "closed_total": 0, "prs": prs})
    if G.DIRTY.exists(): G.DIRTY.unlink()
LIST = ["gh", "pr", "list", "--state", "open", "--json", "number,title,files", "--repo", R]
snap_cache()
assert G.snapshot_plan(LIST, NOW + 5) == ([], ), "clean: nothing to re-read"   # a plan = (dirty PR numbers,)
G.mark_dirty("31", NOW + 6, "pr")
assert G.answer(LIST, now=NOW + 7) is None, "the plain cache answer still refuses a dirty list"
assert G.snapshot_plan(LIST, NOW + 7) == ([31],)
fetched = []
def rest_pr(n, state="open", merged=False, title="NEW"):
    return json.dumps({"number": n, "state": state, "merged": merged, "title": title, "body": "", "labels": [{"name": "y"}], "head": {"ref": f"lane/{n}", "sha": "a" * 40},
                       "base": {"ref": "main"}, "user": {"login": "o"}, "html_url": "u", "draft": False})
def fresh(cmd):
    fetched.append(cmd)
    if cmd[:2] == ["gh", "api"] and cmd[2].startswith(f"repos/{R}/pulls/31") and "/files" in cmd[2]: return 0, json.dumps([{"filename": "z", "additions": 1, "deletions": 0}])
    return (0, rest_pr(31)) if cmd[:2] == ["gh", "api"] else (1, "unexpected " + " ".join(cmd))
rc, out = G.snapshot_list(LIST, fresh, now=NOW + 7)
got = {p["number"]: p for p in json.loads(out)}
assert rc == 0 and sorted(got) == [30, 31, 32] and got[31]["title"] == "NEW" and got[30]["title"] == "t30", out
assert got[31]["files"] == [{"path": "z", "additions": 1, "deletions": 0}]
assert fetched and all(f[:2] == ["gh", "api"] and f[2].startswith(f"repos/{R}/pulls/31") for f in fetched), fetched   # REST (conditional via call()), never a GraphQL `pr view`
# the written PR changed state: the list filter uses the FRESH state
fresh_closed = lambda cmd: (0, rest_pr(31, "closed", True)) if "/files" not in cmd[2] else (0, "[]")
assert [p["number"] for p in json.loads(G.snapshot_list(LIST, fresh_closed, now=NOW + 7)[1])] == [30, 32]
# anything unsure -> None (the real list read): unknown write ('*'), created PR ('new'), unknown number, a failed re-read, too many dirty PRs, a stale snapshot
for what, kind in (("*", None), ("new", "pr")):
    snap_cache(); G.mark_dirty(what, NOW + 6, kind); assert G.snapshot_plan(LIST, NOW + 7) is None, what
snap_cache(); G.mark_dirty("99", NOW + 6, "pr"); assert G.snapshot_plan(LIST, NOW + 7) is None, "a dirty PR the snapshot does not know"
snap_cache(); G.mark_dirty("31", NOW + 6, "pr")
assert G.snapshot_list(LIST, lambda c: (1, "boom"), now=NOW + 7) is None, "a failed re-read -> the real list"
assert G.snapshot_plan(LIST, NOW + 9999) is None, "a stale snapshot is never used"
snap_cache()
for n in range(40, 48): G.mark_dirty(str(n), NOW + 6, "pr")
assert G.snapshot_plan(LIST, NOW + 7) is None, "more than a few dirty PRs: one real list is cheaper"
assert G.snapshot_plan(["gh", "pr", "list", "--json", "number", "--search", "x"], NOW + 7) is None, "a flag the cache cannot honour"
# an issue write does not touch the PR snapshot at all (plain cache answer)
snap_cache(); G.mark_dirty("5", NOW + 6, "issue"); assert G.answer(LIST, now=NOW + 7) is not None
print("ok #2289 PR snapshot: files cached, written PRs re-read one by one")
# (3) ghcache.call: the dirty list goes through the fetcher, not through raw gh; a merge decision (`pr view` of the PR) is still a fresh read
snap_cache(); G.mark_dirty("31", NOW + 6, "pr")
calls2 = []
G.FRESH = lambda cmd: (calls2.append(cmd), (0, "[]") if "/files" in cmd[2] else (0, rest_pr(31)))[1]
rc, out = G.call(list(LIST), nogh, now=NOW + 7)
assert rc == 0 and {p["number"] for p in json.loads(out)} == {30, 31, 32} and calls2
assert G.call(["gh", "pr", "view", "31", "--json", "state", "--repo", R], lambda: (0, '{"number": 31, "state": "open"}'), now=NOW + 7) == (0, '{"state": "OPEN"}'), "a dirty PR view is read fresh (merge decision; #2438: by REST, never from the snapshot)"
G.FRESH = None
print("ok #2289 call(): dirty PR list from the snapshot, merge decision reads fresh")
# (4) measured: the pr list calls per hour, before/after, from the call log
t0 = NOW
for k in range(30): G.note_call(t0 + k, "app", "watchdog:pr", "pr_list")
for k in range(3): G.note_call(t0 + 40 + k, "app", "runner:pr", "pr_list")
G.note_call(t0 + 50, "app", "runner:issue", "issue_list")
assert G.pr_list_report(t0, t0 + 3600).startswith("pr list calls/h: 33"), G.pr_list_report(t0, t0 + 3600)
print("ok #2289 pr list calls per hour measured")

# review fix 2: an ISSUE write (number not in the PR snapshot) next to a PR write does not send the list to GitHub
snap_cache(); G.mark_dirty("31", NOW + 6, "pr"); G.mark_dirty("2289", NOW + 6, "issue"); G.mark_dirty("30", NOW + 6, "issue")
assert G.snapshot_plan(LIST, NOW + 7) == ([31],), "only PR writes are re-read (issue 30 shares a number with PR 30 but is an issue write)"
snap_cache(); G.mark_dirty("2289", NOW + 6, "issue"); assert G.snapshot_plan(LIST, NOW + 7) == ([],)
snap_cache(); G.mark_dirty("31", NOW + 6, None); assert G.snapshot_plan(LIST, NOW + 7) == ([31],), "an unknown-kind write counts as a PR write too"
snap_cache(); G.mark_dirty("g:31", NOW + 6, "pr", "g:"); assert G.snapshot_plan(LIST, NOW + 7) == ([],), "a GAME PR write is not an INFRA PR write"
print("ok #2289 review: issue writes do not break the PR snapshot")
# review fix 3: the nightly PR-LIST line (before number, ALARM under 90% drop)
T2 = NOW + 100000
for k in range(200): G.note_call(T2 + k, "app", "watchdog:pr", "pr_list")
l = G.pr_list_line(T2 + 400, hours=1.0)
assert l.startswith("PR-LIST: 200 calls/h (before 1667/h, drop 88%) ALARM") and "watchdog 200" in l, l
l2 = G.pr_list_line(T2 + 400, hours=10.0)
assert l2.startswith("PR-LIST: 20 calls/h") and "ALARM" not in l2 and "drop 99%" in l2, l2
print("ok #2289 review: PR-LIST nightly line")

# ---- #2290: issue view/list/edit and label create go by REST (ETag), never GraphQL ----
R2 = R + "-t"      # a repo the status cache does not hold: nothing is answered from it
_seen = []
def _fake_raw_for(cmdref):
    def raw():
        c = list(cmdref[0]); _seen.append(c)
        assert c[:2] == ["gh", "api"] and "graphql" not in c, f"GraphQL call for a replaced read: {c}"
        path = next(x for x in c[2:] if x.startswith("repos/"))
        if "/comments" in path: return 0, json.dumps([{"user": {"login": "igalgerman"}, "body": "hi", "created_at": "t", "html_url": "u"}])
        if re.search(r"/issues/\d+$", path) and "-X" not in c: return 0, json.dumps({"number": 5, "title": "T", "body": "B", "state": "open", "labels": [{"name": "P1"}], "user": {"login": "igalgerman"}, "created_at": "c", "updated_at": "u", "html_url": "h"})
        if "/issues?" in path: return 0, json.dumps([{"number": 1, "title": "a", "state": "open", "labels": [{"name": "x"}]}, {"number": 2, "pull_request": {}, "labels": []}, {"number": 3, "title": "c", "state": "open", "labels": []}])
        return 0, "{}"
    return raw
def _rest(*a):
    ref = [list(a)]; cmd = ref[0]
    def raw(): return _fake_raw_for(ref)()
    return G.call(cmd, raw, now=NOW)
_ra = G.read_allowed; G.read_allowed = lambda *a, **k: (True, "")   # the budget guard has its own tests
rc, out = _rest("gh", "issue", "view", "5", "--repo", R2, "--json", "number,title,state,labels,comments")
d = json.loads(out); assert rc == 0 and d["state"] == "OPEN" and d["labels"] == [{"name": "P1"}] and d["comments"][0]["author"]["login"] == "igalgerman", out
rc, out = _rest("gh", "issue", "list", "--repo", R2, "--state", "open", "--label", "x", "--limit", "10", "--json", "number,labels")
assert [i["number"] for i in json.loads(out)] == [1, 3], out                      # the PR (#2) is left out
assert any("labels=x" in " ".join(c) for c in _seen)
rc, out = _rest("gh", "issue", "edit", "5", "--repo", R2, "--add-label", "a", "--remove-label", "b")
assert rc == 0 and any("-X" in c and "POST" in c and c[-1] == "labels[]=a" for c in _seen) and any("DELETE" in c and c[-1].endswith("/labels/b") for c in _seen)
rc, out = _rest("gh", "label", "create", "retro", "--repo", R2, "--color", "c5def5", "--force")
assert rc == 0 and any(c[-1].startswith("repos/") is False and "name=retro" in c for c in _seen), _seen[-1]
# what REST cannot do keeps the old call: a --search list and a list with comments are not rewritten
import issue_rest
assert issue_rest.read(["gh", "issue", "list", "--repo", R2, "--search", "x in:title", "--json", "number"], None, R) is None
assert issue_rest.read(["gh", "issue", "list", "--repo", R2, "--json", "number,comments"], None, R) is None
assert issue_rest.write(["gh", "issue", "edit", "5", "--repo", R2, "--add-assignee", "x"], None, R) is None
# measured on a fixed mix of 8 issue calls (2 views, 2 lists, 2 edits, 1 label, 1 search list that stays): GraphQL calls before vs after
mix = [["gh", "issue", "view", "5", "--repo", R2, "--json", "state"], ["gh", "issue", "view", "6", "--repo", R2, "--json", "labels"],
       ["gh", "issue", "list", "--repo", R2, "--json", "number"], ["gh", "issue", "list", "--repo", R2, "--state", "all", "--json", "number,state"],
       ["gh", "issue", "edit", "5", "--repo", R2, "--add-label", "x"], ["gh", "issue", "edit", "6", "--repo", R2, "--remove-label", "y"],
       ["gh", "label", "create", "z", "--repo", R2], ["gh", "issue", "list", "--repo", R2, "--search", "q in:title", "--json", "number"]]
sent = []
for c in mix:
    ref = [list(c)]
    def _raw(ref=ref): sent.append(list(ref[0])); j = " ".join(ref[0]); m = re.search(r"/issues/(\d+)$", j); return 0, "[]" if "/issues?" in j else (json.dumps({"number": int(m[1]), "state": "open", "labels": []}) if m else "{}")
    G.call(ref[0], _raw, now=NOW)
before = len(mix); after = sum(1 for c in sent if G._is_graphql(G.endpoint_of(c)))
assert after == 1 and 100 * (before - after) / before >= 80 - 1, (before, after, sent)   # only the --search list is still GraphQL
# a REST edit drops the ISSUE lists only, never the PR snapshot (#2289)
G._SUB.on = False
G.DIRTY.write_text("") if G.DIRTY.exists() else None
G.call(["gh", "issue", "edit", "9", "--repo", R2, "--add-label", "x"], lambda: (0, "{}"), now=NOW)
dl = G.DIRTY.read_text(encoding="utf-8")
assert "@issue" in dl and "@pr" not in dl, dl
G.read_allowed = _ra
print("ok #2290 issue reads and writes by REST, no GraphQL")

# ---------- #3643: partial GraphQL error (rc 1 + data + errors) keeps the data; a real failure raises ----------
_data = {"repository": {"open": {"nodes": [], "pageInfo": {}}, "closed": {"nodes": []}}, "game": None, "rateLimit": {"cost": 1}}
_partial = json.dumps({"data": _data, "errors": [{"type": "NOT_FOUND", "path": ["game"], "message": "Could not resolve to a Repository"}]})
_r = G._query(lambda cmd: (1, _partial), True)
assert "open" in _r, _r
_le = G.last_error(); assert "Could not resolve" in _le and "rateLimit" not in _le and len(_le) <= 200, _le
# real gh output: JSON on stdout, then a `gh: ...` stderr line (runner.run appends it)
_real = _partial + "\ngh: Could not resolve to a Repository with the name 'x/y'."
_r = G._query(lambda cmd: (1, _real), True); assert "open" in _r, _r
_le = G.last_error(); assert "Could not resolve" in _le and "rateLimit" not in _le and not _le.endswith("'x/y'."), _le
try: G._query(lambda cmd: (1, json.dumps({"data": None, "errors": [{"message": "boom"}]})), True); assert False, "must raise"
except RuntimeError as e: assert "boom" in str(e), e
try: G._query(lambda cmd: (1, "HTTP 502"), True); assert False, "must raise"
except RuntimeError as e: assert "502" in str(e)
# stale-cache alarm: quiet under 15 min, ONE line after, names the last error, re-arms when fresh
_st = {}
assert G.stale_alarm(_st, NOW - 600, NOW, "x") is None
_m = G.stale_alarm(_st, NOW - 7200, NOW, "err text"); assert "120 min" in _m and "err text" in _m, _m
assert G.stale_alarm(_st, NOW - 7200, NOW + 60, "err text") is None, "one per episode"
assert G.stale_alarm(_st, NOW, NOW + 120) is None and not _st
print("ok #3643 partial GraphQL error and stale-cache alarm")

# ---------- #3643 (reopened): RESOURCE_LIMITS_EXCEEDED answer: null nodes never raise, never wipe good cached entries ----------
G.refresh(fake_gh, now=NOW + 300)                                       # good cache first: PR 20 with its comment
_good = G.load(); assert _good["prs"][0]["comments"], _good["prs"][0]
_pr_cut = {**PRS[0], "comments": None}                                  # GitHub refused the comments of this PR: comments null
_limit = {"data": {"repository": {"open": conn([OPEN[0], None, {**OPEN[1], "comments": None}]), "closed": conn([None] + CLOSED),
                                  "prs": {"nodes": [None, _pr_cut, {**PRS[1], "comments": {"nodes": None}}]}, "openPrs": {"totalCount": 1}, "refs": conn(REFS)}},
          "errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "path": ["game", "prs", "nodes", 5, "comments", "nodes"], "message": "Resource limits for this query exceeded " + "x" * 400}]}
def limit_gh(cmd):
    if cmd[:3] == ["gh", "api", "graphql"]: return 1, json.dumps(_limit) + "\ngh: Resource limits for this query exceeded"
    return fake_gh(cmd)
c = G.refresh(limit_gh, now=NOW + 360)                                  # must not raise
_p20 = [p for p in c["prs"] if p["number"] == 20][0]
assert _p20["comments"] and _p20["comments"][0]["body"] == "VERDICT: PASS", "good cached comments kept: " + str(_p20)
_i8 = [i for i in c["open"] if i["number"] == 8][0]
assert "_nocomments" not in _i8 and _i8["comments"] == [], _i8
_new = G._heal([G._flat({**OPEN[1], "number": 99, "comments": None})], _good["open"])[0]
assert _new.get("comments_cut") and "_nocomments" not in _new, "never cached + refused -> cut -> real read"
assert [i["number"] for i in c["closed"] if i["number"] == 7], c["closed"]
_le = G.last_error(); assert "RESOURCE_LIMITS" in _le and len(_le) <= 200 and "VERDICT" not in _le, _le
# the query itself stays light: PR comments last:10, files first:50
assert "comments(last:10)" in G._PRS and "files(first:50)" in G._PRS, G._PRS
print("ok #3643 RESOURCE_LIMITS_EXCEEDED answer shape")
# #5892: refused comments of a PR that changed since: the kept copy is old, so it is marked cut (readers ask GitHub); unchanged = served as before
for _upd, _cut in (("2026-12-24T21:00:00Z", True), ("2026-12-24T19:00:00Z", None)):
    _h = G._heal([G._flat({"number": 5, "updatedAt": _upd, "comments": None})], [{"number": 5, "updatedAt": "2026-12-24T19:00:00Z", "comments": [{"body": "old"}]}])[0]
    assert _h["comments"] == [{"body": "old"}] and _h.get("comments_cut") is _cut, _h
    assert (G._pick([_h], ["comments"]) is None) == bool(_cut)
# a PR always has a commit: refused commits are unknown, never "no commit" (then every old verdict counted for the current head)
for _c in (None, {"nodes": None}, {"nodes": [None]}): assert G._pick([G._flat({"number": 5, "commits": _c})], ["number", "commits"]) is None, _c
assert G._pick([G._flat({"number": 5, "commits": None})], ["number"]) == [{"number": 5}]
print("ok #5892 refused PR comments / commits are never served as current")

# #3643 review: a null entry INSIDE comments.nodes never reaches the cache (readers call .get on every comment)
_fc = G._flat({**PRS[0], "comments": {"totalCount": 2, "nodes": [None, {"body": "VERDICT: PASS", "createdAt": "2026-11-26T10:50:00Z", "author": {"login": "o"}}]}})
assert None not in _fc["comments"] and len(_fc["comments"]) == 1 and _fc.get("comments_cut"), _fc["comments"]
print("ok #3643 null entry inside comments.nodes")

# #3643 (null in deploys): a null history node, a null status context and a null rollup context never raise
_dn2 = {"deploys": {"target": {"history": {"nodes": [None, {"oid": "b" * 40, "messageHeadline": "m", "status": {"contexts": [None, {"context": "deploy", "state": "SUCCESS"}]}}, {"oid": "c" * 40, "status": None}]}}}}
_d2 = G.deploys_of(_dn2); assert [d["oid"][0] for d in _d2] == ["b", "c"] and list(_d2[0]["ctx"]) == ["deploy"], _d2
_mc = G.main_ci_of({"main": {"target": {"oid": "a" * 40, "statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [None, {"name": "t", "conclusion": "FAILURE"}]}}}}}); assert _mc["run"] == "t", _mc
_nd = G._flat({**PRS[0], "commits": {"nodes": [None, {"commit": {"committedDate": "2026-12-12T00:00:00Z"}}]}}); assert _nd.get("commits") == [{"committedDate": "2026-12-12T00:00:00Z"}], _nd.get("commits")
_bad = {"data": {"repository": {"open": conn(OPEN), "closed": conn(CLOSED), "prs": conn(PRS), "openPrs": {"totalCount": 1}, "refs": conn(REFS),
        "deploys": {"target": {"history": {"nodes": [None]}}}}}}
G.refresh(lambda cmd: (1, json.dumps(_bad)) if cmd[:3] == ["gh", "api", "graphql"] else fake_gh(cmd), now=NOW + 400)
print("ok #3643 null deploy history and context nodes")

# #3725: the deploy time (status createdAt) and the deploy.yml run conclusions ride in the same refresh
assert "createdAt" in G._DEPLOYS, G._DEPLOYS
_dn = {"deploys": {"target": {"history": {"nodes": [{"oid": "a" * 40, "messageHeadline": "m", "status": {"contexts": [{"context": "deploy", "state": "SUCCESS", "description": "deployed", "targetUrl": "https://x/actions/runs/7", "createdAt": "2026-12-12T11:32:00Z"}]}}]}}}}
assert G.deploys_of(_dn)[0]["ctx"]["deploy"]["at"] == "2026-12-12T11:32:00Z", G.deploys_of(_dn)
_dr = G.deploy_runs_of({"workflow_runs": [{"id": 9, "status": "completed", "conclusion": "cancelled", "name": "deploy"}, {"id": 8, "status": "completed", "conclusion": "success"}, {"id": "bad"}, None]})
assert _dr == [{"id": 9, "status": "completed", "conclusion": "cancelled"}, {"id": 8, "status": "completed", "conclusion": "success"}], _dr
assert G.deploy_runs_of(None) == [] and G.deploy_runs_of({"workflow_runs": None}) == [] and G.deploy_runs_of("x") == []
_calls = []
def _fake(cmd): _calls.append(cmd); return (0, json.dumps({"workflow_runs": [{"id": 5, "status": "completed", "conclusion": "success"}]})) if "deploy.yml" in " ".join(cmd) else (1, "")
_got = G._deploy_runs(_fake, {})
assert _got[G.REPO] == [{"id": 5, "status": "completed", "conclusion": "success"}] and len(_calls) == len({x for x in (G.REPO, G.GAME) if x}), (_got, _calls)
_keep = G._deploy_runs(lambda cmd: (1, "boom"), {G.REPO: [{"id": 1, "status": "completed", "conclusion": "success"}]})
assert _keep[G.REPO][0]["id"] == 1, "a failed read keeps the previous list"
print("ok #3725 deploy time and deploy.yml run conclusions in the cache")

# ---------- #3834: only a real refusal marks the identity, never issue text that says 'rate limit' ----------
_body = json.dumps({"data": {"repository": {"open": {"nodes": [{"number": 1, "body": "fix the API rate limit marker, it hits the secondary rate limit"}]}}},
                    "errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "Resource limits for this query exceeded."}]})
assert not G.refused(_body + "\ngh: Resource limits for this query exceeded."), "rc 1 with data: the words inside an issue body are data"
assert not G.refused(json.dumps([{"number": 1, "body": "about the rate limit"}])), "a data list is not a refusal"
_rl_data = json.dumps({"data": {"repository": None}, "errors": [{"type": "RATE_LIMITED", "message": "API rate limit already exceeded for user ID 1."}]})
assert G.refused(_rl_data), "a real refusal in the errors list still counts"
assert G.refused(_body + "\ngh: API rate limit already exceeded for installation ID 1."), "a real refusal in the stderr tail still counts"
assert G.refused(RLB + "\ngh: API rate limit exceeded (HTTP 403)"), "a message-only refusal with trailing stderr counts"
assert G.refused("GraphQL: API rate limit already exceeded") and not G.refused("") and not G.refused("HTTP 404: Not Found")
# end to end: rc 1 + data with the words in a body does not mark the identity; a real refusal does
import budget as _B34; _lvl34 = _B34.level; _B34.level = lambda who=None, now=None, path=None: "normal"
G.LIMITED.unlink(missing_ok=True)
G.call(["gh", "api", "graphql", "-f", "query=x"], lambda: (1, _body + "\ngh: Resource limits for this query exceeded."), now=NOW + 50, alt=None, who="app")
assert not G.is_limited("app", NOW + 51), "no marker from an issue body"
G.call(["gh", "api", "graphql", "-f", "query=x"], lambda: (1, _body + "\ngh: API rate limit already exceeded for installation ID 1."), now=NOW + 50, sleep=lambda s: None, who="app")
assert G.is_limited("app", NOW + 51), "a real refusal with data and a stderr tail marks"
G.LIMITED.unlink(missing_ok=True); _B34.level = _lvl34
print("ok #3834 rate limit is read from errors and stderr only when the answer carries data")

# ---------- #3834 fix round: --paginate pages joined; the game PR fragment is lighter than the infra one ----------
_pg = json.dumps([{"number": 1, "body": "about the rate limit"}]) + json.dumps([{"number": 2, "body": "secondary rate limit text"}])
assert not G.refused(_pg), "joined pages: later pages are data too, not a stderr tail"
assert G.refused(_pg + "\ngh: API rate limit already exceeded"), "joined pages + a real refusal in the stderr tail still count"
_g, _i = G._GAME_Q, G._PRS
assert "first:100,orderBy:{field:UPDATED_AT" not in _g.split("refs(")[0], "the game PR fragment asks for fewer than 100 PRs"
assert "files(first:20)" in _g and "comments(last:5)" in _g and "files(first:50)" not in _g, "...with fewer files and comments per PR"
assert "files(first:50)" in G._Q and f"first:{G.GAME_PRS}" in _g, "the infra fragment is unchanged; the page size is one constant"
assert "game:repository" not in G._Q and "$go" not in G._Q and "$hg" not in G._Q, "#3834: the game part is its own query, not a part of the infra one"
assert "game:repository(owner:$go,name:$gr)" in _g and "rateLimit{" in _g and _g.startswith("query(") and "$full:Boolean!" in _g.split("{")[0], "own query: variables, game alias, rateLimit"
_gnodes = [{"number": n, "state": "OPEN", "title": "t", "files": {"totalCount": 30, "nodes": [{"path": "a"}] * 20}} for n in range(G.GAME_PRS)]
_c = G._flat(_gnodes[0]); assert _c["files_cut"], "more files than cached -> files_cut -> a real read"
print("ok #3834 lighter game PR fragment, paginated pages are data")

# ---------- #3834 live fix: the game part is a SECOND query; a failed game call keeps the infra data; prs_complete counts null nodes ----------
def _mk_pr(n, head="lane/9"):
    return {"number": n, "url": f"https://github.com/x/pull/{n}", "title": "t", "headRefName": head, "body": "", "state": "OPEN", "isDraft": False, "mergedAt": None,
            "createdAt": "2026-12-13T10:00:00Z", "updatedAt": "2026-12-13T10:00:00Z", "closedAt": None, "labels": {"nodes": []},
            "commits": {"nodes": [{"commit": {"committedDate": "2026-12-13T10:05:00Z"}}]}, "comments": {"nodes": []}}
_conn = lambda nodes: {"totalCount": len(nodes), "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
_infra = {"open": _conn([]), "closed": _conn([]), "prs": {"nodes": [_mk_pr(31, "lane/5")]}, "openPrs": {"totalCount": 1}, "refs": {"pageInfo": {"hasNextPage": False}, "nodes": []}}
_RLC = {"cost": 3, "remaining": 4000, "limit": 5000, "resetAt": "2026-12-13T12:00:00Z"}
def _two_gh(game_rc=0, game_nodes=None, log=None):
    gnodes = game_nodes if game_nodes is not None else [_mk_pr(5, "lane/6")]
    def gh(cmd):
        if cmd[:3] == ["gh", "api", "rate_limit"]: return 0, json.dumps({"resources": {"graphql": {"remaining": 4000, "limit": 5000}, "core": {"remaining": 4000, "limit": 5000}}})
        if "graphql" not in cmd: return 1, ""
        q = next(x for x in cmd if x.startswith("query="))
        if log is not None: log.append(q)
        if "game:repository" in q:
            if game_rc: return game_rc, json.dumps({"data": None, "errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "x"}]}) if game_rc == 1 else "HTTP 502"
            return 0, json.dumps({"data": {"game": {"prs": {"nodes": gnodes}, "openPrs": {"totalCount": len(gnodes)}, "refs": {"pageInfo": {"hasNextPage": False}, "nodes": []}}, "rateLimit": _RLC}})
        return 0, json.dumps({"data": {"repository": _infra, "rateLimit": {**_RLC, "cost": 8}}})
    return gh
_g0 = G.GAME; G.GAME = "igalgerman/game_x"
try:
    _log = []
    _c = G.refresh(_two_gh(log=_log), now=NOW + 900)
    assert len(_log) == 2 and "game:repository" not in _log[0] and "game:repository" in _log[1], "infra first, then its own game query"
    assert [p["number"] for p in _c["prs"]] == [31] and [p["number"] for p in _c["game"]["prs"]] == [5], "both parts land in the cache"
    assert _c["game"]["prs_complete"] is True
    # a failed game call keeps the infra data and the previous game section
    _c2 = G.refresh(_two_gh(game_rc=1), now=NOW + 960)
    assert [p["number"] for p in _c2["prs"]] == [31], "a failed game call must not discard the infra data"
    assert [p["number"] for p in _c2["game"]["prs"]] == [5], "the previous game section stays"
    # a game answer with null nodes (RESOURCE_LIMITS_EXCEEDED) is not complete: nulls count
    _full = [_mk_pr(n) for n in range(10)] + [None] * (G.GAME_PRS - 10)
    _c3 = G.refresh(_two_gh(game_nodes=_full), now=NOW + 1020)
    assert len(_c3["game"]["prs"]) == 10 and _c3["game"]["prs_complete"] is False, "50 nodes with 40 null: not complete, PRs may be missing"
    # the whole game.prs connection refused (prs: null, rc 1 with the other game parts): the refresh still succeeds, infra stays, prs_complete False
    _log2 = []
    def _null_prs_gh(cmd):
        q = next((x for x in cmd if x.startswith("query=")), "")
        if "game:repository" in q:
            _log2.append(1)
            return 1, json.dumps({"data": {"game": {"prs": None, "openPrs": {"totalCount": 1}, "refs": {"pageInfo": {"hasNextPage": False}, "nodes": []}}},
                                  "errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "x", "path": ["game", "prs"]}]})
        return _two_gh()(cmd)
    _c4 = G.refresh(_null_prs_gh, now=NOW + 1080)
    assert _log2 and [p["number"] for p in _c4["prs"]] == [31], "prs: null on the game side must not lose the infra data"
    assert _c4["game"]["prs_complete"] is False, "a refused connection is not complete"
    assert isinstance(_c4["game"]["prs"], list), "the game PR list stays a list (previous kept or empty)"
    # the game query's points are logged under their own label, so the infra refresh rows stay one per minute
    G.CALLS.write_text("", encoding="utf-8"); _c5 = G.refresh(_two_gh(), now=time.time())   # real time: the refresh trims log lines older than its now
    _txt = G.CALLS.read_text(encoding="utf-8")
    assert "cost refresh-game graphql_cost=3" in _txt and _txt.count(" cost refresh graphql_cost=") == 1, _txt
    assert G.refresh_costs(5, now=time.time()) == [8], "refresh_costs reads only the infra refresh rows"
finally: G.GAME = _g0
print("ok #3834 game part is its own query; failed game call keeps infra; prs_complete counts nulls")

# #4267: the reset time of a real answer outlives the count (GQL_MAX_AGE): a rate-limit hit with no Retry-After still waits for the real reset
B.STATE.unlink(missing_ok=True); G.LIMITED.unlink(missing_ok=True)
_r2 = NOW + 3000
B.observe_gql("app", 0, 5000, _r2, NOW)
_late = NOW + B.GQL_MAX_AGE + 60
assert B.pct("app", _late) is None, "the count is stale after GQL_MAX_AGE"
assert int(B.reset_at("app", _late)) == int(_r2), "the reset time is still known"
G.mark_limited("app", "API rate limit exceeded", now=_late)
assert G._limits()["until"]["app"] == int(_r2 - _late) + 1 + _late, G._limits()
print("ok #4267 reset_at own age limit")

# ---------- #4359: a red rollup is never answered as ONE nameless collapsed entry ----------
_n = time.time()
def _red_cache(state):
    G._save({"ts": _n, "open": [], "closed": [], "open_complete": True, "closed_total": 0, "prs_complete": True, "open_prs": 2, "lanes": {}, "rate": {},
             "prs": [{"number": n, "state": "OPEN", "headRefName": f"lane/{n}", "statusCheckRollup": [{"state": st, "conclusion": st}] if st else []}
                     for n, st in ((41, state), (42, "SUCCESS"))]})
    if G.DIRTY.exists(): G.DIRTY.unlink()
for _red in ("FAILURE", "ERROR"):
    _red_cache(_red)
    assert G.answer(["gh", "pr", "view", "41", "--json", "statusCheckRollup"], now=_n + 1) is None, "red: a real read names the checks"
    assert G.answer(["gh", "pr", "list", "--json", "number,statusCheckRollup"], now=_n + 1) is None, "a list with a red PR: real read"
    assert G.answer(["gh", "pr", "view", "41", "--json", "state"], now=_n + 1) is not None, "no rollup asked: still cached"
    assert G.answer(["gh", "pr", "list", "--json", "number"], now=_n + 1) is not None
    assert G.answer(["gh", "pr", "view", "42", "--json", "statusCheckRollup"], now=_n + 1) is not None, "green stays cached (not red)"
    assert G.pr_rollup(41, now=_n + 1) == _red, "the panel's cached rollup is untouched"
_red_cache("PENDING"); assert G.answer(["gh", "pr", "view", "41", "--json", "statusCheckRollup"], now=_n + 1) is not None
print("ok #4359 red rollup is read for real (named checks), green stays cached")

# ---------- #5704: number, title and state of EVERY closed task, filled one page per refresh, kept across refreshes ----------
def _cl(n, title=None): return {"number": n, "title": title or f"closed {n}", "state": "CLOSED", "url": "u", "createdAt": "2026-11-01T00:00:00Z", "updatedAt": "2026-11-02T00:00:00Z",
                                "closedAt": f"2026-11-02T{n // 60 % 24:02d}:{n % 60:02d}:00Z", "labels": {"nodes": []}}
class ClosedHub:
    """GitHub with `n` closed issues: the refresh query answers the newest 100, the index query pages of 100, oldest first; it refuses a query without its variables."""
    def __init__(s, n): s.closed = {k: _cl(k) for k in range(1, n + 1)}; s.open = []; s.pages = 0; s.fail = False
    def __call__(s, cmd):
        if cmd[:3] == ["gh", "api", "rate_limit"]: return fake_gh(cmd)
        if cmd[:3] != ["gh", "api", "graphql"]: return 1, "unexpected"
        v = dict(a.split("=", 1) for a in cmd[4::2]); nums = sorted(s.closed)
        if "closedIndex:" in v["query"]:
            assert "$o" in v["query"] and v["o"] and v["r"], v
            s.pages += 1
            if s.fail: return 1, "HTTP 404: boom"
            at = int(v.get("cc") or 0); page = [k for k in nums if k > at][:100]
            return 0, json.dumps({"data": {"repository": {"closedIndex": {"pageInfo": {"hasNextPage": bool(page) and page[-1] < nums[-1], "endCursor": str(page[-1]) if page else None},
                                  "nodes": [None] + [{"number": k, "title": s.closed[k]["title"]} for k in page]}}, "rateLimit": {"cost": 1}}})
        if "game:repository" in v["query"]: return 0, json.dumps({"data": {"game": None}})
        after = int(v["cc"]) if v.get("cc") else None; page = [k for k in reversed(nums) if after is None or k < after][:100]
        return 0, json.dumps({"data": {"repository": {"open": conn(s.open), "closed": conn([s.closed[k] for k in page], page[-1] > nums[0], str(page[-1]), len(nums)), "prs": {"nodes": []}, "refs": conn([])}}})
# #1730: a cached outlier cannot fill holes in a fresh update-ordered scan.
from datetime import datetime, timezone

def history_stamp(days_ago):
    return datetime.fromtimestamp(NOW - days_ago * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def refresh_history(*, total=450, old=50, hole=False):
    hub = ClosedHub(total)
    for n, issue in hub.closed.items():
        updated = history_stamp(8 if n <= old else 1)
        issue.update(createdAt=history_stamp(10), updatedAt=updated,
                     closedAt=history_stamp(9) if n == total else updated)
    cursors = []

    def run(cmd):
        rc, out = hub(cmd)
        if cmd[:3] != ["gh", "api", "graphql"] or rc:
            return rc, out
        data = json.loads(out)
        page = data.get("data", {}).get("repository", {}).get("closed")
        if page is not None:
            cursors.append(page["pageInfo"]["endCursor"])
            if hole and cursors[-1] == "251":
                page["nodes"][0] = None
        return rc, json.dumps(data)

    return G.refresh(run, now=NOW), cursors

_history, _cursors = refresh_history()
assert _cursors == ["351", "251", "151", "51", "1"], _cursors
assert len(_history["closed"]) == G.CLOSED_KEEP and len(_history["closed_history"]) == 450
assert _history["closed_covered_from"] == 0
_history, _cursors = refresh_history(total=650, old=250)
assert len(_cursors) == 5 and len(_history["closed_history"]) == 500
assert _history["closed_covered_from"] == NOW - 8 * 86400
_history, _cursors = refresh_history(total=G.CLOSED_HISTORY_PAGES * 100 + 50, old=0)
assert len(_cursors) == G.CLOSED_HISTORY_PAGES and "closed_history" not in _history
_history, _cursors = refresh_history(hole=True)
assert "closed_history" not in _history and "closed_covered_from" not in _history

for _f in (G.CACHE, G.closed_index_path()): _f.unlink(missing_ok=True)
_hub, _t = ClosedHub(950), NOW + 50_000
_c = G.refresh(_hub, now=_t)
assert _hub.pages == 1 and len(_c["closed"]) == G.CLOSED_KEEP and 5 in {i["number"] for i in G.closed_index()} and 600 not in {i["number"] for i in G.closed_index()}, "one page of the index per refresh"
_hub.fail = True; _e0 = G.last_error(); assert G.refresh(_hub, now=_t + 60)["ts"] == _t + 60 and G.last_error() == _e0, "a failed index page never fails the refresh nor hides its last error"
assert "boom" in json.loads(G.closed_index_path().read_text(encoding="utf-8"))["error"]
_hub.fail = False
for k in range(2, 14): G.refresh(_hub, now=_t + 60 * k)
_ix = {i["number"]: i for i in G.closed_index()}
assert sorted(_ix) == list(range(1, 951)) and _ix[3] == {"number": 3, "title": "closed 3", "state": "CLOSED"}, len(_ix)
_n0 = _hub.pages; assert _n0 <= 11, _n0
_hub.closed[951] = _cl(951); _hub.closed[940]["title"] = "renamed"; _hub.open = [{**OPEN[1], "number": 7}]; del _hub.closed[7]
G.refresh(_hub, now=_t + 60 * 20); _ix = {i["number"]: i["title"] for i in G.closed_index()}
assert _hub.pages == _n0 and _ix[951] == "closed 951" and _ix[940] == "renamed" and 7 not in _ix and _ix[3] == "closed 3", "full: no more pages; new, renamed and reopened tasks follow the normal refresh"
# a gap (the watchdog was down while many closed): short of GitHub's total -> filled again, not more than once an hour
_p = G.closed_index_path(); _d = json.loads(_p.read_text(encoding="utf-8")); _d["items"].pop("50"); _p.write_text(json.dumps(_d), encoding="utf-8")
G.refresh(_hub, now=_t + 60 * 21); assert _hub.pages == _n0, "not at once after a full pass"
for k in range(12): G.refresh(_hub, now=_t + 8000 + 60 * k)
assert 50 in {i["number"] for i in G.closed_index()} and _hub.pages <= _n0 + 11, _hub.pages
_p.write_text("{broken", encoding="utf-8"); assert G.closed_index() == []; G.refresh(_hub, now=_t + 20000); assert len(G.closed_index()) >= 300, "a broken file starts again"
assert G.answer(["gh", "issue", "view", "3", "--json", "state"], now=_t + 20001) is None, "the index answers no gh read"
print("ok #5704 the index of every closed task")

# ---------- #5802: comments GitHub refused in the refresh query are asked again in small queries, never left empty in silence ----------
_t58 = time.time()
_C58 = lambda n: [{"body": f"comment of {n}", "createdAt": "2026-12-24T10:00:00Z", "updatedAt": "2026-12-24T10:00:00Z", "url": "u", "author": {"login": "igalgerman"}}]
class _Refusing:
    """GitHub that refuses, in the big query, the comments of the issues in `big`; and in a small query those in `small`. A real query shape is demanded."""
    def __init__(self, big, small=(), n=30, updated="2026-12-24T10:00:00Z", shape=lambda k: {"totalCount": 3, "nodes": None}, down=False):
        self.big, self.small, self.n, self.updated, self.shape, self.down, self.asked = set(big), set(small), n, updated, shape, down, []
    def __call__(self, cmd):
        if cmd[:3] == ["gh", "api", "rate_limit"]: return 0, json.dumps({"resources": {k: {"limit": 5000, "remaining": 4900} for k in ("core", "graphql")}})
        if cmd[:3] != ["gh", "api", "graphql"]: return fake_gh(cmd)
        q = next(x for x in cmd if x.startswith("query="))
        if "closedIndex" in q or "game:repository" in q: return 1, "gh: not in this test"
        nums = [int(x) for x in re.findall(r"\bi(\d+):issue\(number:\1\)", q)]
        rl = {"cost": 1 if nums else 9, "remaining": 4000, "limit": 5000, "resetAt": "2036-12-24T12:00:00Z"}
        if nums:
            assert "o=" + R.split("/")[0] in cmd and "r=" + R.split("/")[1] in cmd and q.count("{") == q.count("}"), cmd
            self.asked.append(nums)
            if self.down: return 1, "gh: connection refused"
            bad = [k for k in nums if k in self.small]
            data = {f"i{k}": {"comments": None if k in bad else {"totalCount": 1, "nodes": _C58(k)}} for k in nums}
            errs = [{"type": "RESOURCE_LIMITS_EXCEEDED", "path": ["repository", f"i{k}", "comments"], "message": "x"} for k in bad]
        else:
            nodes = [{**OPEN[1], "number": k, "updatedAt": self.updated, "labels": {"nodes": [{"name": "in-progress"}] if k % 2 else []},
                      "comments": self.shape(k) if k in self.big else {"totalCount": 1, "nodes": _C58(k)}} for k in range(1, self.n + 1)]
            data = {"open": conn(nodes), "closed": conn([]), "prs": {"nodes": []}, "openPrs": {"totalCount": 0}, "refs": conn([])}
            errs = [{"type": "RESOURCE_LIMITS_EXCEEDED", "path": ["repository", "open", "nodes", k - 1, "comments", "nodes"], "message": "x"} for k in sorted(self.big)]
        out = json.dumps({"data": {"repository": data, "rateLimit": rl}, **({"errors": errs} if errs else {})})
        return (1, out + "\ngh: Resource limits for this query exceeded.") if errs else (0, out)
def _r58(gh, at, fresh=False):
    if fresh: G.CACHE.unlink(missing_ok=True); G.REFUSED_LOG.unlink(missing_ok=True)
    return {i["number"]: i for i in G.refresh(gh, now=at)["open"]}
_last58 = lambda: G.REFUSED_LOG.read_text(encoding="utf-8").splitlines()[-1]
G.budget._save({})      # the fixtures above leave a nearly empty budget
_g58 = G.GAME; G.GAME = ""; G.RUNS.joinpath("owner_q.json").unlink(missing_ok=True)
try:
    # every shape of a refused part, no older copy (the server on 24 Dec): fetched again in small queries
    for _shape in (lambda k: None, lambda k: {"totalCount": 3, "nodes": None}, lambda k: {"totalCount": 3, "nodes": []}, lambda k: {"totalCount": 3, "nodes": [None] * 3}):
        gh = _Refusing(range(1, 27), shape=_shape); c = _r58(gh, _t58, fresh=True)
        assert all(c[k]["comments"] == _C58(k) and "comments_cut" not in c[k] and "_nocomments" not in c[k] for k in c), c[1]
        assert sorted(sum(gh.asked, [])) == list(range(1, 27)) and max(map(len, gh.asked)) <= G.REFETCH_SIZE, gh.asked
        assert all(k % 2 for k in gh.asked[0][:13]), "in-progress issues are asked first"
    # the evidence: which parts, how often, what it cost before (the refresh alone) and after (with the small queries)
    assert "issues=26 fetched=26 kept=0 left=0" in _last58() and "repository.open.nodes.*.comments.nodes:26" in _last58() and "cost=9+2" in _last58(), _last58()
    # nothing changed: the next refresh keeps the copy, no new query
    gh = _Refusing(range(1, 27)); c = _r58(gh, _t58 + 60)
    assert not gh.asked and c[3]["comments"] == _C58(3) and "comments_cut" not in c[3] and "kept=26 left=0" in _last58() and "cost=9+0" in _last58(), (gh.asked, _last58())
    # the issue changed since the copy: the old comments are not passed off as current
    gh = _Refusing([5], small=[5], updated="2026-12-24T11:00:00Z"); c = _r58(gh, _t58 + 120)
    assert gh.asked and c[5]["comments"] == _C58(5) and c[5]["comments_cut"], "refused twice: the old copy stays, marked cut (a reader asks GitHub)"
    assert "left=1" in _last58() and "in_progress_left=1" in _last58() and "repository.i*.comments:" in _last58(), _last58()
    gh = _Refusing([5], updated="2026-12-24T11:00:00Z"); c = _r58(gh, _t58 + 180)
    assert gh.asked == [[5]] and "comments_cut" not in c[5], "an entry that was left is asked again, though its updatedAt is the same now"
    # a cache written before this fix: empty + cut, same updatedAt -> asked again, not kept
    _old = G.load(); [i.update(comments=[], comments_cut=True) for i in _old["open"]]; G._save(_old)
    gh = _Refusing([4, 5], updated="2026-12-24T11:00:00Z"); c = _r58(gh, _t58 + 240)
    assert sorted(sum(gh.asked, [])) == [4, 5] and c[4]["comments"] == _C58(4) and c[5]["comments"] == _C58(5), gh.asked
    # refused for good, no copy: a smaller query is tried, then it is counted in the log and stays cut
    gh = _Refusing([7, 8, 9], small=[8]); c = _r58(gh, _t58, fresh=True)
    assert gh.asked == [[7, 9, 8], [8]] and c[8]["comments"] == [] and c[8]["comments_cut"] and c[7]["comments"] == _C58(7), gh.asked
    assert "fetched=2 kept=0 left=1 in_progress_left=0" in _last58(), _last58()
    # GitHub down in the small queries: one try, the refresh still succeeds and says what is left
    gh = _Refusing(range(1, 27), down=True); c = _r58(gh, _t58, fresh=True)
    assert len(gh.asked) == 1 and len(c) == 30 and "left=26 in_progress_left=13" in _last58(), (gh.asked, _last58())
    # the budget: never more than REFETCH_MAX queries in one refresh, none while the guard is critical
    gh = _Refusing(range(1, 101), small=range(1, 101), n=100); _r58(gh, _t58, fresh=True); assert len(gh.asked) == G.REFETCH_MAX, len(gh.asked)
    assert 60 * (31 + G.REFETCH_MAX) < 5000 * (100 - G.budget.SLOW_PCT) / 100, "an hour of refreshes at the cap stays above the guard's slow line"
    _lv58 = G.budget.level; G.budget.level = lambda *a, **k: "critical"
    try: gh = _Refusing([7]); c = _r58(gh, _t58, fresh=True); assert not gh.asked and "left=1" in _last58() and c[7]["comments_cut"], _last58()
    finally: G.budget.level = _lv58
    # an issue that is only longer than the window is not a refused part; a clean refresh logs a zero line, so "how often" has its total
    gh = _Refusing([7], shape=lambda k: {"totalCount": 40, "nodes": _C58(k) * 20}); c = _r58(gh, _t58, fresh=True)
    assert not gh.asked and c[7]["comments_cut"] and len(c[7]["comments"]) == 20 and "issues=0" in _last58(), (gh.asked, _last58())
    _r58(_Refusing([7], updated="2026-12-24T12:00:00Z"), _t58 + 60)
    _rep = G.refused_report(_t58 - 5, _t58 + 65)
    assert "1 of 2 refreshes" in _rep and "repository.open.nodes.*.comments.nodes" in _rep and "cost per refresh: 9.0 before, 9.5 after" in _rep, _rep
    assert G.refused_report(_t58 + 900, _t58 + 901) == "no refreshes logged in this window"
    # the pinned questions issue keeps its own read (with reactions); refused there too -> asked again like the rest
    G.RUNS.joinpath("owner_q.json").write_text(json.dumps({"issue": 7}), encoding="utf-8")
    gh = _Refusing([7]); c = _r58(gh, _t58, fresh=True); assert gh.asked == [[7]] and c[7]["comments"] == _C58(7) and "comments_cut" not in c[7], gh.asked
    # a PR whose comment list came back with a null entry keeps what it got, marked cut: never an older copy that hides a new verdict
    _pp = G._heal([G._flat({**PRS[0], "comments": {"totalCount": 2, "nodes": [None, *_C58(20)]}})], [{"number": 20, "comments": _C58(1)}])[0]
    assert _pp["comments"] == _C58(20) and _pp["comments_cut"], _pp
finally: G.GAME = _g58; G.RUNS.joinpath("owner_q.json").unlink(missing_ok=True)
print("ok #5802 refused comments are fetched again or counted")
