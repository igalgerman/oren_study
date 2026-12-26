"""#4485 Build 2b: task hygiene at intake (stage 1, inside tools/file.py) and before a worker starts (stage 2): rules 10, 12, 21, 30, 37 and "no tiny tasks".
No gh, no model, no owner channel (OREN_TEST); fixture data only. Run: python3 tools/runner/test_task_hygiene.py"""
import io, contextlib, json, os, subprocess, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-th-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import task_hygiene as TH, hygiene_hooks as HH, groom as G, groom_fake as K, file as F
from groom_fake import NOW, issue, FakeGH

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra)[:300] if extra else ""))

NEVER = "If never done: the nightly deploy keeps failing without anyone seeing it."
GOOD = ("The deploy job swallows its own error.\n\n" + NEVER + "\n\n## Acceptance\n- [ ] the job exits non-zero when the upload fails (test_deploy.py)\n"
        "- [ ] the failure shows in the watchdog line\n\nFiles: tools/runner/deploy.py. See #4100.\n")
POOL = [{"number": 4100, "title": "Deploy job hides upload errors", "state": "CLOSED"}, {"number": 4200, "title": "Voice pregen is slow", "state": "OPEN"}]

# ---------- rule 10: the one never-done line (no line = do not open it)
check("rule 10: a body with the line passes", TH.never_line(GOOD) and "nightly deploy" in TH.never_line(GOOD))
check("rule 10: a body without the line has none", TH.never_line("## Acceptance\n- [ ] x\n") is None)
check("rule 10: a placeholder line is no line", TH.never_line("If never done: n/a") is None and TH.never_line("If never done:\n") is None)
r = TH.intake("Deploy errors are swallowed", "## Acceptance\n- [ ] the job fails loudly (test_deploy.py)\n- [ ] the watchdog shows it\n" + "word " * 30, ["P2"], "agent", [], mode="on")
check("rule 10: no line = refused, the reason says what to add", not r["ok"] and "If never done:" in r["reason"], r)
r = TH.intake("Deploy errors are swallowed", GOOD, ["P2"], "agent", [], mode="on")
check("rule 10: with the line it opens", r["ok"], r)
r = TH.intake("Deploy errors are swallowed", "## Acceptance\n- [ ] x\n" + "word " * 30, ["P2"], "agent", [], mode="log")
check("log mode: nothing is refused, the would-be is reported", r["ok"] and r["would_refuse"], r)
r = TH.intake("Deploy errors are swallowed", "## Acceptance\n- [ ] x\n" + "word " * 30, ["P2"], "agent", [], mode="off")
check("off mode: nothing at all (body and title untouched)", r["ok"] and not r["would_refuse"] and r["body"] == "## Acceptance\n- [ ] x\n" + "word " * 30 and r["title"] == "Deploy errors are swallowed", r)

# ---------- no tiny tasks
check("tiny: a one-line wording task", TH.is_tiny("Fix typo in the help text", "Change 'teh' to 'the'.\n"))
check("tiny: a real task with Acceptance and a card is not tiny", not TH.is_tiny("Deploy errors", GOOD))
r = TH.intake("Fix typo", "Change 'teh' to 'the'.\n" + NEVER, ["P3"], "agent", [], mode="on")
check("tiny: refused, with the way out (a checklist of an open task, or /batch)", not r["ok"] and "tiny" in r["reason"].lower() and "batch" in r["reason"].lower(), r)

# ---------- rule 21: the opening check also looks at closed tasks
r = TH.intake("Deploy job hides upload errors again", GOOD, ["P2"], "agent", POOL, mode="on")
check("rule 21: a near-same CLOSED task refuses and says to reopen it", not r["ok"] and "#4100" in r["reason"] and "reopen" in r["reason"].lower(), r)
r = TH.intake("Voice pregen is slow now", GOOD, ["P2"], "agent", POOL, mode="on")
check("rule 21: a near-same OPEN task is only a hint, never a refusal", r["ok"] and any("#4200" in h for h in r["hints"]), r)
check("rule 21: an unrelated title finds nothing", TH.similar("Add a fox to the zoo mission", POOL) == [])

# ---------- limits: money, privacy, secrets, kid-safety and his own tasks are never refused
BARE = "Rotate the API key every month.\n" + "word " * 30
for lab, grp in ((["P1", "money"], "hands-off"), (["P2", "owner-order"], "owner")):
    r = TH.intake("Rotate the paid API key", BARE, lab, "agent", [], mode="on")
    check(f"limits: a {grp} task without the line is opened, with a hint", r["ok"] and r["hints"], r)
r = TH.intake("Fix typo in the kid's help", "Change 'teh' to 'the'.", ["P2", "owner-order"], "agent", [], mode="on")
check("limits: his own tiny task is opened (he is asked, not refused)", r["ok"], r)
r = TH.intake("Voice pregen is slow again", BARE, ["P2", "privacy"], "agent", POOL, mode="on")
check("limits: a privacy task that matches a closed one is opened with a hint", r["ok"] and any("#4200" in h or "#4100" in h or "closed" in h for h in r["hints"]), r)
r = TH.intake("Main is red", "check main", ["P1"], "alarm", [], mode="on")
check("an alarm text is always opened (it must reach the board)", r["ok"], r)

# ---------- rule 37: the card
c = TH.build_card(GOOD, POOL)
check("card: the five parts, each short", all(k in c for k in ("Wrong:", "Done when:", "Related:", "Files:", "Tried:")) and len(c) <= TH.CARD_MAX, c)
check("card: related has the issues named in the text, files the cited paths", "#4100" in c and "tools/runner/deploy.py" in c, c)
big = "x" * 5000 + "\n" + NEVER + "\n## Acceptance\n" + "".join(f"- [ ] point {k} " + "y" * 150 + "\n" for k in range(30)) + " ".join(f"#{k}" for k in range(1000, 1100))
check("card: the size limit holds on a huge text", len(TH.build_card(big, [])) <= TH.CARD_MAX)
b1 = TH.with_card(GOOD, POOL); b2 = TH.with_card(b1, POOL)
check("card: written once at opening, a second call changes nothing", b1 != GOOD and b1 == b2 and b1.count("<!-- card -->") == 1)
check("card: the text outside the card is kept word for word", GOOD.strip() in b1)
b3 = TH.update_card(b1, tried="worker 1 failed: the test needs the cache")
check("card: an update changes only the affected line", "worker 1 failed" in b3 and TH.card_of(b3).replace("worker 1 failed: the test needs the cache", "") .count("Wrong:") == 1 and GOOD.strip() in b3 and TH.card_of(b1).split("Tried:")[0] == TH.card_of(b3).split("Tried:")[0])
check("card: the size limit holds after updates too", len(TH.card_of(TH.update_card(b1, tried="z" * 5000))) <= TH.CARD_MAX)
r = TH.intake("Deploy errors are swallowed", GOOD, ["P2"], "agent", POOL, mode="on")
check("stage 1 writes the card into the body", r["ok"] and "<!-- card -->" in r["body"] and GOOD.strip() in r["body"], r)

# ---------- stage 1 also fixes the task text and sets the priority
r = TH.intake("  Deploy   errors are swallowed. ", GOOD.replace("\n\n", "\n\n\n\n\n") + "   \n", [], "agent", [], mode="on")
check("stage 1 fixes the text: title and blank lines tidied", r["title"] == "Deploy errors are swallowed" and "\n\n\n" not in r["body"], (r["title"], r["body"][:200]))
check("stage 1 sets a priority when none is given", r["add_labels"] == ["P2"], r["add_labels"])
check("stage 1 keeps the priority that was given", TH.intake("T", GOOD, ["P1"], "agent", [], mode="on")["add_labels"] == [])
check("a polish task gets P3, a bug P1", TH.intake("Polish: tidy the border", GOOD, [], "agent", [], mode="on")["add_labels"] == ["P3"] and TH.intake("Crash on start", GOOD, ["bug"], "agent", [], mode="on")["add_labels"] == ["P1"])

# ---------- tools/file.py: the one filing tool runs stage 1
def run_file(argv, flag="on", pool="[]", measured="off"):
    os.environ["HYGIENE_INTAKE_RULES"] = flag; os.environ["HYGIENE_MEASURED"] = measured; os.environ["HYGIENE_VALUE_GATE"] = "off"   # #5716 has its own test
    calls = []
    def g(args, **kw):
        calls.append(list(args)); a = " ".join(args)
        out = json.dumps({"number": 56, "html_url": "https://x/issues/56"}) if "POST" in args else pool
        return subprocess.CompletedProcess(args, 0, out, "")
    F.gh = g
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()): rc = F.main(argv)
    return rc, calls, err.getvalue()
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", "no line here\n" + "word " * 30 + "\n## Acceptance\n- [ ] it works"])
check("file.py: no never-done line, nothing is filed, exit 2", rc == 2 and "If never done:" in err and not any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", GOOD, "--label", "P2"])
post = [c for c in calls if "POST" in c]
check("file.py: with the line it files, the body carries the card", rc == 0 and post and any("<!-- card -->" in x for x in post[-1]), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy job hides upload errors again", "--body", GOOD, "--label", "P2"],
                          pool=json.dumps([{"number": 4100, "title": "Deploy job hides upload errors", "state": "closed"}]))
check("file.py: a near-same closed task is refused, nothing filed", rc == 2 and "#4100" in err and not any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", "no line\n## Acceptance\n- [ ] it works", "--label", "P2"], flag="log")
check("file.py: in log mode it files as today", rc == 0 and any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", "no line\n## Acceptance\n- [ ] it works", "--label", "P2"], flag="off")
check("file.py: switch off = exactly as before (no card, no refusal)", rc == 0 and not any("<!-- card -->" in x for c in calls for x in c), (rc, err))
os.environ.pop("HYGIENE_INTAKE_RULES", None)
rc, calls, err = run_file(["question", "--title", "Q", "--body", "b", "--why", "בדיקה", "--keep", "judgment"], flag="on")
check("file.py: a question or a PR is never touched by stage 1", rc == 0 and not any("<!-- card -->" in x for c in calls for x in c), (rc, err))

# ---------- #4916: an agent's factory issue names a measured problem (flag `measured`, lands on)
os.environ.pop("HYGIENE_MEASURED", None)
FAC = ["area:factory", "creator:agent", "P2"]
NO_M = "refused, nothing filed: an agent files a factory issue"
check("#4916: no Measured line = refused", TH.measured_refusal(FAC, "agent", GOOD, "Deploy errors").startswith(NO_M))
check("#4916: a Measured line with a count passes", TH.measured_refusal(FAC, "agent", GOOD + "\nMeasured: 7 of 20 runs failed on 19 Dec\n") == "")
check("#4916: a Measured line with an issue ref passes, bold too", TH.measured_refusal(FAC, "agent", "**Measured:** see #1234\n" + GOOD) == "")
check("#4916: the existing Evidence field counts", TH.measured_refusal(FAC, "agent", "- Evidence: run 1797745665 failed\n" + GOOD) == "")
check("#4916: a Measured line with no number is no line", TH.measured_refusal(FAC, "agent", "Measured: it feels slow\n" + GOOD) != "")
check("#4916: a number elsewhere in the body is not enough", TH.measured_refusal(FAC, "agent", GOOD + "\nWe saw 30% more runs.\n") != "")
for lab in ("owner-order", "owner-reported", "owner-now", "P0", "main-red", "followup", "goal", "needs-triage"):
    check(f"#4916: {lab} is never refused", TH.measured_refusal([*FAC, lab], "agent", GOOD) == "", lab)
for who in ("owner", "alarm", "health", "canary", "followup", "main-red", "diagnosis", "groom"):
    check(f"#4916: creator {who} is never refused", TH.measured_refusal(FAC, who, GOOD) == "", who)
check("#4916: a money (hands-off) task is never refused", TH.measured_refusal([*FAC, "money"], "agent", GOOD, "Paid API cap") == "")
check("#4916: only area:factory is checked (credit, game, console pass)", all(TH.measured_refusal(["creator:agent", "P2", a], "agent", GOOD) == "" for a in ("area:credit", "area:game", "area:console")))
import goal as GL
kids = GL.split_plan(77, [{"title": "Speed up the runner", "role": "worker", "acceptance": ["it is faster (test_x.py)"]}, {"title": "Check it", "role": "executor", "acceptance": ["ran"]}])
check("#4916: every child of an owner goal passes the rule", kids and all(TH.measured_refusal([*k["labels"], *FAC], "agent", k["body"], k["title"]) == "" for k in kids), kids)
_old = TH.strip_card; TH.strip_card = lambda b: 1 / 0
err = io.StringIO()
with contextlib.redirect_stderr(err): r = TH.measured_refusal(FAC, "agent", GOOD)
TH.strip_card = _old
check("#4916: a fault in the check passes with a stderr line", r == "" and "measured check failed" in err.getvalue(), err.getvalue())
os.environ["HYGIENE_MEASURED"] = "off"; check("#4916: flag off = never refused", TH.measured_refusal(FAC, "agent", GOOD) == ""); os.environ.pop("HYGIENE_MEASURED")
check("#4916: the flag lands on", __import__("hygiene_flags").FLAGS.get("measured") == "on")
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", GOOD, "--label", "P2", "--area", "factory"], measured="on")
check("#4916 file.py: an agent factory issue without Measured is refused, nothing filed, exit 2", rc == 2 and NO_M in err and not any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", GOOD + "Measured: 3 of 5 deploys failed (runs 11, 12, 14)\n", "--label", "P2", "--area", "factory"], measured="on")
check("#4916 file.py: with a Measured line it files", rc == 0 and any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", GOOD, "--label", "P2", "--area", "factory", "--creator", "owner"], measured="on")
check("#4916 file.py: the owner's issue files without it", rc == 0 and any("POST" in c for c in calls), (rc, err))
rc, calls, err = run_file(["issue", "--title", "Deploy errors are swallowed", "--body", GOOD, "--label", "P2", "--area", "factory"], measured="off")
check("#4916 file.py: flag off files as before", rc == 0 and any("POST" in c for c in calls), (rc, err))
os.environ.pop("HYGIENE_MEASURED", None)

# ---------- stage 2: before a worker starts
def facts(**kw): return {"state": "open", **kw}
OLD = 3 * 86400
def pre(labels=("creator:followup", "pack", "P2"), age=OLD, group="ordinary", f=None, body=GOOD, mode="on"):
    return TH.prestart(issue(7, body=body, labels=labels, age=age), group, f if f is not None else facts(), NOW, mode=mode)
check("stage 2: a small, recent, clear task just starts", pre()["action"] == "start")
a = pre(f=facts(merged_fix=[4100]))
check("rule 12: already done (a merged PR) -> a full check, never a close by itself", a["action"] == "full-check" and "4100" in a["why"], a)
a = pre(f=facts(cited={"tools/gone.py": False}))
check("rule 12: its cited files are gone -> a full check", a["action"] == "full-check", a)
a = pre(f=facts(open_pr=True, merged_fix=[]))
check("rule 12: an open PR is a resume: it starts", a["action"] == "start", a)
check("stage 2 never returns a close", all(pre(f=f)["action"] != "close" for f in (facts(state="closed"), facts(merged_fix=[1]), facts(still_true=False))))
check("a big task gets the two-AI full check", pre(labels=("pack", "P2", "effort:high"))["action"] == "full-check")
check("an old task gets the two-AI full check", pre(age=90 * 86400)["action"] == "full-check")
check("a doubtful task (the world changed since its last look) gets the full check", pre(f=facts(fp_changed=True))["action"] == "full-check")
a = pre(labels=("pack", "P3", "effort:high"))
check("rule 30: high effort and P3 -> shrink or shelve before any worker starts", a["action"] == "shrink-or-shelve", a)
a = pre(labels=("pack", "P3", "effort:xhigh"))
check("rule 30: xhigh counts as high effort", a["action"] == "shrink-or-shelve", a)
check("rule 30: P3 with low effort is not touched", pre(labels=("pack", "P3", "effort:low"))["action"] == "start")
check("rule 30: P2 with high effort is only a big task (full check)", pre(labels=("pack", "P2", "effort:high"))["action"] == "full-check")
a = pre(labels=("pack", "P3", "effort:high", "owner-order"), group="owner")
check("rule 30 limit: the owner's task is ASKED first, never shrunk by script", a["action"] == "ask-owner", a)
a = pre(labels=("pack", "P3", "effort:high", "money"), group="hands-off")
check("rule 30 limit: money, privacy, secrets and kid-safety are looked at only, never shelved", a["action"] == "full-check" and not a.get("shelve"), a)
check("a shelved task is left alone", pre(labels=("pack", "P3", "effort:high", "someday"))["action"] == "start")
check("mode off: stage 2 does nothing", pre(labels=("pack", "P3", "effort:high"), mode="off")["action"] == "start")

# ---------- the hook: the pick (hygiene_hooks.refuse) queues for the groomer and holds, for 30 minutes at most
def hook(mode, groom="on", labels=("pack", "P3", "effort:high", "creator:followup", "ready-for-agent"), age=OLD, now=NOW):
    r = Path(tempfile.mkdtemp(prefix="th-hook-")); K.flags(groom=groom, prestart_rules=mode, start_gate="off")
    iss = issue(7, body=GOOD, labels=labels, age=age)
    HH.IO.clear(); HH.IO.update({"runs": str(r), "root": lambda: tempfile.gettempdir()})
    TH.IO.clear(); TH.IO.update({"runs": str(r), "facts": lambda n, i: facts()})
    TH.begin_pass([iss], now, runs=r)
    return r, TH.refuse(7, now)
r, held = hook("on")
check("hook on: the task is queued for the groomer with the reason", "7" in G._read(r / G.STATE, {}).get("queue", {}) and "rule 30" in G._read(r / G.STATE, {})["queue"]["7"]["why"], G._read(r / G.STATE, {}))
check("hook on: the pick waits for the groomer", held is True)
r, held = hook("on", groom="off")
check("hook on, groom off: nothing would judge it, so the task is not held", held is False)
r, held = hook("log")
check("hook log: only the would-be is logged, nothing queued, nothing held", held is False and not G._read(r / G.STATE, {}).get("queue") and (r / TH.LOG).exists())
r, held = hook("off")
check("hook off: nothing happens", held is False and not (r / TH.LOG).exists())
r, held = hook("on", labels=("pack", "P2", "creator:followup", "ready-for-agent"))
check("hook on: a plain task starts at once", held is False)
r, held = hook("on")
TH.begin_pass([issue(7, body=GOOD, labels=("pack", "P3", "effort:high", "creator:followup", "ready-for-agent"), age=OLD)], NOW + TH.HOLD_S + 5, runs=r)
check("the hold ends after 30 minutes even if the groomer never came", TH.refuse(7, NOW + TH.HOLD_S + 5) is False)
r, held = hook("on", labels=("pack", "P3", "effort:high", "owner-order", "ready-for-agent"))
check("hook on: the owner's task is queued as a question for him (groomer turns a shelf of his task into one)", "7" in G._read(r / G.STATE, {}).get("queue", {}) and "owner" in G._read(r / G.STATE, {})["queue"]["7"]["why"], G._read(r / G.STATE, {}))

# ---------- stage 2 also updates the task text (the card, just before a worker starts)
gh = FakeGH([issue(7, body=TH.with_card(GOOD, POOL), labels=("pack", "P2", "ready-for-agent"))])
body = TH.prepare(7, gh.issues[7], {"related": [4100], "tried": "worker 1 failed: cache"}, gh=lambda *a, **k: gh(list(a), input=k.get("input")))
check("prepare: the card gets the new lines and the body is edited once", body and "worker 1 failed" in gh.issues[7]["body"] and sum(1 for c in gh.calls if c[0][1] == "edit") == 1, gh.calls)
before = gh.issues[7]["body"]
TH.prepare(7, gh.issues[7], {"related": [4100], "tried": "worker 1 failed: cache"}, gh=lambda *a, **k: gh(list(a), input=k.get("input")))
check("prepare: nothing changed = no edit", gh.issues[7]["body"] == before and sum(1 for c in gh.calls if c[0][1] == "edit") == 1)

# ---------- the pick also refreshes the card (mode on), once per text
gh = FakeGH([issue(8, body=TH.with_card(GOOD.replace("See #4100.", "See #4100 and #4200."), POOL), labels=("pack", "P2", "creator:followup", "ready-for-agent"),
                   comments=[{"body": "RESULT: STUCK tests need the cache", "createdAt": "x"}])])
r = Path(tempfile.mkdtemp(prefix="th-prep-")); K.flags(groom="off", prestart_rules="on", start_gate="off")
TH.IO.clear(); TH.IO.update({"runs": str(r), "facts": lambda n, i: facts(), "gh": lambda *a, **k: gh(list(a), input=k.get("input"))})
TH.begin_pass([gh.issues[8]], NOW, runs=r)
check("the pick of a plain task starts and the card learns the failed attempt and the related task", TH.refuse(8, NOW) is False and "#4200" in gh.issues[8]["body"] and "STUCK" in gh.issues[8]["body"], gh.issues[8]["body"][-400:])
n_edits = sum(1 for c in gh.calls if c[0][1] == "edit")
TH.begin_pass([gh.issues[8]], NOW + 60, runs=r); TH.refuse(8, NOW + 60)
check("the second pick of the same text edits nothing", sum(1 for c in gh.calls if c[0][1] == "edit") == n_edits == 1, gh.calls)
gh = FakeGH([issue(9, body=GOOD, labels=("pack", "P1", "money", "creator:followup", "ready-for-agent"))])
TH.IO["gh"] = lambda *a, **k: gh(list(a), input=k.get("input")); TH.begin_pass([gh.issues[9]], NOW, runs=r); TH.refuse(9, NOW)
check("a money / privacy task's text is never edited by the pick", not any(c[0][1] == "edit" for c in gh.calls))

# ---------- the switches
import hygiene_flags as HF
check("the switches exist and land as log (nothing refused until the orchestrator turns them on)", HF.FLAGS.get("intake-rules") == "log" and HF.FLAGS.get("prestart-rules") == "log")

if fails:
    print("FAIL:\n- " + "\n- ".join(fails)); sys.exit(1)
print("ok test_task_hygiene")
