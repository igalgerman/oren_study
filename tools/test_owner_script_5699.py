"""#5699 tools/owner_scripts/5699_credit_key.py: the PC's key goes to the server on stdin only (never printed, never on a command line, mode 600), the two
lane switches are set in the server's config.local.toml, --check changes nothing, --undo restores, registry + to-do card. Run: python3 tools/test_owner_script_5699.py"""
import contextlib, importlib.util, io, json, os, stat, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "runner"))
import owner_run as OR
spec = importlib.util.spec_from_file_location("s5699", HERE / "owner_scripts" / "5699_credit_key.py"); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

KEY = "sk-ant-api03-SECRET-5699"
CONF = 'this_machine = "server"\n[machines.server]\nsessions = []\n'

def setup(conf=CONF, server_key=None):
    t = Path(tempfile.mkdtemp(prefix="s5699-"))
    (t / "pc").mkdir(); (t / "pc" / "anthropic_key").write_text(KEY + "\n", encoding="utf-8")
    srv = t / "server"; (srv / "tools/runner").mkdir(parents=True); (srv / "home").mkdir()
    if conf is not None: (srv / "tools/runner/config.local.toml").write_text(conf, encoding="utf-8")
    if server_key: (srv / "home" / "anthropic_key").write_text(server_key, encoding="utf-8")
    return t, srv

def tree(d): return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}

def call(t, srv, *flags, answer=True):
    """The PC side with a fake ssh that runs the server side in this process on the fake server; like ssh it gives the remote nothing but argv and stdin."""
    seen = []
    def ssh(argv, data=""):
        seen.append((list(argv), data))
        if not answer: return 255, ""
        assert argv[0] == "ssh" and "factory" in argv and argv[argv.index("python3") + 1] == "factory/a/tools/owner_scripts/5699_credit_key.py", argv
        remote = argv[argv.index("python3") + 2:]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = S.main(remote, root=srv, backups=t / "bak", stdin=io.StringIO(data), key_path=srv / "home" / "anthropic_key", marks=t / "marks")
        return rc, out.getvalue()
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = S.main(list(flags), run=ssh, key_path=t / "pc" / "anthropic_key")
    said = out.getvalue()
    assert KEY not in said and all(KEY not in " ".join(a) for a, _ in seen), "the key is never printed and never on a command line"
    return rc, said, seen

def conf(srv): return tomllib.loads((srv / "tools/runner/config.local.toml").read_text(encoding="utf-8"))

# --check: nothing changes on either side and the key does not leave the PC
t, srv = setup(); before = tree(t)
rc, said, seen = call(t, srv, "--check"); assert rc == 0 and tree(t) == before and all(not d for _, d in seen) and "WOULD" in said, said
# the real run: the key arrives on stdin, mode 600; both switches on, the rest of the file kept; done mark (closes the card); backup
rc, said, seen = call(t, srv); assert rc == 0, said
k = srv / "home" / "anthropic_key"; assert k.read_text(encoding="utf-8").strip() == KEY and any(KEY in d for _, d in seen)
if os.name != "nt": assert stat.S_IMODE(k.stat().st_mode) == 0o600
c = conf(srv); assert c["credit_review"] == {"enabled": True, "autoreload_off_confirmed": True} and c["this_machine"] == "server" and c["machines"]["server"] == {"sessions": []}
assert "5699" in OR.read_state(t / "marks") and "--undo" in said and list((t / "bak").glob("*config.local.toml"))
again = tree(srv); rc, said, _ = call(t, srv); assert rc == 0 and tree(srv) == again, "a second run changes nothing"
# --undo restores: no key on the server before, none after; the switches gone; the done mark gone
rc, said, _ = call(t, srv, "--undo"); assert rc == 0 and not k.exists() and "credit_review" not in {a: b for a, b in conf(srv).items() if b} and "5699" not in OR.read_state(t / "marks"), said
# undo after a server that had its own key and its own switch: both come back
t, srv = setup(CONF + "[credit_review]\nenabled = false\nmax_turns = 9\n", server_key="old-key\n")
assert call(t, srv)[0] == 0 and conf(srv)["credit_review"] == {"enabled": True, "autoreload_off_confirmed": True, "max_turns": 9}
assert call(t, srv, "--undo")[0] == 0 and conf(srv)["credit_review"] == {"enabled": False, "max_turns": 9} and (srv / "home" / "anthropic_key").read_text(encoding="utf-8") == "old-key\n"
# refusals change nothing: no key on the PC, no answer, no config.local.toml on the server, an unknown flag
t, srv = setup(); (t / "pc" / "anthropic_key").unlink(); rc, said, seen = call(t, srv); assert rc == 1 and not seen and "Nothing changed" in said, said
t, srv = setup(); before = tree(t); rc, said, seen = call(t, srv, answer=False); assert rc == 1 and tree(t) == before and all(not d for _, d in seen) and "Nothing changed" in said
t, srv = setup(conf=None); before = tree(t); rc, said, seen = call(t, srv); assert rc == 1 and tree(t) == before and all(not d for _, d in seen), said
t, srv = setup(); err = io.StringIO()
with contextlib.redirect_stderr(err): rc, _, seen = call(t, srv, "--bogus")
assert rc == 2 and not seen

# registry: owner-only secret script for the PC; the to-do card carries its one command, with a done check
e = next(x for x in OR.load_registry() if x["id"] == "5699")
assert e["file"] == "5699_credit_key.py" and e["kind"] == "owner-only" and e["reason"] == "secret" and e["secret"] and e["pc_only"], e
import owner_todo as OT
seed = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")) if x.get("issue") == 5699]
assert len(seed) == 1 and seed[0]["check"] == "script-done:5699_credit_key.py", seed
it = OT.seed_item(seed[0], "o/r"); assert len(it["steps_he"]) == 1 and "owner_run.py --only 5699" in it["steps_he"][0], it
print("ok")
