"""#5060: a merged PR closes its merge-click step (check `main-has:`) within 2 minutes (merge_pass, once a minute from the watchdog's fast pass, not at the next slow tick), and a step
closed while a slow tick is running is not put back on the needs-you list. Run: python3 tools/runner/test_merged_todo_5060.py"""
import base64, os, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import owner_todo as T, console_mirror as CM

NOW = 1_800_000_000
C = {"url": "http://x", "push_key": "p", "read_key": "r"}
item = lambda k, check: {"key": k, "repo": "o/a", "kind": "step", "title_he": "t " + k, "check": check, "status": "open", "created_at": NOW * 1000, "issue": None, "why": {"keep": "settings"}}
ITEMS = [item("merge", "main-has:CLAUDE.md=NEW"), item("other", "secret:X"), item("hand", "none: no check")]
main = ["old"]; reads, posts, sent = [], [], []
def gh(p):
    reads.append(p)
    if p == "repos/o/a/contents/CLAUDE.md?ref=main": return 0, {"content": base64.b64encode(main[0].encode()).decode()}
    return 1, None
ctx = lambda: T.Ctx(gh=gh, now=NOW, cfg={})
def http(method, url, key, body=None):
    if "todo-done" in url: posts.append(body["key"]); return 200, {}
    if "state=open" in url: return 200, {"todos": [dict(i) for i in ITEMS]}
    return 200, {}
CM.http = http
T.seed = lambda c, ctx: {}
T.merge_ok_items = lambda *a: []
T.merge_ok_batch = lambda *a: None
T.post_notice_seed = lambda *a: False

assert T.merge_pass(NOW, c=C, ctx=ctx(), send=sent.append) == 0 and not reads, "nothing known yet: no read"
T.tick(NOW, send=sent.append, ctx=ctx(), c=C)
assert "merge" in [i["key"] for i in T.open_snapshot(NOW)]

# the PR is not merged yet: the step stays; the file is read at most once a minute
reads.clear()
assert T.merge_pass(NOW + 100, c=C, ctx=ctx(), send=sent.append) == 0 and len(reads) == 1, reads
main[0] = "NEW"
assert T.merge_pass(NOW + 130, c=C, ctx=ctx(), send=sent.append) == 0 and len(reads) == 1, "throttled"
sent.clear()
assert T.merge_pass(NOW + 160, c=C, ctx=ctx(), send=sent.append) == 1
assert posts == ["merge"] and sent == ["✓ t merge"], (posts, sent)
assert "merge" not in [i["key"] for i in T.open_snapshot(NOW + 160)]
assert T.merge_pass(NOW + 230, c=C, ctx=ctx(), send=sent.append) == 0 and posts == ["merge"], "closed once"

# closed while a slow tick is running (owner_run, the CLI, merge_pass): the tick's end does not put it back
main[0] = "old"
def slow_gh(p):
    if "secrets" in p: T.drop_open("merge"); T.drop_open("hand")
    return gh(p)
T.tick(NOW + 400, send=sent.append, ctx=T.Ctx(gh=slow_gh, now=NOW + 400, cfg={}), c=C)
assert [i["key"] for i in T.open_snapshot(NOW + 400)] == ["other"], T.open_snapshot(NOW + 400)
assert not T._st().get("merge_steps"), "a dropped step is not checked again"
# the mark lasts for that tick only: a step the console still lists at the next tick is back
T.tick(NOW + 600, send=sent.append, ctx=ctx(), c=C)
assert sorted(i["key"] for i in T.open_snapshot(NOW + 600)) == ["hand", "merge", "other"]
print("ok")
