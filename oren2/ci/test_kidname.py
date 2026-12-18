# #791 the kid-name tokens: fill (prefix forms too), the secret rules, the Python/JS twins agree, and the build:
# built twice with a real-like fixture name (as a local build, then as the live deploy) it is identical, holds the fixture
# where the tokens were and no token or dummy; without the secret the live build stops before writing anything;
# a hand edit of index.html is caught; the committed copies are the dummy build. Run: python3 oren2/ci/test_kidname.py
import json, os, pathlib, re, shutil, subprocess, sys, tempfile
G = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(G))
import kidname as K

FIX = {"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}          # an invented name: never the real one
ENV = {"KID_NAME": json.dumps(FIX, ensure_ascii=False)}

# 1. fill: every token and every listed prefix
assert K.fill("שלום {{KID_NAME}}! {{KID_NAME_NIKUD}}, Hi {{KID_NAME_EN}}.", FIX) == "שלום זיבו! זִיבוֹ, Hi Zivo."
assert K.fill("{{KID_NAME|ל}} {{KID_NAME|ו}} {{KID_NAME|ש}} {{KID_NAME|מ}}", FIX) == "לזיבו וזיבו שזיבו מזיבו"
assert K.fill("{{KID_NAME_NIKUD|לְ}} {{KID_NAME_NIKUD|וְ}} {{KID_NAME_NIKUD|מֵ}}", FIX) == "לְזִיבוֹ וְזִיבוֹ מֵזִיבוֹ"
for t in K.TABLE.values():                                   # the table: one key per token, a dummy, prefixes that are Hebrew
    assert t["key"] in FIX and t["dummy"] and all(p and all("֐" <= c <= "׿" for c in p) for p in t["prefixes"])
for bad in ("{{KID_NAME_X}}", "{{KID_NAME|ב}}", "{{KID_NAME_EN|ל}}", "{{KID_NAME"):
    try: K.fill(bad, FIX); raise AssertionError("no error for " + bad)
    except ValueError as e: assert "Zivo" not in str(e)
assert K.fill("no token", FIX) == "no token"

# 2. the secret: unset = dummy (never an error), required = error, broken = error; messages never hold a form
assert K.forms({}) == (K.dummy(), "dummy") and K.forms({"KID_NAME": "  "})[1] == "dummy"
assert K.forms(ENV) == (FIX, "real")
for env in ({"KID_NAME_REQUIRED": "1"}, {"KID_NAME": "Zivo"}, {"KID_NAME": json.dumps({"he": "זיבו", "en": "Zivo"})}):
    try: K.forms(env); raise AssertionError(env)
    except RuntimeError as e: assert "Zivo" not in str(e) and "זיבו" not in str(e), e
assert set(K.dummy().values()).isdisjoint(FIX.values())

# 3. the node twin (cf/tools/kidname.js) gives the same text
if shutil.which("node"):
    s = "{{KID_NAME_NIKUD|לְ}} {{KID_NAME}} {{KID_NAME_EN}} {{KID_NAME|מ}}"
    js = ("const K=require(process.argv[1]);const f=K.forms({KID_NAME:process.argv[2]});"
          "process.stdout.write(JSON.stringify([K.fill(process.argv[3],f.forms),f.kind,K.fill(process.argv[3],K.dummy())]))")
    r = subprocess.run(["node", "-e", js, str(G / "cf" / "tools" / "kidname.js"), ENV["KID_NAME"], s], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [K.fill(s, FIX), "real", K.fill(s, K.dummy())], r.stdout

# 4. the build in a copy of the game sources
tmp = pathlib.Path(tempfile.mkdtemp(prefix="kidname-"))
try:
    d = tmp / "oren2"
    shutil.copytree(G, d, ignore=shutil.ignore_patterns("node_modules", "tests", "docs", "ci", ".build-stamp", "dist", "__pycache__"))
    OUT = ["index.html", "cf/public/index.html", "cf/public/manifest.webmanifest"]
    (d / "index.html").unlink()                                   # a fresh tree (outside git: no committed copy to compare)
    def build(env, *a):
        e = {k: v for k, v in os.environ.items() if not k.startswith("KID_NAME") and k != "BUILD_ID"}; e.update(env)
        return subprocess.run([sys.executable, "build_talents.py", *a], cwd=d, env=e, capture_output=True, text=True, encoding="utf-8")
    r = build(ENV); assert r.returncode == 0 and "name: real" in r.stdout, r.stdout + r.stderr
    first = {f: (d / f).read_bytes() for f in OUT}
    r = build(dict(ENV, KID_NAME_REQUIRED="1")); assert r.returncode == 0, r.stdout + r.stderr          # as the live deploy
    assert {f: (d / f).read_bytes() for f in OUT} == first, "the live build differs from the same fixture built locally"
    page = first["index.html"].decode()
    assert "{{KID_NAME" not in page and not any(v in page for v in K.dummy().values()), "token or dummy left in a real build"
    assert all(v in page for v in FIX.values()) and "זִיבוֹ" in first["cf/public/manifest.webmanifest"].decode()
    # no secret on the live path: stops, writes nothing
    r = build({"KID_NAME_REQUIRED": "1"}); assert r.returncode != 0 and "KID_NAME" in (r.stdout + r.stderr), r.stdout
    assert {f: (d / f).read_bytes() for f in OUT} == first, "a stopped build changed a file"
    # dummy build: the dummy where the tokens are, never an error
    r = build({}); assert r.returncode == 0 and "name: dummy" in r.stdout, r.stderr
    dp = (d / "index.html").read_text(encoding="utf-8")
    assert all(v in dp for v in K.dummy().values()) and "Zivo" not in dp and "{{KID_NAME" not in dp
    # #1456 the build id: the real build fills 7 hex; the dummy build keeps the placeholder (no merge conflicts, #1447);
    # BUILD_ID=1 (deploy.sh, PR previews) fills the same id into a dummy build
    bid = lambda t: re.search(r"const B0='([^']*)'", t).group(1)
    assert re.fullmatch(r"[0-9a-f]{7}", bid(page)) and bid(dp) == "@@BUILD@@", (bid(page), bid(dp))
    assert "@@BUILD@@" in (d / "cf/public/index.html").read_text(encoding="utf-8")
    r = build({"BUILD_ID": "1"}); assert r.returncode == 0, r.stderr
    assert bid((d / "index.html").read_text(encoding="utf-8")) == bid(page) == bid((d / "cf/public/index.html").read_text(encoding="utf-8"))
    r = build({}); assert r.returncode == 0 and (d / "index.html").read_text(encoding="utf-8") == dp, r.stdout + r.stderr
    # index.html is an output: a hand edit stops the build (never silently lost); --force overwrites
    (d / "index.html").write_text(dp + "<!-- hand edit -->", encoding="utf-8"); (d / ".build-stamp").unlink()
    r = build({}); assert r.returncode != 0 and "core.html" in (r.stdout + r.stderr), r.stdout
    assert (d / "index.html").read_text(encoding="utf-8").endswith("<!-- hand edit -->")
    r = build({}, "--force"); assert r.returncode == 0 and (d / "index.html").read_text(encoding="utf-8") == dp
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 4b. #1447: in a merge of main into a lane, main's built copy (MERGE_HEAD) is accepted; a real hand edit still stops.
# A temporary git repo: base commit, a lane commit (core.html), a main commit (talents.css), `git merge --no-commit`,
# then main's built copy in place (what `git checkout --theirs` leaves). No stamp (a fresh cloud clone).
tmp = pathlib.Path(tempfile.mkdtemp(prefix="kidname-merge-"))
try:
    R = tmp / "repo"; d = R / "oren2"
    shutil.copytree(G, d, ignore=shutil.ignore_patterns("node_modules", "tests", "docs", "ci", ".build-stamp", "dist", "__pycache__"))
    genv = {k: v for k, v in os.environ.items() if not k.startswith("KID_NAME") and k != "BUILD_ID"}
    def git(*a):
        r = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *a], cwd=R, env=genv, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, " ".join(a) + ": " + r.stdout + r.stderr
        return r.stdout
    def build(*a):
        return subprocess.run([sys.executable, "build_talents.py", *a], cwd=d, env=genv, capture_output=True, text=True, encoding="utf-8")
    def edit(name, add):
        with open(d / name, "a", encoding="utf-8") as f: f.write(add)
    git("init", "-q", "-b", "base"); assert build("--force").returncode == 0
    (R / ".gitignore").write_text("oren2/.build-stamp\n")             # as the real repo
    git("add", "-A"); git("commit", "-qm", "base")
    git("checkout", "-qb", "main"); edit("talents.css", "\n/* main change */\n")
    assert build().returncode == 0; git("commit", "-qam", "main")
    git("checkout", "-qb", "lane", "base"); edit("core.html", "\n<!-- lane change -->\n")
    assert build().returncode == 0; git("commit", "-qam", "lane")
    git("merge", "--no-commit", "--no-ff", "main")                  # clean for the sources: a merge is in progress (MERGE_HEAD)
    assert (R / ".git" / "MERGE_HEAD").exists()
    git("checkout", "main", "--", "oren2/index.html", "oren2/cf/public/index.html")   # main's built copy in the tree
    (d / ".build-stamp").unlink(missing_ok=True)
    r = build(); assert r.returncode == 0, "in a merge, main's built copy must be accepted: " + r.stdout + r.stderr
    built = (d / "index.html").read_text(encoding="utf-8")
    assert "main change" in built and "lane change" in built, "the build did not rebuild from the merged sources"
    # a real hand edit in the merge still stops, and the message names the command that works in a merge
    mine = (d / "index.html").read_text(encoding="utf-8")
    main_copy = git("show", "main:oren2/index.html")
    (d / "index.html").write_text(main_copy + "<!-- hand edit -->", encoding="utf-8"); (d / ".build-stamp").unlink(missing_ok=True)
    r = build(); out = r.stdout + r.stderr
    assert r.returncode != 0 and "edited by hand" in out, out
    assert "git checkout HEAD -- oren2/index.html oren2/cf/public/index.html" in out and "--theirs" not in out, out
    # that command, run as the message says, makes the build pass again
    git("checkout", "HEAD", "--", "oren2/index.html", "oren2/cf/public/index.html")
    r = build(); assert r.returncode == 0, r.stdout + r.stderr
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 5. the committed copies hold the dummy build (buildcheck.py proves they equal a fresh one)
for f in ("index.html", "cf/public/index.html"):
    t = (G / f).read_text(encoding="utf-8")
    assert "{{KID_NAME" not in t and K.dummy()["he_nikud"] in t, f + " is not the dummy build"
    assert "const B0='@@BUILD@@'" in t, f + " holds a build id: the committed copies keep the placeholder (#1456, #1447)"
assert "{{KID_NAME" in (G / "core.html").read_text(encoding="utf-8"), "core.html holds the tokens"
# 6. #4623: the workflow retries a hung full checkout once (first capped at 2 min, second only if it failed), job timeout 10
wf = (G.parent / ".github" / "workflows" / "kidname.yml").read_text(encoding="utf-8")
steps = ["- " + x for x in re.split(r"(?m)^      - ", wf)[1:]]                 # the job's steps, one text block each
co = [x for x in steps if "uses: actions/checkout@" in x]
assert len(co) == 2, "two checkout steps expected (first try + retry)"
assert "id: checkout" in co[0] and "timeout-minutes: 2" in co[0] and "continue-on-error: true" in co[0], co[0]
assert "if: steps.checkout.outcome != 'success'" in co[1] and "fetch-depth: 0" in co[1] and "fetch-depth: 0" in co[0], co[1]
assert re.search(r"(?m)^    timeout-minutes: 10\b", wf), "job timeout 5 -> 10"
print("ok: kid-name tokens, the secret rules, the build (real-like twice, live without secret stops, dummy, hand-edit guard)")
