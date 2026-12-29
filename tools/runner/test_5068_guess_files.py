"""#5068 (g4): the groomer's guessed Files line (guess_files.py) for a blocked task or a blocker that names no file, the dry count of the split, and the filing warning of tools/file.py.
Run: python3 tools/runner/test_5068_guess_files.py. A fake backlog, a fake GitHub, proposer and reviewer (groom_fake): never the real gh, model or owner channel; no git, no runner.
It fails with the list of wrong decisions."""
import io, json, os, sys, tempfile, contextlib
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import groom as G, groom_apply as GA, hygiene_log as HL, groom_fake as K
import split_blocked as SB, guess_files as GF, churn, doublework, tree_check as TC
G.CHECKED_MIN = 0
from groom_fake import NOW, issue, FakeGH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

LAB = ("creator:agent", "pack", "P2", "ready-for-agent", "model:sonnet", "effort:medium")
ACC = "\n## Acceptance\n- [ ] it works (the line is checkable)\n- [ ] it is documented\n"
def T(n, body, labels=LAB, title=None): return issue(n, title=title or f"Task number {n}", body=body, labels=labels)

TRACKED = {"tools/runner/board.py", "tools/a.py", "tools/b.py", "tools/test_b.py", "tools/x/dup.py", "tools/y/dup.py", "docs/agents/flow-runner.md", "oren2/index.html", "oren2/cf/public/index.html", "README.md", "tools/c.py", "tools/d.py"}
SOURCES = {"tools/a.py": "def render_board(x):\n    pass\nclass Widget:\n    pass\nLIMIT = 3\n", "tools/b.py": "def other():\n    pass\n", "tools/c.py": "def shared_name():\n    pass\n", "tools/d.py": "def shared_name():\n    pass\n"}
BACKLOG = [
    T(1, "The old code lives in `board.py`, which draws the board.\nIf never done: x\n" + ACC),                                           # blocker: (a) a bare name that is one tracked file
    T(2, "Blocked by: #1\nFix `render_board` so it handles empty input.\n" + ACC),                                                       # (b) a symbol defined in one file
    T(3, "Blocked by: #1\nIt changes dup.py in some way.\n" + ACC),                                                                       # two files with that name: no guess
    T(4, "Blocked by: #1\nIt changes nofile.py and `missing_symbol` and `shared_name`.\n" + ACC),                                        # a file that does not exist, a symbol nobody defines, a symbol defined twice: no guess
    T(5, "Blocked by: #1\nMake the thing faster.\n" + ACC),                                                                              # (c) the files of the open PR 700
    T(6, "Blocked by: #1\nFiles: see the text below\nIt touches `board.py`.\n" + ACC),                                                    # somebody wrote a Files line (with no path): never overwritten
    T(7, "Blocked by: #1\nIt touches `board.py`.\n" + ACC, labels=LAB + ("owner-order",)),                                               # owner order: untouched
    T(8, "Blocked by: #1\nIt touches `board.py`.\n" + ACC),                                                                               # running: untouched
    T(9, "Blocked by: #1\nIt touches `board.py`.\n" + ACC, labels=("creator:agent", "P2", "ready-for-agent", "game")),                    # game: untouched
    T(10, "Blocked by: #1\nIt touches `board.py`.\n" + ACC, labels=LAB + ("money",)),                                                     # money: untouched
    T(11, "Blocked by: #1\nFiles: tools/a.py\nIt names its file.\n" + ACC),                                                               # names a file: not lacking
    T(12, "Blocked by: #1\nIt touches `board.py` and `render_board` and `Widget` and `LIMIT` and `other` and `shared_name`.\n" + ACC),     # more than one source; (a) wins
    T(13, "Blocked by: #1\nIt touches `board.py`.\n" + ACC, labels=LAB + ("someday",)),                                                    # shelf: untouched
    T(14, "Blocked by: #1\nOne more.\n" + ACC),
]
WORLD = {"flow": {}, "runs": {"8": {"state": "running"}}}
PR700 = {**K.merged_pr(700, 5, files=("tools/b.py", "tools/test_b.py", "oren2/index.html", "tools/gone.py")), "state": "OPEN", "mergedAt": None}      # an OPEN PR belongs to 5 (a merged one would close it by rule 1)

def ctx_of(issues, prs=(PR700,)):
    gh = FakeGH(issues); K.setup(G, gh, prs=prs, world=WORLD)
    G.IO["tracked"] = lambda: set(TRACKED); G.IO["read_file"] = lambda f: SOURCES.get(f, "")
    c = G.world(NOW); c["fp_of"] = lambda n: c["fp"](c["issues"][n]); return gh, c
gh, c = ctx_of(BACKLOG)

# ---------- who lacks a file list, who may be touched ----------
lack = GF.lacking_ctx(c)
check("lacking: every blocked task and the blocker that names no file (a person's Files line with no path is still 'no file')", set(lack) == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14}, sorted(lack))
check("lacking: the roles are named", lack[1] == {"blocker"} and lack[2] == {"blocked task"}, (lack[1], lack[2]))
ok_, _ = GF.eligible(c)
check("eligible: owner order, running, game, money, shelf and a task with a Files line are never touched", sorted(ok_) == [1, 2, 3, 4, 5, 12, 14], sorted(ok_))
found, unfound, _ = GF.script_guesses(c)
fm = {n: sorted(h["file"] for h in hits) for n, hits, _ in found}
check("source a: a bare name that is ONE tracked file (1)", fm.get(1) == ["tools/runner/board.py"], fm)
check("source b: a backticked symbol defined in ONE file (2)", fm.get(2) == ["tools/a.py"], fm)
check("two files with one name = no guess (3); a file that does not exist, an unknown and a doubly defined symbol = no guess (4)", 3 not in fm and 4 not in fm, fm)
check("source c: the files of the PR that belongs to the issue, only tracked and not the built output (5)", fm.get(5) == ["tools/b.py", "tools/test_b.py"], fm)
check("order: a before b (12 names a file and symbols: the file wins)", fm.get(12) == ["tools/runner/board.py"], fm)
check("the unfilled ones are listed for the proposer", unfound == [3, 4, 14], unfound)
check("every hit says its source", all(h["source"][:1] in "abc" for _, hits, _ in found for h in hits))
check("a guess only names files the other readers can see", all(churn.paths_in(f) == {f} for hits in fm.values() for f in hits))

# ---------- the line: the only change ----------
b0 = BACKLOG[1]["body"]; nb = GF.add_line(b0, ["tools/a.py"])
check("add_line: ONE line more, just above the Acceptance heading, nothing else changed", nb.split("\n").__len__() == b0.split("\n").__len__() + 1 and GF.added_line(b0, nb) == "Files (groomer-guessed): tools/a.py" and nb.index("Files (groomer") < nb.index("## Acceptance"), nb)
check("add_line: the Blocked-by line and every other line are the same", [l for l in nb.split("\n") if not l.startswith("Files (groomer")] == b0.split("\n"))
check("add_line: a body with no heading, with CRLF, or empty", GF.added_line("x\r\ny\r\n", GF.add_line("x\r\ny\r\n", ["a/b.py"])) and GF.added_line("x", GF.add_line("x", ["tools/a.py"])) and GF.added_line("", GF.add_line("", ["tools/a.py"])))
check("added_line: another word changed = no", GF.added_line(b0, nb.replace("works", "worked")) is None and GF.added_line(b0, nb + "x") is None and GF.added_line(b0, nb.replace("tools/a.py", "tools/a.py; rm")) is None)
check("the line is read by the same readers as a Files line, and is recognisable", churn.paths_in(nb) >= {"tools/a.py"} and SB.files(nb) == {"tools/a.py"} and SB.FILES_LINE.match("Files (groomer-guessed): tools/a.py") and churn.GUESS.search(nb) and GF.is_guessed(nb) and GF.has_files_line(nb))
check("SB.parse_body reads it as a Files line, so a task with only a guess can be split", [k for k, _ in SB.parse_body(nb)[0]].count("files") == 1)

# ---------- a guess never creates a block ----------
plain = b0.replace("Fix `render_board`", "Files: tools/a.py\nFix `render_board`")
guess_i = [{"number": 50, "title": "an open one", "body": nb, "labels": [{"name": "ready-for-agent"}]}]
plain_i = [{"number": 50, "title": "an open one", "body": plain, "labels": [{"name": "ready-for-agent"}]}]
check("intake: no overlap is noted for a new task naming tools/a.py against an open task that only has a guessed line", churn.overlaps("zzz new", "Files: tools/a.py\n", guess_i) == [], churn.overlaps("zzz new", "Files: tools/a.py\n", guess_i))
check("intake (control): the same task IS noted as overlapping an open task with a person's Files line", churn.overlaps("zzz new", "Files: tools/a.py\n", plain_i) == [50])
check("intake: a guessed line in the NEW text names nothing either", churn.overlaps("zzz new", "Files (groomer-guessed): tools/a.py\n", plain_i) == [])
check("in-progress overlap (doublework.files_of): the guessed line is not read, a person's is", doublework.files_of(nb) == set() and "tools/a.py" in doublework.files_of(plain), (doublework.files_of(nb), doublework.files_of(plain)))
check("a guess never adds or removes a Blocked-by line", all(WM_b == WM_a for WM_a, WM_b in [(__import__("world_map").blockers(b0), __import__("world_map").blockers(nb))]))

# ---------- the script check ----------
def prop(n=2, files=("tools/a.py",), ctx=c, source="script", **kw):
    p = GF.make(n, list(files), "how", lack.get(n) or {"blocked task"}, ctx, source=source, **kw); p["group"] = "ordinary"; return p
p2 = prop(2)
def v(p, ctx=c): return G.verify(p, ctx)
ok, why = v(p2); check("verify: the good guess passes", ok, why)
check("the proposal is a REWRITE of kind guess-files, high confidence, with the facts for the reviewer saying it is a guess", p2["action"] == "REWRITE" and p2["kind"] == "guess-files" and "GUESS" in p2["facts"] and p2["confidence"] == "high", p2["facts"])
def bad(name, p, want, ctx=c):
    ok, why = G.verify(p, ctx); check(f"verify refuses: {name}", not ok and want in why, why)
bad("another word changed", {**p2, "new_text": p2["new_text"].replace("works", "worked")}, "ONE added")
bad("a file that does not exist", prop(2, ["tools/nope.py"]), "existing tracked")
bad("a built output", prop(2, ["oren2/index.html"]), "existing tracked")
bad("more than 6 files", prop(2, ["tools/a.py", "tools/b.py", "tools/c.py", "tools/d.py", "tools/test_b.py", "tools/runner/board.py", "docs/agents/flow-runner.md"]), "1 to 6")
bad("an issue that has a Files line already (never overwritten)", prop(6, ["tools/a.py"]), "Files line already")
bad("an owner order", prop(7, ["tools/a.py"]), "not ours")
bad("a running task", prop(8, ["tools/a.py"]), "not ours")
bad("a game task", prop(9, ["tools/a.py"]), "not ours")
bad("a money task", prop(10, ["tools/a.py"]), "not ours")
bad("a task that names its file already", prop(11, ["tools/a.py"]), "Files line already")
bad("the script finds another list now", prop(2, ["tools/b.py"]), "another list")
check("model REWRITE cannot smuggle a guessed line in", not G.verify({**G.proposal(2, "REWRITE", None, [], "r", source="model", new_text=nb), "group": "ordinary"}, c)[0] and "only by the guess-files" in G.verify(G.proposal(2, "REWRITE", None, [], "r", source="model", new_text=nb.replace("it works", "it works well")), c)[1])
# the model's part: a supporting sentence from the issue text for every file
sup = "It changes dup.py in some way."
pm = prop(3, ["tools/x/dup.py"], source="model", support={"tools/x/dup.py": sup})
ok, why = v(pm); check("model guess: a supporting sentence from the issue text passes", ok, why)
bad("model guess: no supporting sentence", prop(3, ["tools/x/dup.py"], source="model", support={}), "no supporting sentence")
bad("model guess: a sentence that is not in the text", prop(3, ["tools/x/dup.py"], source="model", support={"tools/x/dup.py": "This is invented by the model entirely."}), "no supporting sentence")
mt = json.dumps({"issue": 3, "action": "GUESS-FILES", "files": ["tools/x/dup.py"], "support": {"tools/x/dup.py": sup}}) + "\n" + json.dumps({"issue": 4, "action": "GUESS-FILES", "files": ["tools/a.py"], "support": {}}) + "\n" + json.dumps({"issue": 12, "action": "GUESS-FILES", "files": ["tools/a.py"]}) + "\nnot json"
mp = GF.from_model(mt, {3, 4}, c)
check("from_model: only asked-for issues, the script builds the text", sorted(p["issue"] for p in mp) == [3, 4] and all(GF.added_line(c["issues"][p["issue"]]["body"], p["new_text"]) for p in mp) and all(p["source"] == "model" for p in mp), mp)
check("from_model: a line with no sentence is refused by the check", not G.verify({**[p for p in mp if p["issue"] == 4][0], "group": "ordinary"}, c)[0])

# ---------- the split reads a guessed list, and the reviewer is told ----------
SPL_BL = T(60, "Blocked by: #61\nFiles (groomer-guessed): tools/a.py, tools/b.py\n## Acceptance\n- [ ] a (tools/a.py)\n- [ ] b (tools/b.py)\n")
SPL_BR = T(61, "Files: tools/a.py\n## Acceptance\n- [ ] x (tools/a.py)\n- [ ] y (tools/c.py)\n")
gh2, c2 = ctx_of([SPL_BR, SPL_BL])
k = SB.classify(60, c2)
check("split: a guessed Files line is read (the task shares tools/a.py, tools/b.py is free)", k["kind"] == "split" and k["shared"] == ["tools/a.py"] and k["free"] == ["tools/b.py"], k)
props, info = SB.proposals(c2)
sp = next((p for p in props if p["issue"] == 60), None)
check("split: the reviewer's facts say the list is guessed", sp is not None and "GUESSED FILE LISTS" in sp["facts"] and "#60" in sp["facts"], sp and sp["facts"])
check("split: the guessed marker stays on the part's Files line", sp is not None and any("Files (groomer-guessed)" in (ch["body"] or "") for ch in (sp.get("children") or [])), sp and sp.get("children"))
check("split: a task with no file at all is still left", SB.classify(2, c)["kind"] == "leave" and "names no file" in SB.classify(2, c)["why"], SB.classify(2, c))

# ---------- the flag: off / log / on ----------
def run_with(flag, mode="on", issues=BACKLOG, review=None, propose=None, cap=None):
    gh = FakeGH(issues); K.flags(groom=mode, guess_files=flag, split_blocked="off", board_rules="off", auto_batch="on")
    K.FILED.clear(); r = K.setup(G, gh, prs=(PR700,), review=review, propose=propose, root=Path(tempfile.mkdtemp()), world=WORLD)
    G.IO["tracked"] = lambda: set(TRACKED); G.IO["read_file"] = lambda f: SOURCES.get(f, "")
    G._write(Path(r) / "governor.json", {"lanes": 1})
    GF.MAX_RUN = cap or 15
    return gh, G.run("nightly", NOW, r), r
asked = []
def propose(text): asked.append(text); return True, "", 10
reviewed = []
def review(text, eff): reviewed.append(text); return K.confirm_all(text, eff)
orig = {i["number"]: i["body"] for i in BACKLOG}
gh, rec, r = run_with("off", propose=propose, review=review)
check("flag off: nothing proposed, nothing written, no record", not rec.get("gf") and not gh.writes() and not (Path(r) / GF.WOULD).exists() and not any("FILE LISTS WANTED" in t for t in asked), rec)
asked.clear(); reviewed.clear()
gh, rec, r = run_with("log", propose=propose, review=review)
w = json.loads((Path(r) / GF.WOULD).read_text(encoding="utf-8")) if (Path(r) / GF.WOULD).exists() else {}
check("flag log: the would-be lines are in .runs/guess_files_would.json", {i["issue"] for i in w.get("items", [])} == {1, 2, 5, 12} and w.get("lacking") == 13 and w.get("unfilled") == 3, w)
check("flag log: nothing is written on GitHub, nothing filed, no reviewer call, the proposer is not asked for files", not gh.writes() and not K.FILED and not any("GUESS-FILES" in t for t in reviewed) and not any("FILE LISTS WANTED" in t for t in asked), (gh.writes(), len(asked)))
check("flag log is the default of the table", __import__("hygiene_flags").FLAGS["guess-files"] == "log")
asked.clear(); reviewed.clear()
mline = json.dumps({"issue": 3, "action": "GUESS-FILES", "files": ["tools/x/dup.py"], "support": {"tools/x/dup.py": sup}})
gh, rec, r = run_with("on", mode="shadow", propose=lambda t: (asked.append(t), (True, mline, 10))[1], review=review)
check("groom shadow + flag on: nothing is written, the would-be lines go to the shadow log", not gh.writes() and rec.get("gf", {}).get("script") == 4 and rec["shadow"] >= 4, rec)
asked.clear(); reviewed.clear()
gh, rec, r = run_with("on", propose=lambda t: (asked.append(t), (True, mline, 10))[1], review=review)
edited = {n for n in gh.issues if gh.issues[n]["body"] != orig.get(n)}
check("flag on: the script's four and the proposer's one are applied", edited == {1, 2, 3, 5, 12}, (edited, rec.get("gf"), rec.get("dropped")))
check("flag on: the proposer was asked for the lists the script could not fill (3, 4, 14), with the format", any("FILE LISTS WANTED" in t for t in asked) and all(f"#{n} ---" in "".join(asked) for n in (3, 4, 14)) and "#12 ---" not in "".join(asked), [t[-300:] for t in asked])      # #6494: each part asks for its own tasks
check("flag on: the ONLY change in each issue is one Files (groomer-guessed) line", all(GF.added_line(orig[n], gh.issues[n]["body"]) for n in edited), {n: gh.issues[n]["body"] for n in edited})
check("flag on: every other issue is byte for byte as before (owner, running, game, money, shelf, the Files-line task)", all(gh.issues[n]["body"] == orig[n] for n in orig if n not in edited), None)
check("flag on: no label changed, no Blocked-by line changed", all(sorted(gh.issues[n]["labels"]) == sorted(i["labels"]) for n, i in ((i["number"], i) for i in BACKLOG)) and all(__import__("world_map").blockers(gh.issues[n]["body"]) == __import__("world_map").blockers(orig[n]) for n in orig), None)
check("flag on: the reviewer saw the guess marked as a guess", any("THE FILE LIST IS A GUESS" in t for t in reviewed), None)
check("flag on: the run record counts script, proposer and applied", rec.get("gf", {}).get("script") == 4 and rec["gf"]["model"] == 3 and rec["gf"]["applied"] == 5, rec.get("gf"))
check("flag on: one comment per issue, one log line each, kind rewrite, 'guessed files'", len([e for e in HL.read(0, Path(r) / HL.NAME) if str(e.get("why")).startswith("rewrite: guessed files")]) == 5, HL.read(0, Path(r) / HL.NAME))
res = GA.undo(run=rec["run"], gh=gh, runs=r)
check("undo (whole run): every issue has its exact old text", all(gh.issues[n]["body"] == orig[n] for n in orig) and all(ok for _, ok, _ in res), res)
# review of 5093: a quiet night (no task in scope) still asks the proposer for the file lists the script could not fill
asked.clear(); gh, rec, r = run_with("on", propose=lambda t: (asked.append(t), (True, "", 10))[1], review=K.confirm_all)
real_scope = G.scope_for; G.scope_for = lambda *a, **k: []
try: asked.clear(); rec = G.run("nightly", NOW + 7200, r)
finally: G.scope_for = real_scope
check("a quiet night still asks the file lists", rec.get("line") != "nothing in scope" and any("FILE LISTS WANTED" in t for t in asked), (rec.get("line"), len(asked)))
# the second key says no
gh, rec, r = run_with("on", propose=lambda t: (True, "", 10), review=K.reject_all)
check("the second Opus check rejects: nothing changes", not gh.writes(), rec)
# the cap
gh, rec, r = run_with("on", propose=lambda t: (True, "", 10), review=K.confirm_all, cap=2)
check("the cap: at most MAX_RUN guesses a run", len({n for n in gh.issues if gh.issues[n]["body"] != orig.get(n)}) == 2, rec.get("gf"))
GF.MAX_RUN = 15
# the text changed between the proposal and the write: a Files line appeared / another word
gh, cc = ctx_of(BACKLOG); pg = prop(2, ctx=cc); pg["fp"] = cc["fp_of"](2); gh.issues[2]["body"] = gh.issues[2]["body"].replace("## Acceptance", "Files: tools/b.py\n## Acceptance")
res = GA.apply(pg, cc, "run-x", NOW, Path(tempfile.mkdtemp()), gh=gh)
check("apply: a Files line that appeared meanwhile stops the write", not res["ok"] and "Files line" in res["why"] or "changed" in str(res["why"]), res)
gh, cc = ctx_of(BACKLOG); pg = prop(2, ctx=cc); pg["fp"] = cc["fp_of"](2); gh.issues[2]["labels"].append("in-progress")
res = GA.apply(pg, cc, "run-x", NOW, Path(tempfile.mkdtemp()), gh=gh)
check("apply: a task that started meanwhile is not touched", not res["ok"] and not gh.writes(), res)

# ---------- the split stays off by default, and a guess does not switch it on ----------
check("the split switch lands off", __import__("hygiene_flags").FLAGS["split-blocked"] == "off")
gh, rec, r = run_with("on", propose=lambda t: (True, "", 10), review=K.confirm_all)
check("flag guess-files on does not run the split (no sb record)", not rec.get("sb"), rec.get("sb"))

# ---------- the dry count, read only ----------
cdir = Path(tempfile.mkdtemp()); gh, cc = ctx_of(BACKLOG + [SPL_BR, SPL_BL])
cache = {**K.cache_of(gh, (PR700,)), "open_complete": True}; (cdir / "gh_cache.json").write_text(json.dumps(cache), encoding="utf-8")
before = sorted(p.name for p in cdir.iterdir())
def cli(*a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): rc = SB.main(list(a))
    return rc, out.getvalue()
rc, out = cli("--would", "--runs", str(cdir)); G.IO["tracked"] = lambda: set(TRACKED); G.IO["read_file"] = lambda f: SOURCES.get(f, "")
check("--would: exit 0, says it is read only, counts splits / moves / first tasks / PRs / freed", rc == 0 and "read only" in out and "split(s)" in out and "PRs saved" in out and "tasks freed" in out and "stopped:" in out, out)
rc, out = cli("--would", "--with-guesses", "--runs", str(cdir))
check("--would --with-guesses: prints the second count and how many lists the script alone fills", rc == 0 and "With the script's guesses:" in out and "the script alone fills" in out, out)
check("--would: nothing written", sorted(p.name for p in cdir.iterdir()) == before)
check("--would: an unknown flag exits 2, no --would exits 2, an unreadable cache exits 2", cli("--nope")[0] == 2 and cli("--runs", str(cdir))[0] == 2 and cli("--would", "--cache", str(cdir / "missing.json"))[0] == 2)
(cdir / "bad.json").write_text("{not json", encoding="utf-8")
check("--would: a bad cache exits 2 and claims nothing", cli("--would", "--cache", str(cdir / "bad.json"))[0] == 2 and "nothing is claimed" in cli("--would", "--cache", str(cdir / "bad.json"))[1])

# ---------- the filing warning of tools/file.py (pure) ----------
sys.path.insert(0, str(HERE.parent))
# review of 5093: what the task says it does not touch is never read as its files ("Out of scope" line or section); the symbol is tried instead
oos = {"number": 99, "title": "Fix `render_board`", "body": "Out of scope: watchdog.py\n## Out of scope\n- tools/a.py\n## Acceptance\n- [ ] board.py works"}
txt = GF._body_text(oos)
oos2 = {"number": 98, "title": "t", "body": "Out of scope:\n- watchdog.py\n- tools/a.py\nThen fix board.py\n## Out of scope\n### Later\n- runner.py\n## Plan\n- groom.py"}
txt2 = GF._body_text(oos2)
check("finder (review of 5332): points under an 'Out of scope:' line and a sub-heading inside the section are skipped too", not any(x in txt2 for x in ("watchdog.py", "tools/a.py", "runner.py")) and "board.py" in txt2 and "groom.py" in txt2 and "## Plan" in txt2, txt2)
txt3 = GF._body_text({"number": 97, "title": "t", "body": "Out of scope:\n\n- watchdog.py\nfix board.py\n## Out of scope\n#5068 owns it\n- runner.py\n## Plan\n- groom.py"})
check("finder (review of 5332, round 2): a blank line inside the Out of scope points and a '#5068' line inside the section do not end the skip", not any(x in txt3 for x in ("watchdog.py", "runner.py")) and "board.py" in txt3 and "groom.py" in txt3, txt3)
check("finder: Out of scope line and section are skipped, the other text is kept", "watchdog.py" not in txt and "tools/a.py" not in txt and "render_board" in txt and "## Acceptance" in txt and "board.py works" in txt, txt)

# review of 5093: an undone guess does not come back on the same facts, and the owner's keep holds it, like any other rewrite; new facts free it
gu, cu = ctx_of(BACKLOG); pu = prop(2, ctx=cu); pu["fp"] = cu["fp_of"](2)
check("memory: a fresh guess is not blocked", G.memory_block(pu, cu, {}, []) == "", G.memory_block(pu, cu, {}, []))
cu["immune"] = {2}
check("memory: after an undo the same guess is blocked", "undo" in G.memory_block(pu, cu, {"immune_fp": {"2": pu["fp"]}}, []), G.memory_block(pu, cu, {"immune_fp": {"2": pu["fp"]}}, []))
check("memory: after an undo, new facts free it", G.memory_block(pu, cu, {"immune_fp": {"2": "other"}}, []) == "")
check("memory: the owner kept it on the same facts: blocked", "kept" in G.memory_block(pu, {**cu, "immune": set()}, {"kept": {"2": pu["fp"]}}, []))

import file as F
W = lambda **kw: F.files_warning(kw.get("title", "t"), kw.get("body", ""), kw.get("labels", ()), kw.get("kind", "infra"))
check("file.py: a task that names no file gets the warning (it asks for a Files line and says why)", "Files:" in W(body="Do the thing.\n## Acceptance\n- [ ] x") and "shares only a part" in W(body="x"), W(body="x"))
check("file.py: a file named in the text, or a Files line, gives no warning", W(body="Change tools/a.py.") == "" and W(body="Files: later\n") == "" and W(title="tools/a.py is slow") == "")
check("file.py: a game task and an owner order give no warning", W(body="x", kind="game") == "" and W(body="x", labels=("owner-order",)) == "" and W(body="x", labels=("game",)) == "")
check("file.py: the warning never refuses (it is only a string; main prints it to stderr and keeps its exit code)", "refus" not in F.FILES_WARN.lower().replace("not refused", ""))

print("\n".join("FAIL " + f for f in fails) if fails else "OK guess_files: sources, one-line change, no block, flags, cap, undo, dry count, filing warning")
sys.exit(1 if fails else 0)
