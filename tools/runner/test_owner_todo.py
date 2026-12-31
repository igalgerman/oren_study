"""#895 owner to-do list: keys, projects from config, grouping, every check (present / missing / error), daily reminder, weekly round,
seed idempotent, no repo name in the code. Run: python3 tools/runner/test_owner_todo.py"""
import os, re, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import owner_todo as T, console_mirror as CM
_build5668 = T.build
def _named(*a, **k): k["keep"] = k.get("keep") or "account-click"; return _build5668(*a, **k)
T.build = _named      # #5668: every card names its KEEP kind; this suite tests the other rules (the kind itself: test_needs_you_4083.py)
def _B(*a, **k): k.setdefault("no_check_why", "test item"); return T.build(*a, **k)   # #4083: every item has a check or a reason

DAY, NOW = 86400, 1_800_000_000
# no repo name in the to-do code
assert not re.search(r"igalgerman/\w", Path(T.__file__).read_text(encoding="utf-8")), "repo name hard-coded in owner_todo.py"

# keys: the same slug in two repos = two keys; the charset passes the console key rule
k1, k2 = T.make_key("p", "o/a", "s"), T.make_key("p", "o/b", "s")
assert k1 != k2 and re.fullmatch(r"[\w.:#-]+", k1), (k1, k2)
# projects: config entries + registry repo; adding a project = one entry
cfg = {"projects": {"game": {"repos": ["o/game"]}, "newp": {"repos": ["o/n1", "o/n2"]}}}
pr = T.projects(cfg, {"project": {"infra": {"repo": "o/infra"}, "game": {"repo": "o/old"}}})
assert pr == {"infra": ["o/infra"], "game": ["o/game", "o/old"], "newp": ["o/n1", "o/n2"]}, pr
assert T.repo_of("newp", cfg, {"project": {}}) == "o/n1"
# at most 3 steps
try: T.build("p", "o/a", 1, "t", "a|b|c|d"); raise SystemExit("4 steps accepted")
except ValueError: pass

# ---- checks with a fake gh / cloudflare ----
def ctx(gh=None, cf=None):
    return T.Ctx(gh=lambda p: (gh or {}).get(p, (1, None)), cf=lambda p: (cf or {}).get(p, (1, None)), now=NOW, cfg={"pages_project": "pg"})
sec = lambda *names: {"repos/o/a/actions/secrets?per_page=100": (0, {"secrets": [{"name": n} for n in names]})}
assert T.run_check("secret:X", "o/a", ctx(sec("X", "Y"))) is True
assert T.run_check("secret:Z", "o/a", ctx(sec("X"))) is False
assert T.run_check("secret:X", "o/a", ctx()) is None                      # error = stays open
ia = lambda sel: {"installation/repositories?per_page=1": (0, {"repository_selection": sel})}
assert T.run_check("app-all", "o/a", ctx(ia("all"))) is True and T.run_check("app-all", "o/a", ctx(ia("selected"))) is False
assert T.run_check("app-all", "o/a", ctx()) is None
br = lambda auto=True, **kw: {"repos/o/a/branches/main/protection": (0, kw), "repos/o/a": (0, {"allow_auto_merge": auto})}
good = {"required_status_checks": {"contexts": ["tests"]}, "enforce_admins": {"enabled": True}}
assert T.run_check("branch-rule", "o/a", ctx(br(**good))) is True
assert T.run_check("branch-rule", "o/a", ctx(br(auto=False, **good))) is False   # #3938 the rule is there but auto-merge is still off: phase 2 is not done
assert T.run_check("branch-rule", "o/a", ctx({"repos/o/a/branches/main/protection": (0, good)})) is None   # the repo read failed: stays open
assert T.run_check("branch-rule", "o/a", ctx(br(required_status_checks={"contexts": ["tests"]}, enforce_admins={"enabled": False}))) is False
assert T.run_check("branch-rule", "o/a", ctx(br(required_status_checks={"contexts": ["x"]}, enforce_admins={"enabled": True}))) is False
il = lambda d: {"repos/o/a/interaction-limits": (0, {"expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + d * DAY))})}
assert T.run_check("interaction-limit", "o/a", ctx(il(30))) is True and T.run_check("interaction-limit", "o/a", ctx(il(10))) is False
assert T.run_check("interaction-limit", "o/a", ctx({"repos/o/a/interaction-limits": (0, {})})) is False   # gone
cf = lambda *n: {"pages/projects/pg": (0, {"result": {"deployment_configs": {"production": {"env_vars": {x: {} for x in n}}}}})}
assert T.run_check("pages-secret:K", "o/a", ctx(cf=cf("K"))) is True and T.run_check("pages-secret:K", "o/a", ctx(cf=cf("J"))) is False
assert T.run_check("pages-secret:K", "o/a", ctx()) is None
assert T.run_check("repo-exists", "o/a", ctx({"repos/o/a": (0, {"id": 1})})) is True
# #3977: `repo-exists:<name>` / `branch-rule:<name>` read the NEW repo (same owner), never the project's repo; unreadable = open
assert T.run_check("repo-exists:new", "o/a", ctx({"repos/o/a": (0, {"id": 1})})) is False      # the old repo exists, the new one does not: open
assert T.run_check("repo-exists:new", "o/a", ctx({"repos/o/new": (0, {"id": 1})})) is True
assert T.run_check("repo-exists:new", "o/a", ctx({"repos/o/new": (1, {"message": "x"})})) is None   # cannot read: stays open
assert T.run_check("branch-rule:new", "o/a", ctx(br(**good))) is False                          # rule only on the old repo: open
assert T.run_check("branch-rule:new", "o/a", ctx({"repos/o/new/branches/main/protection": (0, good), "repos/o/new": (0, {"allow_auto_merge": True})})) is True
_seed = {x["slug"]: x for x in json.loads(T.SEED.read_text(encoding="utf-8"))}
assert _seed["infra-repo-create-3977"]["check"] == "repo-exists:sw-factory" and _seed["infra-repo-settings-3977"]["check"] == "branch-rule:sw-factory"
assert "infra-repo-create" not in _seed   # the old key's done row (closed by the wrong-repo check) stays history; the new slug = a new open card
assert T.run_check("nonsense:1", "o/a", ctx()) == "unknown"
import base64   # #1607: main-has:<path>=<text> (an owner script's change reached main)
mh = lambda t: {"repos/o/a/contents/CLAUDE.md?ref=main": (0, {"content": base64.b64encode(t.encode("utf-8")).decode() + "\n"})}
assert T.run_check("main-has:CLAUDE.md=approver.py", "o/a", ctx(mh("rule ... `tools/runner/approver.py` ..."))) is True
assert T.run_check("main-has:CLAUDE.md=approver.py", "o/a", ctx(mh("old rule"))) is False
assert T.run_check("main-has:CLAUDE.md=approver.py", "o/a", ctx()) is None                      # unreadable = stays open
assert T.run_check("main-has:CLAUDE.md=", "o/a", ctx(mh("x"))) is False
import json as _json
_seed = {i["slug"]: i for i in _json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "owner_todo_seed.json"), encoding="utf-8"))}
# #5668: seed cards that were over, a duplicate or the agents' own work are gone, and one still open on the console closes by its slug
for _s in ("branch-rule", "restart-all", "week-stop-99", "claude-md-owner-merge-3295", "claude-md-privacy-merge-3290", "claude-md-owner-scripts-3972", "console-answer-key-3589", "trigger-secrets-delete-3381"):
    assert _s not in _seed and T.retired({"key": "infra:o.i:" + _s, "check": "x"}), _s
# #3969: factory-key-shown = the marker the key script writes; the first factory-read-key card (game-site check) is retired, so it closes without a key being looked for
import playlog as _pl
_old, _pl.HOME = _pl.HOME, Path(tempfile.mkdtemp(prefix="fk-"))
assert T.run_check("factory-key-shown", "o/a", ctx()) is False
(_pl.HOME / "factory_key_shown").write_text("{}")
assert T.run_check("factory-key-shown", "o/a", ctx()) is True
_pl.HOME = _old
assert "pages-secret:FACTORY_READ_KEY" in T.RETIRED and T.run_check("pages-secret:FACTORY_READ_KEY", "o/a", ctx()) is True
assert _seed["factory-read-key-3969"]["check"] == "factory-key-shown" and "factory-read-key" not in _seed
# #3972: a card for a pending owner script holds ONE ready command (never "--check then without"), and the id is a registered one
import owner_run as _OR0
_reg = _OR0.load_registry()
_pending = [e for e in _reg if e["status"] == "pending"]
for _s in _seed.values():
    _txt = " ".join(_s["steps_he"])
    for _id in re.findall(r"owner_run\.py --only (\S+)", _txt): assert any(e["id"] == _id for e in _reg), (_s["slug"], _id)
    assert not any(e["file"] in _txt for e in _pending), (_s["slug"], "name the ONE command (owner_run.py --only <id>), not the script file")
# #1837: local-config = the PC's main checkout has config.local.toml and a clean config.toml (real git, temp repo)
import subprocess
lc = Path(tempfile.mkdtemp(prefix="lc-")); (lc / "tools" / "runner").mkdir(parents=True)
def lg(*a): subprocess.run(["git", *a], cwd=lc, capture_output=True, check=True)
lg("init", "-q"); lg("config", "user.email", "t@example.invalid"); lg("config", "user.name", "t")
(lc / "tools/runner/config.toml").write_text("a = 1\n"); lg("add", "."); lg("commit", "-qm", "i")
lctx = lambda: T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=NOW, cfg={}, main=lc)
(lc / "tools/runner/config.toml").write_text("a = 2\n")
assert T.run_check("local-config", "o/a", lctx()) is False, "config.toml still edited"
lg("checkout", "--", "tools/runner/config.toml")
assert T.run_check("local-config", "o/a", lctx()) is False, "no config.local.toml yet"
(lc / "tools/runner/config.local.toml").write_text("a = 2\n")
assert T.run_check("local-config", "o/a", lctx()) is True
assert T.run_check("local-config", "o/a", T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=NOW, cfg={}, main=Path(tempfile.mkdtemp()))) in (None, False), "not a repo: stays open"
# #2251: week-stop = config.local.toml sets governor_week_stop to 99
assert T.run_check("week-stop", "o/a", lctx()) is None or T.run_check("week-stop", "o/a", lctx()) is False
(lc / "tools/runner/config.local.toml").write_text("governor_week_stop = 97\n"); assert T.run_check("week-stop", "o/a", lctx()) is False
(lc / "tools/runner/config.local.toml").write_text("governor_week_stop = 99\n"); assert T.run_check("week-stop", "o/a", lctx()) is True
# #1900: slack-prefix = every allow-listed topic has its factory- channel (fake Slack list + private folder in a temp OREN_HOME)
import slack_bridge as SB, slack_io as SIO
sh = Path(tempfile.mkdtemp()); (sh / "slack").mkdir()
for f, v in (("bot_token", "b"), ("app_token", "a"), ("owner_id", "U1")): (sh / "slack" / f).write_text(v)
os.environ["OREN_HOME"] = str(sh); _real = SIO.SlackTopicsApi
class _FakeSlack:
    names = []
    def __init__(self, tok): pass
    def list(self): return [{"id": f"C{i}", "name": n} for i, n in enumerate(_FakeSlack.names)]
SIO.SlackTopicsApi = _FakeSlack
_FakeSlack.names = ["old-" + t for t in SB.ALLOWED_TOPICS]; assert T.run_check("slack-prefix", "o/a", ctx()) is False, "not renamed yet"
_FakeSlack.names = [SB.channel_name(t) for t in SB.ALLOWED_TOPICS[:-1]]; assert T.run_check("slack-prefix", "o/a", ctx()) is False, "one still missing"
_FakeSlack.names = [SB.channel_name(t) for t in SB.ALLOWED_TOPICS]; assert T.run_check("slack-prefix", "o/a", ctx()) is True
(sh / "slack" / "bot_token").unlink(); assert T.run_check("slack-prefix", "o/a", ctx()) is None, "no token: stays open"
SIO.SlackTopicsApi = _real; os.environ.pop("OREN_HOME", None)
# #1881: restarted-after-main = the watchdog lock was taken after the checkout's main commit
(lc / "tools/runner/.runs").mkdir(parents=True)
lk = lc / "tools/runner/.runs/watchdog.lock"
assert T.run_check("restarted-after-main", "o/a", lctx()) is None, "no lock file: stays open"
lk.write_text("1\nw\n1"); assert T.run_check("restarted-after-main", "o/a", lctx()) is False, "lock older than the commit"
lk.write_text(f"1\nw\n{int(time.time()) + 100}"); assert T.run_check("restarted-after-main", "o/a", lctx()) is True
# #2420: drop-key-stored = the marker file written by 2415_drop_key.py exists
import playlog as _PL; _dk = Path(tempfile.mkdtemp(prefix="dk-")); _PL_home, _PL.HOME = _PL.HOME, _dk
assert T.run_check("drop-key-stored", "o/a", ctx()) is False, "no marker: missing"
(_dk / "drop_key_stored").write_text("2026-12-05 10:00"); assert T.run_check("drop-key-stored", "o/a", ctx()) is True
_PL.HOME = _PL_home
# #3730: console-own-site = console.json points to the console's own site AND >= 1 phone has notifications on the NEW site (a count from /api/console/push-count)
_cj = Path(tempfile.mkdtemp(prefix="cj-")) / "console.json"; _CM_conf, T.CM.CONF = T.CM.CONF, _cj; _CM_http = T.CM.http
_pc = {"code": 200, "n": 0, "urls": []}
T.CM.http = lambda m, u, k, b=None: (_pc["urls"].append((u, k)) or (_pc["code"], {"n": _pc["n"]}))
assert T.run_check("console-own-site", "o/a", ctx()) is False, "no console.json: not switched"
_cj.write_text(json.dumps({"url": "https://old.test", "push_key": "p"})); assert T.run_check("console-own-site", "o/a", ctx()) is False, "still the old console"
_cj.write_text(json.dumps({"url": "https://old.test", "old_url": "https://old.test"})); assert T.run_check("console-own-site", "o/a", ctx()) is False, "same address: not switched"
assert not _pc["urls"], "nothing is asked of any site before the switch"
_cj.write_text(json.dumps({"url": "https://new.test", "old_url": "https://old.test", "read_key": "RK", "push_key": "p"}))
assert T.run_check("console-own-site", "o/a", ctx()) is False and _pc["urls"][-1] == ("https://new.test/api/console/push-count", "RK"), "switched, but no phone has notifications on the new site yet: stays open"
_pc["n"] = 1; assert T.run_check("console-own-site", "o/a", ctx()) is True, "one phone subscribed on the new site: done"
_pc["code"] = 500; assert T.run_check("console-own-site", "o/a", ctx()) is None, "the new site unreadable: stays open"
T.CM.CONF, T.CM.http = _CM_conf, _CM_http
# #3732: console-login = the console's own site answers its sign-in start with a redirect to Google (the login is set up); asked with no key and no login, redirect not followed
_cj.write_text(json.dumps({"url": "https://old.test", "push_key": "p"})); _lp = {"urls": [], "ans": (302, "https://accounts.google.com/o/oauth2/v2/auth?client_id=x")}; _CM_conf2 = T.CM.CONF; T.CM.CONF = _cj
T._login_probe = lambda u: (_lp["urls"].append(u) or _lp["ans"])
assert T.run_check("console-login", "o/a", ctx()) is False and not _lp["urls"], "the console is not on its own site yet: nothing is asked"
_cj.write_text(json.dumps({"url": "https://new.test", "old_url": "https://old.test", "read_key": "RK"}))
assert T.run_check("console-login", "o/a", ctx()) is True and _lp["urls"][-1] == "https://new.test/api/console/auth/start", "start redirects to Google: done"
_lp["ans"] = (503, ""); assert T.run_check("console-login", "o/a", ctx()) is False, "the site says login is off: stays open"
_lp["ans"] = (302, "https://evil.test/"); assert T.run_check("console-login", "o/a", ctx()) is False, "a redirect somewhere else is not Google"
_lp["ans"] = (0, ""); assert T.run_check("console-login", "o/a", ctx()) is None, "no answer: unknown, stays open"
T.CM.CONF = _CM_conf2
_i = _seed["console-login-3732"]; assert _i["issue"] == 3732 and _i["check"] == "console-login" and "owner_run.py --only 3732" in " ".join(_i["steps_he"]) and len(_i["steps_he"]) <= 3, "the owner to-do card: the script is its step, at most three steps, a done check"
# #2635: cf-read-token = the file cf_read.token in the private folder holds a token (fake value)
_cf = Path(tempfile.mkdtemp(prefix="cf-")); _PL.HOME = _cf
assert T.run_check("cf-read-token", "o/a", ctx()) is False, "no file: missing"
(_cf / "cf_read.token").write_text("junk"); assert T.run_check("cf-read-token", "o/a", ctx()) is False, "not a token shape"
(_cf / "cf_read.token").write_text("FAKETOKEN_" + "x" * 30 + "\n"); assert T.run_check("cf-read-token", "o/a", ctx()) is True
_PL.HOME = _PL_home
# #3321: dot-do-on = the Dot DO switch file in the private folder (OREN_HOME) says on; missing or anything unexpected = still open
_dh = Path(tempfile.mkdtemp(prefix="dotdo-")); _old_oh = os.environ.get("OREN_HOME"); os.environ["OREN_HOME"] = str(_dh)
try:
    assert T.run_check("dot-do-on", "o/a", ctx()) is False, "no switch file: off"
    (_dh / "dot").mkdir(); (_dh / "dot" / "relay_owner_order").write_text('{"on": false, "daily_cap": 3}'); assert T.run_check("dot-do-on", "o/a", ctx()) is False
    (_dh / "dot" / "relay_owner_order").write_text('{"on": true, "daily_cap": 3}'); assert T.run_check("dot-do-on", "o/a", ctx()) is True
    (_dh / "dot" / "relay_owner_order").write_text("junk"); assert T.run_check("dot-do-on", "o/a", ctx()) is False
finally:
    os.environ.pop("OREN_HOME", None) if _old_oh is None else os.environ.__setitem__("OREN_HOME", _old_oh)
# #3354: dot-powers-on = the DO switch on AND the answerer switch on with its allowed profile (a widened profile = still open)
_dh = Path(tempfile.mkdtemp(prefix="dotpow-")); os.environ["OREN_HOME"] = str(_dh)
try:
    import dot_answerer as _DA
    (_dh / "dot").mkdir(); (_dh / "dot" / "relay_owner_order").write_text('{"on": true, "daily_cap": 3}'); assert T.run_check("dot-powers-on", "o/a", ctx()) is False, "DO on, no answerer: still open"
    (_dh / "dot" / "answerer").write_text('{"on": true}'); assert T.run_check("dot-powers-on", "o/a", ctx()) is False, "answerer on with no profile: still open"
    _pr = {"tools": list(_DA.TOOLS), "model": "sonnet", "timeout_s": 600}; (_dh / "dot" / "answerer_profile.json").write_text(json.dumps(_pr)); assert T.run_check("dot-powers-on", "o/a", ctx()) is True
    (_dh / "dot" / "answerer_profile.json").write_text(json.dumps({**_pr, "tools": _pr["tools"] + ["Write"]})); assert T.run_check("dot-powers-on", "o/a", ctx()) is False, "a widened profile is not on"
finally:
    os.environ.pop("OREN_HOME", None) if _old_oh is None else os.environ.__setitem__("OREN_HOME", _old_oh)
_i = _seed["dot-powers-on"]; assert _i["issue"] == 3354 and _i["check"] == "dot-powers-on" and "--only 3321" in " ".join(T.expand_steps(_i["steps_he"])) and len(_i["steps_he"]) <= 3
_i = _seed["dot-do-on"]; assert _i["issue"] == 3321 and _i["check"] == "dot-do-on" and "--only 3321" in " ".join(T.expand_steps(_i["steps_he"])) and len(_i["steps_he"]) <= 3
var = lambda v: {"repos/o/a/actions/variables/DEPLOY_ENABLED": (0, {"name": "DEPLOY_ENABLED", "value": v})}   # #815
assert T.run_check("variable:DEPLOY_ENABLED=1", "o/a", ctx(var("1"))) is True and T.run_check("variable:DEPLOY_ENABLED=1", "o/a", ctx(var("true"))) is False
assert T.run_check("variable:DEPLOY_ENABLED=1", "o/a", ctx()) is None                                         # not set / unreadable = stays open
cm = lambda body, at: {"repos/o/a/issues/5/comments?per_page=100&sort=created&direction=desc": (0, [{"body": body, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))}])}
item = {"check": "trigger-seen", "repo": "o/a", "issue": 5, "created_at": NOW * 1000}
assert T.run_item(item, ctx(cm("hi <!-- trigger-run -->", NOW + 60))) is True
assert T.run_item(item, ctx(cm("hi <!-- trigger-run -->", NOW - 60))) is False      # older than the item
assert T.run_item(item, ctx(cm("no marker", NOW + 60))) is False

# ---- fake console (D1 behind the API) ----
class Fake:
    def __init__(s): s.rows = {}; s.notices = []
    def http(s, method, url, key, body=None):
        s.log = getattr(s, "log", []); s.log.append(method + " " + url)
        p = url.split("/api/console")[1].split("?")[0]
        if p == "/todo":
            r = s.rows.get(body["key"])
            if r: r.update({k: body[k] for k in ("title_he", "steps_he", "check", "missing", "why") if k in body}) if r["status"] == "open" else None; return 200, {"ok": True}
            s.rows[body["key"]] = dict(body, status=body.get("status", "open"), created_at=body.get("created_at", NOW * 1000)); return 200, {"ok": True}
        if p == "/todo-done":
            if body["done_by"] not in ("check", "owner", "agent", "retired", "credit_review"): return 400, {}        # as the real console (console_part.js): any other word closes nothing
            r = s.rows[body["key"]]; r.update(status=body["status"], done_by=body["done_by"]); return 200, {"ok": True}
        if p == "/todos": return 200, {"todos": [r for r in s.rows.values() if "all" in url or "full" in url or r["status"] == "open"]}
        if p == "/notices": return 200, {"notices": s.notices}
        return 404, {}
fk = Fake(); CM.http = fk.http
C = {"url": "https://x.test", "push_key": "p", "read_key": "r"}
sent = []

# ---- add: runs the check once; already done -> not added; second add = exists ----
it = _B("game", "o/g", 791, "KID", "a|b", "secret:KID_NAME")
assert T.add(C, it, ctx(sec("KID_NAME") and {"repos/o/g/actions/secrets?per_page=100": (0, {"secrets": [{"name": "KID_NAME"}]})})) == "done" and not fk.rows
assert T.add(C, it, ctx({"repos/o/g/actions/secrets?per_page=100": (0, {"secrets": []})})) == "added" and len(fk.rows) == 1
assert T.add(C, it, ctx()) == "exists" and len(fk.rows) == 1

# ---- #1523: two different titles never share a key (Hebrew letters were dropped from the slug) ----
t1, t2 = "להגדיר גישת API לשרת", "לחדש את מפתח ה-API של הענן"
b1, b2 = _B("infra", "o/i", 1, t1, "a"), _B("infra", "o/i", 2, t2, "b")
assert b1["key"] != b2["key"] and re.fullmatch(r"[\w.:#-]+", b1["key"]) and re.fullmatch(r"[\w.:#-]+", b2["key"]), (b1["key"], b2["key"])
assert _B("infra", "o/i", 1, t1, "a")["key"] == b1["key"]                    # the same title = the same key
assert _B("infra", "o/i", 9, "  " + t1 + " ", "x")["key"] == b1["key"]       # stray spaces do not make a new item
fk.rows.clear()
assert T.add(C, b1, ctx()) == "added" and T.add(C, b2, ctx()) == "added" and len(fk.rows) == 2   # the second is NOT dropped as 'exists'
assert T.add(C, b1, ctx()) == "exists" and len(fk.rows) == 2                      # the same title again = exists
assert _B("p", "o/a", 1, "t", "", slug="fixed")["key"] == "p:o.a:fixed"      # an explicit slug (seed, deploy_flip) keeps its key
# an item stored under the OLD key (slug of the ASCII words only) keeps it, and its own title is still 'exists'
fk.rows.clear(); old = dict(b1, key=T.make_key("infra", "o/i", T.slugify(t1)))
T.push(C, old)
assert T.add(C, b1, ctx()) == "exists" and len(fk.rows) == 1 and old["key"] in fk.rows and old["key"] != b1["key"]
assert T.add(C, b2, ctx()) == "added" and len(fk.rows) == 2                       # but a different title with that old slug is added
fk.rows.clear()

REAL_SEED = T.SEED
T.SEED = Path(tempfile.mkdtemp(prefix="seed-")) / "empty.json"; T.SEED.write_text("[]", encoding="utf-8")   # the tick tests below run with no seed items
# ---- tick: passing check closes ONE '✓ title'; failing stays; error stays; new item pings once ----
fk.rows.clear(); T._save({})
a = _B("game", "o/g", 1, "אחד", "x", "secret:A"); b = _B("infra", "o/i", 2, "שניים", "y", "secret:B"); c3 = _B("infra", "o/i", 3, "שלוש", "z", "")
for x in (a, b, c3): T.push(C, x)
G = {"repos/o/g/actions/secrets?per_page=100": (0, {"secrets": [{"name": "A"}]}), "repos/o/i/actions/secrets?per_page=100": (1, None)}
assert T.tick(now=NOW, send=sent.append, ctx=ctx(G), c=C) is False
assert sent == ["✓ אחד"], sent
assert fk.rows[a["key"]]["status"] == "done" and fk.rows[a["key"]]["done_by"] == "check"
assert fk.rows[b["key"]]["status"] == "open" and fk.rows[c3["key"]]["status"] == "open"          # error / owner-confirm items stay open
assert T.tick(now=NOW + 60, send=sent.append, ctx=ctx(G), c=C) is False and sent == ["✓ אחד"]     # not again
# #875: the retired check "ask-page-off" passes at once: a card still open from #3303 closes with NO '✓' notice, and the seed no longer makes it
rt = _B("infra", "o/i", 3303, "לכבות את דף השאלות", "x", "ask-page-off"); T.push(C, rt); sent.clear()
assert T.run_check("ask-page-off", "o/i", ctx(G)) is True
T.tick(now=NOW + 120, send=sent.append, ctx=ctx(G), c=C)
assert fk.rows[rt["key"]]["status"] == "done" and fk.rows[rt["key"]]["done_by"] == "retired" and not [x for x in sent if "✓" in x], (fk.rows[rt["key"]], sent)
assert "ask-page-off" not in REAL_SEED.read_text(encoding="utf-8"), "the seed no longer makes the card"
# #3967: the DIAG_KEY secret step is retired: the open card passes with no secret set, and the seed no longer makes it
assert T.run_check("secret:DIAG_KEY", "o/a", ctx()) is True and "secret:DIAG_KEY" in T.RETIRED
assert "diag-key-actions-secret" not in REAL_SEED.read_text(encoding="utf-8")
# a new item after the first pass raises ONE count ping
T.push(C, _B("data", "o/d", 4, "ארבע", "", "")); sent.clear()
T.tick(now=NOW + 180, send=sent.append, ctx=ctx(G), c=C); assert sent == ["➕ מחכה לך (3)"], sent
# #3726: the tick saves the open list (key, kind, title, when it was made) for the needs-you tile; an old or missing list is None = unknown, never []
snap = T.open_snapshot(NOW + 180)
assert snap is not None and sorted(x["title"] for x in snap) == sorted(r["title_he"] for r in fk.rows.values() if r["status"] == "open"), snap
assert all(set(x) - {"issue", "repo", "steps"} == {"key", "kind", "title", "at", "auto"} and x["kind"] == "step" for x in snap), snap   # #3954: issue, repo, steps for the panel's "do now" card
assert T.open_snapshot(NOW + 180 + 1201) is None, "a list older than 20 min is unknown"
_st0 = T._st(); T._save({}); assert T.open_snapshot(NOW + 180) is None, "no list saved = unknown"; T._save(_st0)
# #4992: a step that waits on other work (#3954 waits_pass) is not in the needs-you list: the tile, the console count and the chat card count what the board counts (9, not 12)
_wp = T.waits_pass; _wk = next(r["key"] for r in fk.rows.values() if r["status"] == "open")
T.waits_pass = lambda c, items, now, st, ctx=None: {_wk: {"repo": "o/i", "on": "#9", "when": "x"}}
T.tick(now=NOW + 260, send=lambda *_: None, ctx=ctx(G), c=C)   # a tick reads the console at most once a minute (POLL_MIN_S)
_s2 = T.open_snapshot(NOW + 260); T.waits_pass = _wp
assert _s2 is not None and _wk not in {x["key"] for x in _s2} and len(_s2) == len(snap) - 1, (_wk, _s2)
T.tick(now=NOW + 330, send=lambda *_: None, ctx=ctx(G), c=C); assert len(T.open_snapshot(NOW + 330)) == len(snap), "no longer waiting: back in the list"
# a tapped item whose check still fails says what is missing
fk.rows[b["key"]]["tap_at"] = NOW * 1000; sent.clear()
T.tick(now=NOW + 240, send=sent.append, ctx=ctx({"repos/o/i/actions/secrets?per_page=100": (0, {"secrets": []})}), c=C)
assert fk.rows[b["key"]].get("missing") and fk.rows[b["key"]]["status"] == "open"

# ---- #2116: the tick seeds by itself: a new slug in the seed file appears, once, never again, with ONE ping ----
_proj = T.projects; T.projects = lambda cfg=None, reg=None: {"game": ["o/g"], "infra": ["o/i"]}
T.SEED.write_text(json.dumps([{"project": "game", "slug": "new-one", "title_he": "חדש", "steps_he": ["a"], "check": "none:test"}]), encoding="utf-8")
fk.rows.clear(); T._save({}); sent.clear()
T.tick(now=NOW, send=sent.append, ctx=ctx(), c=C)                      # first pass: baseline, item appears
assert [r["title_he"] for r in fk.rows.values()] == ["חדש"], fk.rows
T.SEED.write_text(json.dumps([{"project": "game", "slug": "new-one", "title_he": "חדש", "steps_he": ["a"], "check": "none:test"},
                              {"project": "game", "slug": "newer", "title_he": "חדש יותר", "steps_he": ["a"], "check": "none:test"}]), encoding="utf-8")
sent.clear(); T.tick(now=NOW + 3600, send=sent.append, ctx=ctx(), c=C)   # #2628: the seed runs hourly
assert len(fk.rows) == 2 and sent == ["➕ מחכה לך (2)"], (fk.rows, sent)   # one ping for the one new item
fk.rows[T.make_key("game", "o/g", "new-one")]["status"] = "done"
sent.clear(); T.tick(now=NOW + 7200, send=sent.append, ctx=ctx(), c=C)
assert len(fk.rows) == 2 and fk.rows[T.make_key("game", "o/g", "new-one")]["status"] == "done" and sent == [], (fk.rows, sent)   # a done key is never re-added
T.projects = _proj
# note of PR #2129: a seed failure (a seed entry whose project has no repo) sets the tick's failed flag, so the to-do alarm sees it
T.SEED.write_text(json.dumps([{"project": "nosuchproject", "slug": "bad-one", "title_he": "x", "steps_he": ["a"], "check": "none:test"}]), encoding="utf-8")
T._save({}); assert T.tick(now=NOW + 20000, send=sent.append, ctx=ctx(), c=C) is True, "a failed seed entry makes the tick report a failure"
T.SEED.write_text("[]", encoding="utf-8"); T._save({}); assert T.tick(now=NOW + 30000, send=sent.append, ctx=ctx(), c=C) is not True, "no seed failure: no failure"

# #3949: a failed tick says WHY (the HTTP status of the failed console call), so the watchdog alarm is never a bare 'started failing'
T.SEED.write_text("[]", encoding="utf-8"); T._save({}); _h0 = CM.http
CM.http = lambda m, u, k, b=None: (503, {})
assert T.tick(now=NOW + 40000, send=sent.append, ctx=ctx(), c=C) is True
assert "503" in T.fail_reason() and "todos" in T.fail_reason(), T.fail_reason()
CM.http = lambda m, u, k, b=None: (0, {})
T._save({}); assert T.tick(now=NOW + 50000, send=sent.append, ctx=ctx(), c=C) is True and "no network" in T.fail_reason(), T.fail_reason()
CM.http = _h0; fk.rows.clear(); T._save({}); assert T.tick(now=NOW + 60000, send=sent.append, ctx=ctx(), c=C) is not True and T.fail_reason() == "", "a good tick has no reason"

# ---- daily reminder: once per 24 h, count per project, no titles ----
fk.rows.clear(); T._save({}); sent.clear()
for x in (_B("infra", "o/i", 1, "סוד פרטי א", "", ""), _B("infra", "o/i", 2, "סוד פרטי ב", "", ""), _B("game", "o/g", 3, "ג", "", "")): T.push(C, x)
for r in fk.rows.values(): r["created_at"] = (NOW - 2 * DAY) * 1000
T.tick(now=NOW, send=sent.append, ctx=ctx(), c=C)
d = [s for s in sent if s.startswith("⏳")]; assert len(d) == 1 and "infra 2" in d[0] and "game 1" in d[0] and "סוד" not in d[0], sent
T.tick(now=NOW + 3600, send=sent.append, ctx=ctx(), c=C); assert len([s for s in sent if s.startswith("⏳")]) == 1
T.tick(now=NOW + DAY + 60, send=sent.append, ctx=ctx(), c=C); assert len([s for s in sent if s.startswith("⏳")]) == 2
sent.clear(); fk.rows.clear(); T.tick(now=NOW + 5 * DAY, send=sent.append, ctx=ctx(), c=C); assert sent == []   # nothing open: quiet

# ---- weekly: Sunday 20:00 Israel only, once per week ----
from datetime import datetime
from zoneinfo import ZoneInfo
sun = datetime(2026, 11, 29, 20, 5, tzinfo=ZoneInfo("Asia/Jerusalem")).timestamp()    # a Sunday
assert T.israel_now(sun).weekday() == 6
fk.rows.clear(); T._save({"seen": [], "daily": sun}); sent.clear()
T.push(C, _B("infra", "o/i", 9, "אישור מיזוג", "", "", kind="merge-ok"))
note = [{"text_he": "בחרתי באפשרות המומלצת", "at": sun * 1000 - 1000}]
T.tick(now=sun - 4 * 3600, send=sent.append, ctx=ctx(), c=C, notices=note); assert not [s for s in sent if "סיכום" in s]   # 16:05 = too early
T.tick(now=sun, send=sent.append, ctx=ctx(), c=C, notices=note)
w = [s for s in sent if "סיכום" in s]; assert len(w) == 1 and "לשנות" in w[0] and "בחרתי" in w[0] and "אישור מיזוג" in w[0], sent
T.tick(now=sun + 600, send=sent.append, ctx=ctx(), c=C, notices=note); assert len([s for s in sent if "סיכום" in s]) == 1

# #3390 idle alarm: ONE line "N changes still unseen in play" in the weekly round, never repeated inside the week; none when nothing is idle
fk.rows.clear(); T._save({"seen": [], "daily": sun}); sent.clear()
T.tick(now=sun, send=sent.append, ctx=ctx(), c=C, notices=[], unseen="👁 3 שינויים עדיין לא נראו במשחק")
w = [s for s in sent if "סיכום" in s]; assert len(w) == 1 and w[0].count("לא נראו במשחק") == 1, sent
T.tick(now=sun + 600, send=sent.append, ctx=ctx(), c=C, notices=[], unseen="👁 3 שינויים עדיין לא נראו במשחק"); assert len([s for s in sent if "לא נראו" in s]) == 1, "not repeated inside a week"
assert "לא נראו" not in T.weekly_text([], [{"text_he": "x"}], unseen="")
assert T.weekly_text([], [], unseen="👁 שינוי אחד עדיין לא נראה במשחק").endswith("שינוי אחד עדיין לא נראה במשחק")
nxt = sun + 7 * DAY; T.tick(now=nxt, send=sent.append, ctx=ctx(), c=C, notices=[], unseen="👁 3 שינויים עדיין לא נראו במשחק")
assert len([s for s in sent if "לא נראו" in s]) == 2, "next week the line comes again while lines are still idle"
import seen_in_play as _SP, time as _t                                     # the default source: the real list + the private presence date
_h2 = Path(tempfile.mkdtemp()); _lst = _h2 / "l.md"; _lst.write_text("| #1 | A works? | waiting | 2026-11-01 |\n", encoding="utf-8")
assert "שינוי אחד" in _SP.weekly_line(sun, home=_h2, path=_lst)

# #5250/#5255: no seed step names a script that is not in the tree (a path, a bare file name, or `--only <registry id>` / `ONE_COMMAND:<id>`)
_root = T.HERE.parents[1]
_reg_files = {e["id"]: e["file"] for e in _OR0.load_registry()}
def missing_scripts(steps):
    txt = " ".join(steps).replace("\\", "/"); bad = []
    for n in re.findall(r"[\w./:-]*\w\.(?:py|ps1|sh|js)\b", txt):
        if n.startswith("../"): continue      # a temp copy the step itself makes (git show origin/main:<path> > ../x.py): the source path is checked
        n = n.split("origin/main:")[-1]
        if "tools/" in n: ok = (_root / n[n.index("tools/"):]).is_file()
        else: ok = any(_root.glob(f"tools/**/{n}"))
        if not ok: bad.append(n)
    for i in re.findall(r"(?:owner_run\.py --only |ONE_COMMAND:)([\w.-]+)", txt):
        f = _reg_files.get(i, i)
        if not (_root / "tools/owner_scripts" / f).is_file(): bad.append(i)
    return bad
assert missing_scripts(["python3 tools/owner_scripts/999_gone.py"]) and missing_scripts(["run gone_tool.py"]) and missing_scripts(["owner_run.py --only 862"]) and missing_scripts(["C:\\x\\tools\\gone.py"])
assert not missing_scripts(["python3 tools/owner_scripts/1831_slack_bridge_setup.py --check", "owner_run.py --only 3295", "game_settings.py --apply"])
_bad = {s["slug"]: missing_scripts(s["steps_he"]) for s in _json.loads(REAL_SEED.read_text(encoding="utf-8")) if missing_scripts(s["steps_he"])}
assert not _bad, ("seed steps name scripts that are not in the tree", _bad)

# #5255: a removed seed entry leaves its card on the console: an OPEN one closes as retired, with no '✓' notice
_h5255 = Fake(); _old_http = CM.http; CM.http = _h5255.http; _sd = T.SEED; T.SEED = Path(tempfile.mkdtemp(prefix="seed5255-")) / "s.json"; T.SEED.write_text("[]", encoding="utf-8"); T._save({})
_gone_cards = {"claude-md-approver-1607": "main-has:CLAUDE.md=approver.py", "merge-app-secrets": "secret:MERGE_APP_KEY", "slack-factory-prefix": "slack-prefix",
               "console-watch-key-3503": "pages-secret:CONSOLE_WATCH_KEY"}   # #5798: an agent stores this key (tools/console_key.py), never as a Pages secret, so its check could not pass
for _slug, _chk in _gone_cards.items(): T.push(C, _B("infra", "o/i", 1, _slug, "x", _chk, "step", _slug))
_sent = []
T.tick(now=NOW, send=_sent.append, ctx=ctx(), c=C, notices=[])
for _slug in _gone_cards:
    _row = _h5255.rows[T.make_key("infra", "o/i", _slug)]; assert _row["status"] == "done" and _row["done_by"] == "retired", _row
assert not [m for m in _sent if m.startswith("✓")], _sent
CM.http = _old_http; T.SEED = _sd; T._save({})
assert "console-watch-key-3503" not in {x["slug"] for x in _json.loads(REAL_SEED.read_text(encoding="utf-8"))}, "#5798: the seed no longer makes the watch key card"
for _id in ("3503", "3424"): assert "tools/console_key.py" in next(e for e in _reg if e["id"] == _id).get("note", ""), ("#5798: the registry note names the agent command", _id)

# #1899/#5224: slack-dot-ids = the flag dot:ids-missing is gone: dot_id + dot_channel, and a bot id (file, else auth.test) that differs from dot_id
_h = Path(tempfile.mkdtemp()); _old = os.environ.get("OREN_HOME"); os.environ["OREN_HOME"] = str(_h)
try:
    assert T.run_check("slack-dot-ids", "o/a", lctx()) is False, "nothing yet"
    (_h / "slack").mkdir()
    (_h / "slack" / "dot_id").write_text("UDOT\n"); (_h / "slack" / "bot_id").write_text("UBOT\n")
    assert T.run_check("slack-dot-ids", "o/a", lctx()) is False, "dot_channel missing"
    (_h / "slack" / "dot_channel").write_text("C1\n"); assert T.run_check("slack-dot-ids", "o/a", lctx()) is True
    (_h / "slack" / "bot_id").write_text("UDOT\n"); assert T.run_check("slack-dot-ids", "o/a", lctx()) is False, "same ids: the bridge still flags"
    import slack_io as _SIO; _api = _SIO.api; (_h / "slack" / "bot_id").unlink()
    try:
        for _n, _v in (("bot_token", "xoxb-fake"), ("app_token", "xapp-fake"), ("owner_id", "UOWN")): (_h / "slack" / _n).write_text(_v + "\n")
        _SIO.api = lambda m, tok, **kw: {"ok": True, "user_id": "UBOT", "bot_id": "BBOT"}; assert T.run_check("slack-dot-ids", "o/a", lctx()) is True, "bot id from auth.test"
        def _down(*a, **k): raise OSError("down")
        _SIO.api = _down; assert T.run_check("slack-dot-ids", "o/a", lctx()) is None, "Slack unreadable = stays open"
    finally:
        _SIO.api = _api
finally:
    os.environ.pop("OREN_HOME", None) if _old is None else os.environ.__setitem__("OREN_HOME", _old)

# #2010: slack-dot-channels = dot_channel AND dot_from_channel exist (an old single dot_channel alone is not enough)
_h = Path(tempfile.mkdtemp()); _old = os.environ.get("OREN_HOME"); os.environ["OREN_HOME"] = str(_h)
try:
    (_h / "slack").mkdir(); (_h / "slack" / "dot_channel").write_text("X\n")
    assert T.run_check("slack-dot-channels", "o/a", lctx()) is False, "only the old single channel id"
    (_h / "slack" / "dot_from_channel").write_text("Y\n"); assert T.run_check("slack-dot-channels", "o/a", lctx()) is True
finally:
    os.environ.pop("OREN_HOME", None) if _old is None else os.environ.__setitem__("OREN_HOME", _old)

# ---- a to-do the owner did goes away by itself: the new checks, the seed reaching an open card, the chat's "done" ----
assert T.run_check("repo-frozen:old", "o/i", ctx({"repos/o/old": (0, {"archived": True, "private": True}), "repos/o/old/actions/permissions": (0, {"enabled": False})})) is True
assert T.run_check("repo-frozen:old", "o/i", ctx({"repos/o/old": (0, {"archived": True, "private": True}), "repos/o/old/actions/permissions": (0, {"enabled": True})})) is False, "Actions still on"
assert T.run_check("repo-frozen:old", "o/i", ctx({"repos/o/old": (0, {"archived": True, "private": False})})) is False
assert T.run_check("repo-frozen:old", "o/i", ctx()) is None
og = Path(tempfile.mkdtemp(prefix="og-")); subprocess.run(["git", "init", "-q"], cwd=og, check=True)
octx = T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=NOW, cfg={}, main=og)
assert T.run_check("origin:new-repo", "o/i", octx) is None, "no origin yet: unknown"
subprocess.run(["git", "remote", "add", "origin", "https://example.invalid/o/old-repo.git"], cwd=og, check=True)
assert T.run_check("origin:new-repo", "o/i", octx) is False
subprocess.run(["git", "remote", "set-url", "origin", "git@example.invalid:o/new-repo.git"], cwd=og, check=True)
assert T.run_check("origin:new-repo", "o/i", octx) is True
import io, contextlib, credit_review as CR
fk.rows.clear(); it = _B("infra", "o/i", 3447, "סבב הקרדיט נעצר", "x", "", "step", "credit-stop-credit"); T.push(C, it)
assert T.close(C, it, "credit_review") and fk.rows[it["key"]]["status"] == "done", "the credit card closes when the round runs again"
T.push(C, _B("infra", "o/i", 1, "להדביק", "x", "", "step", "paste-it")); k = T.make_key("infra", "o/i", "paste-it")
assert T._open_of([fk.rows[k]], NOW)[0]["auto"] is False
_conf = CM.conf; CM.conf = lambda: C
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert T.main(["done", "no-such"]) == 1 and T.main(["done", "paste-it"]) == 0
CM.conf = _conf
assert fk.rows[k]["status"] == "done" and fk.rows[k]["done_by"] == "owner"
T._save({})

T.SEED = REAL_SEED
def seed_all(c, cx):
    """#4724: one seed run checks at most SEED_CHECKS_PER_RUN new entries; run it until nothing is deferred -> the summed counts."""
    tot = {"added": 0, "done": 0, "failed": 0}
    for _ in range(50):
        r = T.seed(c, cx)
        for k in tot: tot[k] += r[k]
        if not r.get("deferred"): return {**r, **tot}      # exists / held / deferred: as the last run saw them
    raise AssertionError("the seed never finished")
# ---- #3977: the old create card (closed by the wrong-repo check) is history; the seed opens the new one by itself while the new repo is missing ----
fk.rows.clear(); T._save({})
_oldk = T.make_key("infra", "o/i", "infra-repo-create"); fk.rows[_oldk] = dict(key=_oldk, project="infra", repo="o/i", kind="step", title_he="old", status="done", done_by="check", check="repo-exists")
_old_only = lambda p: (0, {"id": 1, "allow_auto_merge": True, "required_status_checks": {"contexts": ["tests"]}, "enforce_admins": {"enabled": True}}) if "sw-factory" not in p and p in ("repos/o/i", "repos/o/i/branches/main/protection") else (1, None)
_m = T.Ctx(gh=_old_only, cf=lambda p: (1, None), now=NOW, cfg={}); _pm = T.projects; T.projects = lambda cfg=None, reg=None: {"infra": ["o/i"], "game": ["o/g"], "data": ["o/d"]}
seed_all(C, _m)
_new = {k: r for k, r in fk.rows.items() if k.endswith("infra-repo-create-3977") or k.endswith("infra-repo-settings-3977") or "3977" in k}
assert len(_new) == 2 and all(r["status"] == "open" for r in _new.values()), _new
assert fk.rows[_oldk]["status"] == "done"
T.projects = _pm
fk.rows.clear(); T._save({})
# ---- seed: idempotent; already-done items are seeded as done ----
fk.rows.clear(); T._save({})
cfg2 = {"projects": {"game": {"repos": ["o/g"]}, "data": {"repos": ["o/d"]}, "infra": {"repos": ["o/i"]}}}
allok = lambda p: (0, {"secrets": [{"name": n} for n in ("PRIVATE_NAMES",)], "repository_selection": "all", "id": 1, "allow_auto_merge": True, "expires_at": "2099-01-01T00:00:00Z",
                       "required_status_checks": {"contexts": ["tests"]}, "enforce_admins": {"enabled": True}})
x = T.Ctx(gh=lambda p: allok(p), cf=lambda p: (1, None), now=NOW, cfg={})
T.projects = lambda cfg=None, reg=None: {"infra": ["o/i"], "game": ["o/g"], "data": ["o/d"]}
n1 = seed_all(C, x); n2 = T.seed(C, x)
total = len(json.loads(T.SEED.read_text(encoding="utf-8")))
_held = n1["held"]      # #4431: an entry whose owner script is held in the registry opens no card
assert n1["added"] + n1["done"] + _held == total and n2 == {"added": 0, "done": 0, "exists": total - _held, "failed": 0, "held": _held, "deferred": 0}, (n1, n2)
assert len(fk.rows) == total - _held
done = {r["title_he"] for r in fk.rows.values() if r["status"] == "done"}
for need in ("PRIVATE_NAMES", "להחיל על מאגר התשתית", "מאגר המשחק", "מאגר הנתונים", "All repositories"): assert any(need in t for t in done), (need, done)
assert all(len(r["steps_he"]) <= 3 for r in fk.rows.values())
# ---- #6184: a card with `after` comes only when the other card is done (both name the same command) ----
_lk, _sv = (T.make_key("infra", "o/i", s) for s in ("agy-lock-6184", "agy-server-6183"))
assert fk.rows[_sv]["status"] == "open" and _lk not in fk.rows
fk.rows[_sv]["status"] = "dropped"; T.seed(C, x); assert _lk not in fk.rows
fk.rows[_sv]["status"] = "done"; T.seed(C, x); assert _lk in fk.rows
_wk6 = T.make_key("infra", "o/i", "agy-work-6185"); assert _wk6 not in fk.rows      # #6185: the third run of the same command, after the second
fk.rows[_lk]["status"] = "done"; T.seed(C, x); assert _wk6 in fk.rows and T.run_check("agy-work", "o/i", x) is (None if os.name == "nt" else False)
# ---- #4544: the full read fails -> the seed pushes nothing (no empty 'have') and says failed ----
_fe = T.fetch; _pushed = []; _pp = T.push
T.fetch = lambda c, state="open": None; T.push = lambda c, it: _pushed.append(it) or True
_nf = T.seed(C, x); assert _nf["failed"] == 1 and _nf["added"] == 0 and not _pushed, (_nf, _pushed)
T.fetch = _fe; T.push = _pp
assert T.by_key([{"key": "a"}, {"key": "b"}]) == {"a": {"key": "a"}, "b": {"key": "b"}} and T.by_key(None) == {}
_js = (Path(T.__file__).resolve().parents[1] / "console" / "console_part.js").read_text(encoding="utf-8")
assert "ON questions(answered_at)" in _js and "ON todos(status,created_at)" in _js, "indexes missing"
# ---- #3972: an OPEN card whose seed text changed gets the new text; a done one is left alone ----
_open = next(r for r in fk.rows.values() if r["status"] == "open"); _done = next(r for r in fk.rows.values() if r["status"] == "done")
_want = list(_open["steps_he"]); _open["steps_he"] = ["old step"]; _done["steps_he"] = ["old done step"]
assert T.seed(C, x)["failed"] == 0 and _open["steps_he"] == _want and _done["steps_he"] == ["old done step"], (_open, _done)
# ---- #1586: console-push-keys: the secret only skips the ask (no auto-close, the owner confirms the live phone notification) ----
pk = [x for x in json.loads(T.SEED.read_text(encoding="utf-8")) if x["slug"] == "console-push-keys"][0]
assert pk["check"].startswith("none:") and pk["skip_if"] == "pages-secret:VAPID_PRIVATE_KEY" and len(pk["steps_he"]) == 3 and "python3" not in pk["steps_he"][0]
fk.rows.clear()
it = _B("game", "o/g", 1586, pk["title_he"], pk["steps_he"], pk["check"], "step", pk["slug"])
cf_set = lambda p: (0, {"result": {"deployment_configs": {"production": {"env_vars": {"VAPID_PRIVATE_KEY": {}}}}}})
cf_none = lambda p: (0, {"result": {"deployment_configs": {"production": {"env_vars": {}}}}})
assert T.add(C, it, T.Ctx(gh=lambda p: (1, None), cf=cf_set, now=NOW, cfg={}), skip_if=pk["skip_if"]) == "done" and not fk.rows    # already set: no ask
assert T.add(C, it, T.Ctx(gh=lambda p: (1, None), cf=cf_none, now=NOW, cfg={}), skip_if=pk["skip_if"]) == "added" and len(fk.rows) == 1
# note of PR #2129: the seed saves a skip_if 'already set' as done, so the next tick finds the key and runs no Cloudflare check
fk.rows.clear(); _cfn = []
def cf_count(p): _cfn.append(p); return cf_set(p)
assert T.add(C, it, T.Ctx(gh=lambda p: (1, None), cf=cf_count, now=NOW, cfg={}), record_done=True, skip_if=pk["skip_if"]) == "done" and [r["status"] for r in fk.rows.values()] == ["done"]
_n = len(_cfn); assert T.add(C, it, T.Ctx(gh=lambda p: (1, None), cf=cf_count, now=NOW, cfg={}), record_done=True, skip_if=pk["skip_if"]) == "exists" and len(_cfn) == _n
fk.rows.clear(); assert T.add(C, it, T.Ctx(gh=lambda p: (1, None), cf=cf_none, now=NOW, cfg={}), skip_if=pk["skip_if"]) == "added"   # back to the open item the tick test below needs
T.SEED = Path(tempfile.mkdtemp()) / "e.json"; T.SEED.write_text("[]")   # tick test: no seed items
sent = []; T.tick(now=NOW, send=sent.append, ctx=T.Ctx(gh=lambda p: (1, None), cf=cf_set, now=NOW, cfg={}), c=C)
assert [r["status"] for r in fk.rows.values()] == ["open"] and not [m for m in sent if m.startswith("✓")], sent   # secret set later: the item stays open
# ---- #1308: a console error (403 wrong key, 0 no network) fails loudly: non-zero exit, one line naming the cause, never an empty list ----
import io, contextlib
for code, word in ((403, "403"), (0, "network")):
    T.CM.http = lambda m, u, k, b=None, _c=code: (_c, {})
    T.CM.conf = lambda: {"url": "http://x", "read_key": "k", "push_key": "k"}
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = T.main(["list"])
    assert rc != 0 and out.getvalue() == "" and word in err.getvalue() and len(err.getvalue().strip().splitlines()) == 1, (code, rc, out.getvalue(), err.getvalue())
# ---- #2469: the merge-OK cards come as ONE batched list at fixed Israel hours (the gate itself is untouched) ----
import datetime as _dt
qtxt = lambda n, t: f"אישור מיזוג: PR #{n} - {t}. סקירת הקוד: PASS. 1) מאשר מיזוג 2) לא עכשיו\nhttps://github.com/o/r/pull/{n}\nmerge-ok PR #{n} head {'a' * 40}"
cards = T.merge_ok_cards([{"text": qtxt(7, "Fix the menu"), "at": 1}, {"text": "other question"}, {"text": qtxt(9, "New map")}])
assert [(c["pr"], c["title"]) for c in cards] == [(7, "Fix the menu"), (9, "New map")], cards
assert [c["pr"] for c in T.merge_ok_cards([{"text": qtxt(5, "Old card").replace("סקירת הקוד", "בדיקה עצמאית")}])] == [5], "#3500: a card posted with the old wording is still listed"
lt = T.merge_ok_list_text(cards)
assert "PR #7" in lt and "Fix the menu" in lt and "PR #9" in lt and lt.count("\n") == 2, lt        # every card names its PR, one line each
assert T.merge_ok_list_text([]) == ""
hrs = T.merge_ok_slots({"merge_ok_slots": "9,13,18"})
assert hrs == [9, 13, 18] and T.merge_ok_slots({}) == list(T.MERGE_OK_SLOTS)
mk = lambda h: _dt.datetime(2026, 12, 6, h, 5)
assert T.merge_ok_due(mk(8), [9, 13], "") is None                         # before the first slot
assert T.merge_ok_due(mk(9), [9, 13], "") == "2026-12-06T09"
assert T.merge_ok_due(mk(10), [9, 13], "2026-12-06T09") is None            # this slot was already sent
assert T.merge_ok_due(mk(14), [9, 13], "2026-12-06T09") == "2026-12-06T13"
# tick: one list at the slot, none a second time, none when no card is open
T.merge_ok_cards_now = lambda: [{"pr": 7, "title": "Fix the menu"}]
sent2 = []; st_slot = T.merge_ok_batch(1_800_000_000, sent2.append, {})
assert len(sent2) == 1 and "PR #7" in sent2[0], sent2
# ---- #2628: D1 quota: the console todos list is read at most once a minute, the seed reads once (not once per entry) ----
CM.http = fk.http; fk.rows.clear(); T._save({}); fk.log = []
T.tick(now=NOW, send=lambda m: None, ctx=ctx(), c=C); n_first = len([u for u in fk.log if "/todos" in u])
fk.log = []
for dt in (1, 7, 30, 59): T.tick(now=NOW + dt, send=lambda m: None, ctx=ctx(), c=C)
assert not fk.log, ("a tick inside 60 s read the console", fk.log)
T.tick(now=NOW + 60, send=lambda m: None, ctx=ctx(), c=C)
assert [u for u in fk.log if "/todos" in u] == ["GET https://x.test/api/console/todos?state=open"], fk.log   # seed is hourly: only the open read
fk.log = []; T.seed(C, x)
assert len([u for u in fk.log if "/todos" in u]) == 1, ("seed must read the list once, not per entry", fk.log)
assert T.POLL_MIN_S >= 60
# the SQL: both reads are bounded (read from the worker source)
js = (Path(T.__file__).resolve().parents[1] / "console" / "console_part.js").read_text(encoding="utf-8")
assert "'FROM questions INDEXED BY idx_questions_answered WHERE answered_at>?'" in js and "env.DB.prepare(conTodoSince(" in js, "conQuestions reads every row"   # #4989 indexed branches
assert "st==='all'?conTodoSince(cols,400)" in js and "WHERE done_at>? AND status<>'open'" in js, "state=all is not bounded"
print("ok")
# #2634: app-key-present = the file named by github_app_key is a PEM private key (fake value)
import ghauth as _GA
_ak = Path(tempfile.mkdtemp(prefix="ak-")) / "app.pem"; _cf0 = _GA._cfg
_GA._cfg = lambda: {"github_app_id": 1, "github_app_installation_id": 2, "github_app_key": str(_ak)}
assert T.run_check("app-key-present", "o/a", ctx()) is False, "no file: missing"
_ak.write_text("junk"); assert T.run_check("app-key-present", "o/a", ctx()) is False, "not a key"
_ak.write_text("-----BEGIN RSA PRIVATE KEY-----\nFAKE\n"); assert T.run_check("app-key-present", "o/a", ctx()) is True
_GA._cfg = lambda: {}; assert T.run_check("app-key-present", "o/a", ctx()) is False, "App not configured"
_GA._cfg = _cf0
# #3453: an open script card whose [label] no longer matches the registry is corrected, same key, one card
_sd = Path(tempfile.mkdtemp(prefix="sd-"))
(_sd / "registry.json").write_text(json.dumps({"scripts": [{"id": "x", "file": "x.py", "kind": "owner-only", "reason": "settings"}]}), encoding="utf-8")
(_sd / "x.py").write_text("print(1)\n", encoding="utf-8")
_card = {"key": "p:o/a:x", "status": "open", "check": "script:x.py", "title_he": "Run x [auto-run if approved]"}
_new = T.relabel_title(_card, _sd)
assert _new.startswith("Run x [needs you") and "owner-only in the registry (settings)" in _new and "auto-run" not in _new, _new
assert T.relabel_title(dict(_card, check="script-done:x.py"), _sd) == _new
assert T.relabel_title(dict(_card, check="script:none.py"), _sd) == _card["title_he"], "unknown script: unchanged"
assert T.relabel_title(dict(_card, title_he=_new), _sd) == _new, "idempotent"
_pushed = []; _p0 = T.push; T.push = lambda c, it: _pushed.append(it) or True
_items = [dict(_card)]
assert T.relabel(None, _items, _sd) == 1 and _pushed[0]["key"] == _card["key"] and _pushed[0]["title_he"] == _new and len(_pushed) == 1
assert T.relabel(None, _items, _sd) == 0 and len(_pushed) == 1, "second pass pushes nothing"
T.push = _p0
print("ok relabel")

# #3538: the automatic closes (retired, credit_review) are words the console rule accepts; the fake enforces the same rule as console_part.js
for _w in ("retired", "credit_review", "check"):
    fk.rows["k3538"] = {"key": "k3538", "status": "open"}
    assert T.close(C, {"key": "k3538"}, _w) is True and fk.rows["k3538"]["done_by"] == _w, _w
assert T.DONE_BY == ("check", "owner", "agent", "retired", "credit_review")
print("ok 3538 done_by")

# #3538 point 2: confirmed (pages-secret needs the Cloudflare token); an unreadable check alarms once after 24 h, naming card and reason
_os = {}; _it = {"key": "k-blind", "check": "pages-secret:X"}; _n0 = len(T._FAILS)
os.environ.pop("CLOUDFLARE_API_TOKEN", None)
T.blind_note(_os, _it, 1000); assert len(T._FAILS) == _n0, "not yet"
T.blind_note(_os, _it, 1000 + T.BLIND_S); assert len(T._FAILS) == _n0 + 1 and "k-blind" in T._FAILS[-1] and "Cloudflare" in T._FAILS[-1], T._FAILS[-1]
T.blind_note(_os, _it, 1000 + 2 * T.BLIND_S); assert len(T._FAILS) == _n0 + 1, "one alarm only"
assert T.blind_note({}, _it, 5) is False
# the tick itself: a pages-secret card unreadable past 24 h -> tick() True and fail_reason() names the card (the watchdog alarms on True)
fk.rows.clear(); T._save({}); T.push(C, _B("infra", "o/i", 3538, "blind", "s", "pages-secret:X")); _bk = list(fk.rows)[0]
_cfx = lambda p: (1, None)
assert T.tick(now=NOW, send=lambda m: None, ctx=T.Ctx(gh=lambda p: (1, None), cf=_cfx, now=NOW, cfg={}), c=C) is not True
assert T.tick(now=NOW + T.BLIND_S + 60, send=lambda m: None, ctx=T.Ctx(gh=lambda p: (1, None), cf=_cfx, now=NOW + T.BLIND_S + 60, cfg={}), c=C) is True and _bk in T.fail_reason(), T.fail_reason()
fk.rows.clear(); T._save({})
print("ok 3538 blind")

# #4724: the watchdog's todo_tick was abandoned at its limit: every card's check read the same GitHub path again. One loop = one read per path.
_calls = []
def _count_gh(p): _calls.append(p); return 0, {"ok": 1}
_cx = T.Ctx(gh=_count_gh, cf=lambda p: (1, None), now=NOW, cfg={})
from concurrent.futures import ThreadPoolExecutor as _TPE
with _TPE(max_workers=8) as _ex: list(_ex.map(lambda i: _cx.gh("repos/o/a/actions/permissions"), range(12)))
_cx.gh("repos/o/b"); _cx.gh("repos/o/b")
assert sorted(_calls) == ["repos/o/a/actions/permissions", "repos/o/b"], f"todo_tick reads per card instead of once per loop: {_calls}"
print("ok #4724 one gh read per path per loop")

# #4724 (live, 19 Dec): the slow todo_tick passes were the SEED passes (49-72 gh calls; other passes 0-2): every new seed entry ran its
# GitHub done check one after the other in the step's own thread. One seed run checks at most SEED_CHECKS_PER_RUN entries; the rest wait.
_sv, _pv = T.SEED, T.projects
T.SEED = Path(tempfile.mkdtemp(prefix="seed4724-")) / "s.json"
T.SEED.write_text(json.dumps([{"project": "infra", "slug": f"s{i}", "title_he": f"צעד {i}", "steps_he": ["x"], "check": f"variable:V{i}=1"} for i in range(20)]), encoding="utf-8")
T.projects = lambda cfg=None, reg=None: {"infra": ["o/i"]}
fk.rows.clear(); T._save({}); _calls.clear()
_n1 = T.seed(C, T.Ctx(gh=_count_gh, cf=lambda p: (1, None), now=NOW, cfg={}))
assert len(_calls) <= T.SEED_CHECKS_PER_RUN < 20, f"one seed run read GitHub per entry ({len(_calls)} reads for 20 new entries)"
assert _n1["deferred"] == 20 - T.SEED_CHECKS_PER_RUN and _n1["failed"] == 0, _n1
for _ in range(5): T.seed(C, T.Ctx(gh=_count_gh, cf=lambda p: (1, None), now=NOW, cfg={}))
assert len(fk.rows) == 20, "the deferred entries arrive on the next seed runs"
# a seed that dies mid-way (the watchdog abandons the step) must not start again on the very next pass: that was the 'abandoned 3 runs in a row'
fk.rows.clear(); T._save({}); _runs = []
_seed0 = T.seed
def _dies(c, ctx, cfg=None): _runs.append(1); raise TimeoutError("abandoned")
T.seed = _dies
T.tick(now=NOW, send=lambda m: None, ctx=ctx(), c=C)
T.tick(now=NOW + 61, send=lambda m: None, ctx=ctx(), c=C)
assert len(_runs) == 1, f"the seed ran again on the next pass after it failed ({len(_runs)} runs)"
T.tick(now=NOW + T.SEED_RETRY_S + 1, send=lambda m: None, ctx=ctx(), c=C)
assert len(_runs) == 2, "a failed seed is tried again after SEED_RETRY_S"
# deferred entries: the next seed comes after SEED_RETRY_S (not an hour), and a deferral is not a failure
def _defers(c, ctx, cfg=None): _runs.append(1); return {"added": 0, "done": 0, "exists": 0, "failed": 0, "held": 0, "deferred": 3}
T.seed = _defers; T._save({}); _runs.clear()
assert T.tick(now=NOW, send=lambda m: None, ctx=ctx(), c=C) is not True
T.tick(now=NOW + T.SEED_RETRY_S + 1, send=lambda m: None, ctx=ctx(), c=C)
assert len(_runs) == 2, "deferred seed entries wait SEED_RETRY_S, not an hour"
T.seed = _seed0; T.SEED, T.projects = _sv, _pv; fk.rows.clear(); T._save({})
print("ok #4724 seed reads capped per run, an abandoned seed waits")

# ---- #4431: every built-in to-do entry passes the SERVER rules (console_part.js todo), so the seed never gets an HTTP 400 ----
def _server_rules():
    """The rules of POST /api/console/todo, read out of console_part.js itself (so a test can never drift from the deployed rule)."""
    js = (Path(T.__file__).resolve().parents[1] / "console" / "console_part.js").read_text(encoding="utf-8")
    ck = re.search(r"const conCheck=x=>[^\n]*?/(\^.*?\$)/\.test\(x\)", js); key = re.search(r"const conKey=x=>conStr\(x,(\d+)\)&&/(\^.*?\$)/\.test\(x\)", js)
    assert ck and key, "the check or key rule moved in console_part.js: update this reader"
    ck_re, key_re, key_n = re.compile(ck.group(1)), re.compile(key.group(2)), int(key.group(1))
    def why(o):
        s = lambda x, n: isinstance(x, str) and 0 < len(x.encode("utf-16-le")) // 2 <= n
        if not (s(o.get("key"), key_n) and key_re.search(o["key"])): return "key"
        if not s(o.get("project"), 60): return "project"
        if not (s(o.get("repo"), 100) and re.fullmatch(r"[\w.-]+/[\w.-]+", o["repo"])): return "repo"
        if not s(o.get("title_he"), 300): return "title"
        if o.get("kind") not in ("question", "step", "merge-ok", "notice"): return "kind"
        st = o.get("steps_he") or []
        if len(st) > 3 or not all(s(x, 200) for x in st): return "steps (at most 3, each 1-200 characters)"
        if o.get("check") is not None and not ck_re.search(o["check"]): return "check " + repr(o["check"])
        return ""
    return why
_srv = _server_rules()
_rules_probe = {"key": "a:b:c", "project": "p", "repo": "o/r", "kind": "step", "title_he": "t", "steps_he": ["a"], "check": "secret:X"}
assert _srv(_rules_probe) == "" and _srv(dict(_rules_probe, check="a b")) and _srv(dict(_rules_probe, steps_he=["x" * 201])), "the reader sees the rules"
assert _srv(dict(_rules_probe, check="main-has:tools/x.py=Already")) == "" and _srv(dict(_rules_probe, check="main-has:CLAUDE.md=#3295")) == "", "the check rule lets a main-has path, = and # through"
assert _srv(dict(_rules_probe, check="x;rm")) and _srv(dict(_rules_probe, check="x y")) and _srv(dict(_rules_probe, check="x\ny")) and _srv(dict(_rules_probe, check="`x`")) and _srv(dict(_rules_probe, check="$(x)")) and _srv(dict(_rules_probe, check='a"b')), "the check rule stays a strict allow-list"
assert _srv(dict(_rules_probe, check="x" * 81)), "the check stays at most 80 characters"
_sd4431 = json.loads(REAL_SEED.read_text(encoding="utf-8")); _bad = []
for _s in _sd4431:
    _built = T.seed_item(_s, "o/r"); _w = _srv(_built)
    if _w: _bad.append(f"{_s['slug']}: {_w}")
assert not _bad, "built-in to-do entries the console refuses (HTTP 400):\n" + "\n".join(_bad)
assert all(T.seed_item(_s, "o/r").get("no_check_why") for _s in _sd4431 if T.no_check(_s.get("check"))), "a `none:<reason>` entry sends the check `none` and the reason apart"
print("ok 4431 every built-in entry passes the server rules")

# the console that REFUSES what the real one refuses: a seed never stays 'failed' by a rule, and an item that is done or held opens NO card
class Strict(Fake):
    def http(s, method, url, key, body=None):
        if url.endswith("/api/console/todo") and body is not None and _srv(body): s.refused = getattr(s, "refused", []) + [(body.get("key"), _srv(body))]; return 400, {}
        return Fake.http(s, method, url, key, body)
_sk = Strict(); CM.http = _sk.http; T.SEED = REAL_SEED; T._save({}); _sk.refused = []
T.projects = lambda cfg=None, reg=None: {"infra": ["o/i"], "game": ["o/g"], "data": ["o/d"]}
_paths = {"CLAUDE.md": "approver.py #3295 #3290 #3972", "tools/owner_scripts/1831_slack_bridge_setup.py": "Already done"}
def _gh4431(p):
    m = re.match(r"repos/o/\w+/contents/(.+)\?ref=main", p)
    if m: return (0, {"content": base64.b64encode(_paths.get(m.group(1), "").encode()).decode()})
    return (1, None)
_c4431 = T.Ctx(gh=_gh4431, cf=lambda p: (1, None), now=NOW, cfg={})
_r = seed_all(C, _c4431)
assert not _sk.refused and _r["failed"] == 0, ("the console refused built-in entries", _sk.refused, _r)
for _slug in ("slack-bridge-setup",):
    _row = next(r for k, r in _sk.rows.items() if k.endswith(":" + _slug) or k.split(":")[-1].startswith(_slug)) if any(k.split(":")[-1].startswith(_slug) for k in _sk.rows) else None
    assert _row is not None and _row["status"] == "done", (_slug, "an item that is already done must be recorded done, never an open card", _row and _row["status"])
T.SEED = Path(tempfile.mkdtemp(prefix="seedheld-")) / "s.json"; T.SEED.write_text(json.dumps([{"project": "infra", "slug": "held-one", "title_he": "מוחזק", "steps_he": ["tools/owner_run.py --only 3290"], "check": "none:test", "keep": "settings"}]), encoding="utf-8")
assert T.seed(C, _c4431)["held"] == 1 and not any(k.endswith(":held-one") for k in _sk.rows), "an item whose owner script is held (registry status blocked) shows no card"
print("ok 4431 done and held items open no card")

# a failed seed is not 'recovered' by the next ordinary tick, and it is tried again in minutes, not in an hour
_sk2 = Fake(); CM.http = _sk2.http; _sk2.rows.clear(); T._save({}); T.SEED = Path(tempfile.mkdtemp(prefix="seed4431-")) / "s.json"; T.SEED.write_text(json.dumps([{"project": "nosuchproject", "slug": "bad-one", "title_he": "x", "steps_he": ["a"], "check": "none:test"}]), encoding="utf-8")
assert T.tick(now=NOW, send=lambda m: None, ctx=ctx(), c=C) is True, "the failed seed fails the tick"
_t2 = T.tick(now=NOW + 120, send=lambda m: None, ctx=ctx(), c=C)
assert _t2 is True and "seed" in T.fail_reason(), ("the next tick (the seed still failing) must not report recovered", _t2, T.fail_reason())
T.SEED.write_text("[]", encoding="utf-8")
assert T.tick(now=NOW + 3 * T.SEED_RETRY_S, send=lambda m: None, ctx=ctx(), c=C) is not True, "the retried seed succeeds: only then the tick is good again"
assert T.tick(now=NOW + 3 * T.SEED_RETRY_S + 120, send=lambda m: None, ctx=ctx(), c=C) is not True and T.fail_reason() == ""
T.SEED = REAL_SEED; T._save({})
print("ok 4431 a failed seed is not reported as recovered")

# ---- #4570: with more than CHECKS_PER_TICK open cards a blind card keeps its 'since' time while it waits its turn in the rotation, so the 24 h alarm fires ----
_sd = T.SEED; T.SEED = Path(tempfile.mkdtemp(prefix="seed4570-")) / "s.json"; T.SEED.write_text("[]", encoding="utf-8")
fk.rows.clear(); T._save({}); CM.http = fk.http
for _i in range(T.CHECKS_PER_TICK + 1): T.push(C, _B("infra", "o/i", 4570, f"סוד {_i}", "x", f"secret:S{_i}", "step", f"s4570-{_i}"))     # 9 cards whose check answers False (the secret is not there)
T.push(C, _B("infra", "o/i", 4570, "לא קריא", "x", "variable:BLIND=1", "step", "zblind-4570")); _blind_key = T.make_key("infra", "o/i", "zblind-4570")   # the 10th answers 'could not tell' from the first tick
_gh4570 = lambda p: (0, {"secrets": []}) if p.endswith("/actions/secrets?per_page=100") else (1, None)
_alarms, _kept = [], []
for _i in range(27):                                                    # hourly for 26 h: the rotation leaves the blind card out of the batch about every 5th tick
    _now = NOW + _i * 3600; T._FAILS.clear()
    T.tick(now=_now, send=lambda m: None, ctx=T.Ctx(gh=_gh4570, cf=lambda p: (1, None), now=_now, cfg={}), c=C)
    _alarms += [f for f in T._FAILS if "check unreadable >24h" in f and _blind_key in f]
    _kept.append(_blind_key in (T._st().get("blind") or {}))
assert len(_alarms) == 1, ("exactly ONE 24 h alarm naming the card", _alarms)                                     # points 3, 4 (no second alarm after it, though the card is out of the batch on some ticks)
assert True in _kept and all(_kept[_kept.index(True):]), "from its first check on, the blind card is remembered on every tick, also when it is not in the checked batch"          # points 1, 2
assert (T._st()["blind"][_blind_key].get("alarmed")), "the alarmed flag stays"
# point 2: forgotten when it is checked and answers, or when its card is no longer open
_stt = {"blind": {"gone": {"since": 1}, "kept-out": {"since": 2}, "answered": {"since": 3}}}
T.CHECKS_PER_TICK, _cp = 1, T.CHECKS_PER_TICK
fk.rows.clear()
for _k in ("answered", "kept-out"): fk.rows[_k] = {"key": _k, "project": "infra", "repo": "o/i", "kind": "step", "title_he": _k, "steps_he": ["x"], "check": "secret:S0", "status": "open", "created_at": NOW * 1000}
T._save(_stt); T._FAILS.clear()
T.tick(now=NOW + 99 * 3600, send=lambda m: None, ctx=T.Ctx(gh=_gh4570, cf=lambda p: (1, None), now=NOW + 99 * 3600, cfg={}), c=C)
_b = T._st().get("blind") or {}
assert "gone" not in _b and "answered" not in _b and "kept-out" in _b, ("forgotten only when answered or no longer open", _b)
T.CHECKS_PER_TICK = _cp; T.SEED = _sd; fk.rows.clear(); T._save({})
print("ok 4570 blind card keeps its time beyond the batch")

# ---- #4562 (follow-up of #3538): CLI close, dry run, the console's own Pages project, 403 reads, seed into an empty list ----
import io, contextlib
def _cli(argv):
    out, err = io.StringIO(), io.StringIO(); _c0 = CM.conf; CM.conf = lambda: C
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: rc = T.main(argv)
            except SystemExit as e: rc = e.code
    finally: CM.conf = _c0
    return rc, out.getvalue(), err.getvalue()
def _row4562(key, check="secret:S0", status="open"): return {"key": key, "project": key.split(":")[0], "repo": "o/i", "kind": "step", "title_he": key, "steps_he": ["x"], "check": check, "status": status, "created_at": NOW * 1000}
CM.http = fk.http; T.SEED = Path(tempfile.mkdtemp(prefix="seed4562-")) / "s.json"; T.SEED.write_text("[]", encoding="utf-8")

# 1. CLI `close <key> --status done|dropped --evidence <text>`
fk.rows.clear(); T._save({})
for _k in ("infra:o.i:close-me", "infra:o.i:and-me", "a:o.i:same", "b:o.i:same"): fk.rows[_k] = _row4562(_k)
_snap = lambda: {k: dict(r) for k, r in fk.rows.items()}
rc, o, e = _cli(["close", "close-me", "--status", "done", "--evidence", "PR merged, seen live"])
assert rc == 0 and fk.rows["infra:o.i:close-me"]["status"] == "done" and fk.rows["infra:o.i:close-me"]["done_by"] == "agent", (rc, o, e)
rc, o, e = _cli(["close", "infra:o.i:and-me", "--status", "dropped", "--evidence", "not needed any more"])
assert rc == 0 and fk.rows["infra:o.i:and-me"]["status"] == "dropped" and fk.rows["infra:o.i:and-me"]["done_by"] == "agent", (rc, o, e)
for _argv, _why in ((["close", "no-such", "--status", "done", "--evidence", "x"], "unknown key"), (["close", "same", "--status", "done", "--evidence", "x"], "a short key naming two cards"),
                    (["close", "a:o.i:same", "--status", "done"], "no evidence"), (["close", "a:o.i:same", "--status", "done", "--evidence", "  "], "empty evidence"),
                    (["close", "a:o.i:same", "--status", "maybe", "--evidence", "x"], "another status"), (["close", "a:o.i:same", "--evidence", "x"], "no status")):
    _b4 = _snap(); rc, o, e = _cli(_argv)
    assert rc in (1, 2) and _snap() == _b4 and (o + e).strip(), (_why, rc, o, e)
_h = CM.http; CM.http = lambda m, u, k, b=None: (503, {}); _b4 = _snap()
rc, o, e = _cli(["close", "a:o.i:same", "--status", "done", "--evidence", "x"]); CM.http = _h
assert rc == 1 and _snap() == _b4 and "console" in (o + e).lower() or "read" in (o + e).lower(), ("console unreadable", rc, o, e)

# 2. dry run: `check` prints every open card with true / false / could not tell and sends nothing
fk.rows.clear()
fk.rows["infra:o.i:yes"] = _row4562("infra:o.i:yes", "secret:HAVE"); fk.rows["infra:o.i:no"] = _row4562("infra:o.i:no", "secret:MISSING"); fk.rows["infra:o.i:blind"] = _row4562("infra:o.i:blind", "variable:V=1")
fk.rows["infra:o.i:closed"] = _row4562("infra:o.i:closed", "secret:HAVE", "done")
_g = lambda p: (0, {"secrets": [{"name": "HAVE"}]}) if p.endswith("/actions/secrets?per_page=100") else (1, None)
_Ctx0, _push0, _close0 = T.Ctx, T.push, T.close
def _boom(*a, **k): raise AssertionError("the dry run must send nothing")
T.Ctx = lambda *a, **k: _Ctx0(gh=_g, cf=lambda p: (1, None), now=NOW, cfg={}); T.push = T.close = _boom
rc, o, e = _cli(["check"]); T.Ctx, T.push, T.close = _Ctx0, _push0, _close0
_lines = [l for l in o.splitlines() if l.strip()]
assert rc == 0 and len(_lines) == 3, ("one line per open card", rc, o, e)
_by = {l.split()[0]: l for l in _lines}
assert " true" in _by["infra:o.i:yes"] and " false" in _by["infra:o.i:no"] and "could not tell" in _by["infra:o.i:blind"] and not any("closed" in l for l in _lines), _by

# 3. `pages-secret` asks the console's OWN Pages project (sw-factory) unless config says another; `pages-secret:<project>/<NAME>` names another project's secret
_asked = []
def _cfa(p): _asked.append(p); return 0, {"result": {"deployment_configs": {"production": {"env_vars": {"K": {}}}}}}
_c3 = lambda cfg: T.Ctx(gh=lambda p: (1, None), cf=_cfa, now=NOW, cfg=cfg)
assert T.run_check("pages-secret:K", "o/a", _c3({})) is True and _asked == ["pages/projects/sw-factory"], _asked
_asked.clear(); T.run_check("pages-secret:K", "o/a", _c3({"pages_project": "pg"})); assert _asked == ["pages/projects/pg"], _asked
_asked.clear(); assert T.run_check("pages-secret:oren-game/K", "o/a", _c3({})) is True and _asked == ["pages/projects/oren-game"], _asked
_sd4562 = json.loads(REAL_SEED.read_text(encoding="utf-8")); _by_slug = {s["slug"]: s for s in _sd4562}
assert _by_slug["log-read-key"]["check"] == "pages-secret:oren-game/LOG_READ_KEY" and _by_slug["dot-read-key"]["check"] == "pages-secret:oren-game/DOT_READ_KEY", "the game site's own secrets say so"
_console_cards = [s for s in _sd4562 if re.match(r"pages-secret:(?:[\w.-]+/)?CONSOLE_", s.get("check") or "") or "VAPID" in (s.get("skip_if") or "")]
assert len(_console_cards) >= 2, "the console secret cards"      # #5709: the two mail-code cards are gone
_named = [s["slug"] for s in _console_cards if "oren-game" in json.dumps(s, ensure_ascii=False)]
assert not _named, ("a console-secret card names the old project (oren-game)", _named)
import owner_run as _OR
_reg = {e["id"]: e for e in _OR.load_registry()}
_olds = [f.name for f in (Path(T.__file__).resolve().parents[1] / "owner_scripts").glob("*console*.py") if "oren-game" in f.read_text(encoding="utf-8") and _reg.get(f.name.split("_")[0], {}).get("status") not in ("retired", "done")]
assert not _olds, ("an active console owner script names oren-game", _olds)

# 4. a 403 read says so: the result is 'could not tell' (never false, never done), the reason names it in the dry run line and in the 24 h alarm
_403 = lambda p: (1, {"message": "Resource not accessible by personal access token", "status": "403"})
_x403 = T.Ctx(gh=_403, cf=lambda p: (1, None), now=NOW, cfg={})
for _chk in ("secret:HAVE", "variable:V=1", "branch-rule", "interaction-limit"):
    _it = {"key": "k-" + _chk.split(":")[0], "repo": "o/i", "check": _chk}
    assert T.run_item(_it, _x403) is None, (_chk, "a 403 is 'could not tell', never false or done")
    assert "HTTP 403" in T.blind_reason(_chk, "o/i") and "owner login" in T.blind_reason(_chk, "o/i"), (_chk, T.blind_reason(_chk, "o/i"))
    _n = len(T._FAILS); _st4 = {}; T.blind_note(_st4, _it, 1000); T.blind_note(_st4, _it, 1000 + T.BLIND_S)
    assert len(T._FAILS) == _n + 1 and "HTTP 403" in T._FAILS[-1] and _it["key"] in T._FAILS[-1], (_chk, T._FAILS[-1:])
fk.rows.clear(); fk.rows["infra:o.i:forbidden"] = _row4562("infra:o.i:forbidden", "secret:HAVE"); T.Ctx = lambda *a, **k: _x403
rc, o, e = _cli(["check"]); T.Ctx = _Ctx0
assert rc == 0 and "could not tell" in o and "HTTP 403" in o, ("dry run line names the 403", o)
assert T.blind_reason("secret:HAVE", "o/i") != T.blind_reason("secret:OTHER", "o/zz"), "the reason belongs to the card it was read for"

# 5. a seed into an EMPTY console list does not reopen a card the console had as done or dropped
T.SEED = Path(tempfile.mkdtemp(prefix="seed4562b-")) / "s.json"
T.SEED.write_text(json.dumps([{"project": "infra", "slug": "done-one", "title_he": "נסגר", "steps_he": ["a"], "check": "none:test"}, {"project": "infra", "slug": "new-one", "title_he": "חדש", "steps_he": ["a"], "check": "none:test"},
                              {"project": "infra", "slug": "dropped-one", "title_he": "נזנח", "steps_he": ["a"], "check": "none:test"}]), encoding="utf-8")
T.projects = lambda cfg=None, reg=None: {"infra": ["o/i"]}
fk.rows.clear(); T._save({}); _x = T.Ctx(gh=lambda p: (1, None), cf=lambda p: (1, None), now=NOW, cfg={})
T.seed(C, _x); _kd, _kn, _kx = (T.make_key("infra", "o/i", s) for s in ("done-one", "new-one", "dropped-one"))
fk.rows[_kd]["status"] = "done"; fk.rows[_kx]["status"] = "dropped"
assert T.seed(C, _x) == {"added": 0, "done": 0, "exists": 3, "failed": 0, "held": 0, "deferred": 0}, "the seed is idempotent"      # the full read sees the closed cards: the record knows them
fk.rows.clear()                                                         # the console list is EMPTY now (a new or wiped database); the record of closed cards is on the PC
_pushed5 = []; _pp5 = T.push; T.push = lambda c, it: _pushed5.append((it["key"], it.get("status", "open"))) or _pp5(c, it)
_r5 = T.seed(C, _x); T.push = _pp5
assert not any(k in (_kd, _kx) for k, _ in _pushed5), ("a closed card was pushed into the empty list", _pushed5)
assert [k for k, s in _pushed5 if s == "open"] == [_kn] and _r5["failed"] == 0, _pushed5                                 # the card the console never had closed still opens
assert _kd not in fk.rows and _kx not in fk.rows and fk.rows[_kn]["status"] == "open", fk.rows
assert T.seed(C, _x) == {"added": 0, "done": 0, "exists": 3, "failed": 0, "held": 0, "deferred": 0}, "a second seed adds nothing"
_n5 = len(fk.rows); T.seed(C, _x); assert len(fk.rows) == _n5 == 1
T.projects = _proj; T.SEED = REAL_SEED; fk.rows.clear(); T._save({})
print("ok 4562 follow-up (close, dry run, pages project, 403, empty-list seed)")

# #4019: the Dot cards use the ONE paste-ready absolute command of owner_run.one_command (any folder), and no step says the dry run prints ON
import owner_run as _OR
_cmd = "להדביק ב-PowerShell וללחוץ Enter: " + _OR.one_command("3321_dot_powers.py")
for _s in ("dot-do-on", "dot-powers-on"):
    assert _seed[_s]["steps_he"][0] == "ONE_COMMAND:3321" and T.expand_steps(_seed[_s]["steps_he"])[0] == _cmd, (_s, _seed[_s]["steps_he"][0])
    assert not any("מדפיס ON" in x for x in _seed[_s]["steps_he"]), _s
    assert len(_seed[_s]["steps_he"]) <= 3

# ---- #3897: with more than CHECKS_PER_TICK open cards, a card the owner just tapped 'done' is checked in the next pass (not after the rotation) ----
_sd = T.SEED; T.SEED = Path(tempfile.mkdtemp(prefix="seed3897-")) / "s.json"; T.SEED.write_text("[]", encoding="utf-8")
fk.rows.clear(); CM.http = fk.http
for _i in range(T.CHECKS_PER_TICK + 3): T.push(C, _B("infra", "o/i", 3897, f"סוד {_i}", "x", f"secret:S{_i}", "step", f"s3897-{_i:02d}"))
_keys = sorted(fk.rows); _tapped = _keys[-1]
T._save({"chk_at": {k: (NOW - 10 if k == _tapped else 0) for k in _keys}})     # the tapped card was checked last pass, every other card never: by age alone it would wait
fk.rows[_tapped]["tap_at"] = (NOW - 5) * 1000                                    # tapped after its last check
_seen = []; _ri = T.run_item; T.run_item = lambda it, ctx: _seen.append(it["key"]) or False
try: T.tick(now=NOW, send=lambda m: None, ctx=ctx(), c=C)
finally: T.run_item = _ri
assert _tapped in _seen and len(_seen) == T.CHECKS_PER_TICK, ("the just-tapped card is in this pass's batch", _seen)
_seen.clear(); T.run_item = lambda it, ctx: _seen.append(it["key"]) or False      # answered (still missing): an old tap no longer jumps the queue, the rotation goes on
try: T.tick(now=NOW + 60, send=lambda m: None, ctx=ctx(), c=C)
finally: T.run_item = _ri
assert _tapped not in _seen and len(_seen) == T.CHECKS_PER_TICK, ("an answered tap waits its turn", _seen)
T.SEED = _sd; fk.rows.clear(); T._save({})
print("ok 3897 a just-tapped card is checked first")

# ---- #6679: an item over the console's size limits is never refused (HTTP 400) and never dropped; a refusal names the card and the reason ----
_logs, _log0 = [], CM.log
CM.log = _logs.append
_sk6 = Strict(); CM.http = _sk6.http; _sk6.refused = []
# the real value of the failure: the OWNER-ACTION line of a merged PR (206 characters), which is the card's title and first step
_real = ("after the merge, run the setup once more so the server's timers take the new version. Paste in PowerShell: "
         "ssh -t -o User=root factory python3 -B ~factory/factory/a/tools/move/data_user.py --factory factory")
assert len(_real) == 206
_i6 = _B("infra", "o/i", 5980, _real, [_real], "", "step", "s6679-real")
assert T.push(C, _i6) is True and not _sk6.refused, _sk6.refused
_st6 = _sk6.rows[_i6["key"]]["steps_he"]
assert " ".join(_st6) == _real, ("no word is lost", _st6)
assert any("ssh -t -o User=root factory python3 -B ~factory/factory/a/tools/move/data_user.py --factory factory" in x for x in _st6), ("the command stays whole in one step", _st6)
# the same item built twice is the same (a re-scan is not a change): add() does not push it again
assert _B("infra", "o/i", 5980, _real, list(_i6["steps_he"]), "", "step", "s6679-real")["steps_he"] == _i6["steps_he"]
# a text that cannot be split into 3 steps is cut and SAYS so, with the issue that holds the full text; the cut is logged with the card
_logs.clear()
_i7 = _B("infra", "o/i", 5980, "ת" * 400, ["a" * 450, "b", "c"], "", "step", "s6679-long")
assert T.push(C, _i7) is True and not _sk6.refused, _sk6.refused
_r7 = _sk6.rows[_i7["key"]]
assert len(_r7["title_he"]) <= 300 and len(_r7["steps_he"]) == 3 and _r7["steps_he"][0].endswith("#5980)") and "קוצר" in _r7["steps_he"][0] and _r7["steps_he"][1:] == ["b", "c"], _r7
assert any(_i7["key"] in l and "cut" in l for l in _logs), ("a cut is never silent", _logs)
# an item handed to push unbuilt (relabel, 'missing') is fitted too
assert T.push(C, dict(_i6, key="infra:o.i:s6679-raw", steps_he=[_real])) is True and not _sk6.refused, _sk6.refused
# the limits are the console's own: exactly at a limit passes untouched
assert T.fit(dict(_i6, title_he="t" * 300, steps_he=["x" * 200] * 3))["steps_he"] == ["x" * 200] * 3
assert not _srv(dict(_i6, title_he="t" * 300, steps_he=["x" * 200] * 3)) and _srv(dict(_i6, title_he="t" * 301)) and T.STEP_MAX == 200 and T.TITLE_MAX == 300 and T.STEPS_MAX == 3
# a refusal for another reason: the log line has the card, the console's answer and the broken rule
CM.http = lambda m, u, k, body=None: (400, {"error": "bad request"})
_logs.clear(); T._FAILS.clear()
assert T.push(C, dict(_i6, check="a b")) is False
assert any("save todo: HTTP 400" in l and _i6["key"] in l and "bad request" in l and "check" in l for l in _logs), _logs
assert T.fail_reason() == "save todo: HTTP 400"
CM.log = _log0; CM.http = fk.http; T._FAILS.clear()
print("ok 6679 long cards fit the console, a refusal is named")

# ---- #6695: card updates, console lengths and retirement notices ----
import unittest
from unittest.mock import patch


class OwnerTodoRegressions(unittest.TestCase):
    def setUp(self):
        self.console = Strict()
        self.use(patch.object(CM, "http", self.console.http))
        state_dir = Path(tempfile.mkdtemp(prefix="todo6695-"))
        self.use(patch.object(T, "STATE", state_dir / "state.json"))
        seed = state_dir / "seed.json"
        seed.write_text("[]", encoding="utf-8")
        self.use(patch.object(T, "SEED", seed))

    def use(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def card(self, **fields):
        return dict(_B("p", "o/a", None, "Install the key", ["Paste the key"], "secret:EXAMPLE", keep="secret"), **fields)

    def tick(self, offset=0):
        self.assertFalse(T.tick(now=NOW + offset, send=lambda _: None, ctx=ctx(), c=C))

    def test_rejected_updates_can_be_retried(self):
        card = self.card()
        new = dict(card, steps_he=["Paste the updated key"])
        for key in (card["key"], "p:o.a:prior"):
            with self.subTest(key=key):
                self.console.rows.clear()
                self.assertTrue(T.push(C, dict(card, key=key)))

                def reject_update(method, url, token, body=None):
                    if url.endswith("/api/console/todo"):
                        self.assertEqual(body["key"], key)
                        return 400, {}
                    return self.console.http(method, url, token, body)

                with patch.object(CM, "http", reject_update):
                    self.assertEqual(T.add(C, new, ctx()), "failed")
                self.assertEqual(self.console.rows[key]["steps_he"], card["steps_he"])
                self.assertEqual(T.add(C, new, ctx()), "exists")
                self.assertEqual(list(self.console.rows), [key])
                self.assertEqual(self.console.rows[key]["steps_he"], new["steps_he"])

    def test_console_lengths_and_diagnostics_use_utf16(self):
        card = self.card(title_he="t" * 299 + "😀", steps_he=["x" * 199 + "😀"])
        self.assertIn("title_he 301", T.refused_why(card))
        self.assertIn("steps_he [201]", T.refused_why(card))
        self.assertTrue(T.push(C, card))
        row = self.console.rows[card["key"]]
        self.assertIn("קוצר", row["title_he"])
        self.assertIn("קוצר", row["steps_he"][0])
        boundary = self.card(title_he="t" * 298 + "😀", steps_he=["x" * 198 + "😀"])
        self.assertIs(T.fit(boundary), boundary)

        # The second sentence boundary fits in code points, but exceeds 200 UTF-16 units.
        first = "😀" * 90 + "."
        second = "x" * 20 + "."
        third = "y" * 20
        card = self.card(steps_he=[" ".join((first, second, third))])
        self.assertTrue(T.push(C, card))
        self.assertEqual(self.console.rows[card["key"]]["steps_he"], [first, second + " " + third])

    def test_retirement_notification_retries_after_deferral_and_exception(self):
        import alerts

        card = self.card(title_he="Optional key")
        self.assertTrue(T.push(C, card))
        with patch.object(T, "TELL", T._tell), patch.object(alerts, "raise_alarm", side_effect=["deferred", TimeoutError(), "told"]) as tell:
            self.tick()
            self.assertEqual(self.console.rows[card["key"]]["status"], "dropped")
            self.tick(60)
            self.tick(120)
            self.tick(180)
        self.assertEqual(tell.call_count, 3)
        self.assertEqual(tell.call_args.args[:2], ("OWNER-CARD-RETIRED", card["key"]))
        self.assertIn("Optional key", tell.call_args.args[2])
        self.assertEqual(sum("/todo-done" in call for call in self.console.log), 1)

    def test_retirement_alarm_preserves_a_card_closed_during_send(self):
        retiring = self.card(title_he="Optional key")
        merging = self.card(key="p:o.a:confirm-update", title_he="Confirm the update", check="main-has:marker.txt=done")
        self.assertTrue(T.push(C, retiring))
        self.assertTrue(T.push(C, merging))
        T._save({"merge_steps": [merging]})
        merge_ctx = ctx({"repos/o/a/contents/marker.txt?ref=main": (0, {"content": "ZG9uZQ=="})})
        closed = []

        def send_alarm(key, text):
            closed.append(T.merge_pass(now=NOW, c=C, ctx=merge_ctx))

        # The console returns a snapshot, independent of subsequent closes.
        def http(*args):
            code, data = self.console.http(*args)
            return code, json.loads(json.dumps(data))

        with patch.object(CM, "http", http), patch.object(T, "TELL", send_alarm), patch.object(T, "_round_hour_managed", return_value=24):
            self.tick()

        self.assertEqual(closed, [1])
        self.assertEqual(self.console.rows[merging["key"]]["status"], "done")
        self.assertEqual(T.open_snapshot(NOW), [])
        self.assertIn(merging["key"], T._st()["dropped"])
        self.assertEqual(T._st()["done_lines"], [merging["title_he"]])
        self.assertEqual(T._st()["retired_untold"], {})

    def test_optional_field_in_a_required_step_is_allowed(self):
        card = T.build("p", "o/a", None, "Install the key", ["Name (optional): leave empty"], "secret:EXAMPLE", keep="secret")
        self.assertEqual(T.add(C, card, ctx()), "added")
        self.tick()
        self.assertEqual(self.console.rows[card["key"]]["status"], "open")
        for title, step in (("Optional key", "Paste it"), ("Install the key", "Optional: paste it")):
            with self.subTest(title=title, step=step), self.assertRaises(T.NotOwners):
                T.build("p", "o/a", None, title, [step], "secret:EXAMPLE", keep="secret")

    def test_same_text_backfills_keep_on_open_old_cards(self):
        card = self.card(check="none", no_check_why="Requires owner access")
        legacy = T.make_key(card["project"], card["repo"], T.slugify(card["title_he"]))
        for key in (card["key"], legacy, "p:o.a:prior"):
            with self.subTest(key=key):
                self.console.rows.clear()
                old = dict(card, key=key)
                old.pop("why")
                old.pop("no_check_why")
                self.assertTrue(T.push(C, old))
                self.assertEqual(T.add(C, card, ctx()), "exists")
                self.assertEqual(list(self.console.rows), [key])
                self.assertEqual(self.console.rows[key].get("why", {}).get("keep"), "secret")
                self.tick()
                self.assertEqual(self.console.rows[key]["status"], "open")


_suite6695 = unittest.defaultTestLoader.loadTestsFromTestCase(OwnerTodoRegressions)
if not unittest.TextTestRunner().run(_suite6695).wasSuccessful():
    raise SystemExit(1)
