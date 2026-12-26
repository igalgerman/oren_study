"""#2035 the bridge's topic command makes the two dot channels PUBLIC (archive+rename the old, create public, invite, write ids). Fake Slack client only.
Run: python3 tools/runner/test_slack_dot_public.py"""
import atexit, json, os, shutil, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_dotpublic as P

class Fake:
    def __init__(s, chans):
        s.chans = {c["id"]: dict(c) for c in chans}; s.calls = []; s.n = 0
    def __call__(s, method, **kw):
        s.calls.append((method, kw))
        if method == "conversations.list": return {"channels": [c for c in s.chans.values() if not c.get("is_archived")]}
        if method == "conversations.rename": s.chans[kw["channel"]]["name"] = kw["name"]; return {}
        if method == "conversations.archive": s.chans[kw["channel"]]["is_archived"] = True; return {}
        if method == "conversations.create":
            s.n += 1; cid = f"CNEW{s.n}"; assert kw.get("is_private") in (None, "false", False)
            s.chans[cid] = {"id": cid, "name": kw["name"], "is_private": False}; return {"channel": {"id": cid}}
        if method == "conversations.invite": return {}
        raise AssertionError(method)

NAMES = ("factory-to-dot", "factory-from-dot"); OWNER, DOT = "U0OWNER01", "U0DOTBOT1"
def home(files=True):
    d = Path(tempfile.mkdtemp(prefix="dotpub-")); atexit.register(lambda: [shutil.rmtree(x, True) for x in [d, *d.parent.glob(d.name + ".bak-*")]])   # no temp folder left behind
    if files: (d / "dot_channel").write_text("COLDTO\n"); (d / "dot_from_channel").write_text("COLDFROM\n")
    return d
old = lambda: Fake([{"id": "COLDTO", "name": "factory-to-dot", "is_private": True}, {"id": "COLDFROM", "name": "factory-from-dot", "is_private": True}])

# dry run changes nothing: no api write, no file, no backup
h = home(); api = old(); before = sorted(p.name for p in h.parent.glob(h.name + "*"))
rc, lines = P.run(api, h, NAMES, OWNER, DOT, apply=False)
assert rc == 0 and all(m == "conversations.list" for m, _ in api.calls), api.calls
assert (h / "dot_channel").read_text() == "COLDTO\n" and sorted(p.name for p in h.parent.glob(h.name + "*")) == before, "dry run wrote something"
assert any("would" in l.lower() for l in lines)

# real run: old renamed BEFORE archived, public created, invited, ids written, backup first
h = home(); api = old(); rc, lines = P.run(api, h, NAMES, OWNER, DOT, apply=True)
assert rc == 0, lines
ms = [m for m, _ in api.calls]
for cid in ("COLDTO", "COLDFROM"):
    r = [i for i, (m, k) in enumerate(api.calls) if m == "conversations.rename" and k["channel"] == cid]
    a = [i for i, (m, k) in enumerate(api.calls) if m == "conversations.archive" and k["channel"] == cid]
    assert r and a and r[0] < a[0], "rename must come before archive"
    assert api.chans[cid]["name"] not in NAMES and api.chans[cid]["is_archived"]
creates = [k for m, k in api.calls if m == "conversations.create"]
assert [k["name"] for k in creates] == list(NAMES) and all(k.get("is_private") == "false" for k in creates), "public channels with the final names"
inv = [k for m, k in api.calls if m == "conversations.invite"]
assert len(inv) == 2 and all(set(k["users"].split(",")) == {OWNER, DOT} for k in inv), "dot and owner invited"
assert (h / "dot_channel").read_text().strip() == "CNEW1" and (h / "dot_from_channel").read_text().strip() == "CNEW2", "id files written"
baks = [p for p in h.parent.iterdir() if p.name.startswith(h.name + ".bak")]
assert baks and (baks[0] / "dot_channel").read_text() == "COLDTO\n", "backup of the old ids first"
assert any(str(baks[0]) in l for l in lines), "backup path printed"
assert "xoxb" not in " ".join(lines)

# #5925 the backup holds only the files this run rewrites, never the rest of the private folder
h2 = home(); (h2 / "other_private_file").write_text("x"); rc, _ = P.run(old(), h2, NAMES, OWNER, DOT, apply=True); assert rc == 0
b2 = [p for p in h2.parent.iterdir() if p.name.startswith(h2.name + ".bak")]
assert len(b2) == 1 and sorted(p.name for p in b2[0].iterdir()) == ["dot_channel", "dot_from_channel"], [p.name for p in b2[0].iterdir()]

# second run: already public with matching ids -> nothing changes
n = len(api.calls); rc, lines = P.run(api, h, NAMES, OWNER, DOT, apply=True)
assert rc == 0 and not [m for m, _ in api.calls[n:] if m != "conversations.list"], "idempotent"

# refusal: names outside the factory- allow list, nothing called
for bad in (("general", "factory-from-dot"), ("factory-to-dot", "random"), ("factory-evil", "factory-from-dot")):
    api = old(); rc, lines = P.run(api, home(), bad, OWNER, DOT, apply=True)
    assert rc == 2 and not api.calls, f"{bad} not refused"
api = old(); rc, _ = P.run(api, home(), NAMES, "bad", DOT, apply=True); assert rc == 1 and not api.calls, "unexpected user id: nothing changed"
print("ok test_slack_dot_public")

# the CLI entry: only the inspector; --check goes through the same code and changes nothing
import slack_io as IO, slack_bridge as B, io, contextlib
def cli(argv):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = IO.main(argv)
    return rc, b.getvalue()
assert cli(["topic", "dot-public"])[0] == 2, "no --as inspector: refused"
h = home(); api = old(); conf = B.Conf("xoxb-fake", "xapp-fake", OWNER, "CMAIN", "", DOT, "B0BOT"); conf.dir = h
assert IO.dot_public(True, conf, api) == 0 and all(m == "conversations.list" for m, _ in api.calls), "dry run via the entry"
assert IO.dot_public(False, conf, api) == 0 and (h / "dot_channel").read_text().strip() == "CNEW1"
print("ok cli")

# #4258: conversations.list is followed by its cursor (a channel on page 2 is found); a half-way stop prints the Slack error code
class Paged(Fake):
    def __call__(s, method, **kw):
        if method == "conversations.list" and not kw.get("cursor"):
            s.calls.append((method, kw)); return {"channels": [], "response_metadata": {"next_cursor": "P2"}}
        return super().__call__(method, **kw)
h = home(); api = Paged([{"id": "COLDTO", "name": "factory-to-dot", "is_private": True}, {"id": "COLDFROM", "name": "factory-from-dot", "is_private": True}])
rc, lines = P.run(api, h, NAMES, OWNER, DOT, apply=False)
assert rc == 0 and any("exists, not public" in l for l in lines) and [kw.get("cursor") for m, kw in api.calls] == [None, "P2"], (lines, api.calls)
class Boom(Fake):
    def __call__(s, method, **kw):
        if method == "conversations.create": raise RuntimeError("slack conversations.create: name_taken")
        return super().__call__(method, **kw)
h = home(); rc, lines = P.run(Boom([{"id": "COLDTO", "name": "factory-to-dot", "is_private": True}, {"id": "COLDFROM", "name": "factory-from-dot", "is_private": True}]), h, NAMES, OWNER, DOT, apply=True)
assert rc == 3 and any("name_taken" in l for l in lines), lines
print("ok")
