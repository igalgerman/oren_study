"""#4119 PC-setting class of the script gate: ONE narrow class (registry kind `pc-setting`) may run through script_gate after the independent approver:
  scope runner-config = ONE key of the local runner config (tools/runner/config.local.toml); scope own-task = one of OUR OWN Windows scheduled tasks.
Nothing else gets looser: keys, permissions, Claude settings, privacy, deletes, money, instruction text, force pushes stay refused; in doubt = refused.
Run: python3 tools/runner/test_pc_setting.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(TOOLS))
T = Path(tempfile.mkdtemp(prefix="pcset-test-")); os.environ["RUNNER_RUNS"] = str(T / "runs")
import script_gate as G
import owner_run as OR
SCR = TOOLS / "owner_scripts"
REG = json.loads((SCR / "registry.json").read_text(encoding="utf-8"))["scripts"]
CFG = (SCR / "3765_week_stop_100.py").read_text(encoding="utf-8")      # a real runner-config script
TASK = (SCR / "1890_recover_task.py").read_text(encoding="utf-8")      # a real own-task script
cards = []
def card(title, reason, script): cards.append(reason)

def mk(name, text, **entry):
    """A script in its own temp folder with its own registry.json (the gate reads the registry next to the script)."""
    d = Path(tempfile.mkdtemp(dir=T)); (d / name).write_text(text, encoding="utf-8")
    e = {"id": "t", "file": name, "status": "pending", "kind": "pc-setting", "reason": "test", "added": "2026-12-14T00:00:00Z"}; e.update(entry)
    e = {k: v for k, v in e.items() if v is not None}
    (d / "registry.json").write_text(json.dumps({"scripts": [e]}), encoding="utf-8"); return d / name
def cfg(text=CFG, key="governor_week_stop", **kw): return mk("c.py", text, scope="runner-config", config_key=key, **kw)
def tsk(text=TASK, task="recover", **kw): return mk("k.py", text, scope="own-task", task=task, **kw)
def never(p, word=""):
    why = G.eligible(p); assert why.startswith("never:") and word.lower() in why.lower(), (why, word); return why

# 1. the three pending scripts of the issue are in the class and pass the static gate (needs the approver next)
for sid, fn in (("3765", "3765_week_stop_100.py"), ("2596", "2596_fast_local.py"), ("1890", "1890_recover_task.py")):
    e = next(x for x in REG if x["id"] == sid)
    assert e["kind"] == "pc-setting" and e["reason"].strip() and e["scope"] in ("runner-config", "own-task"), e
    assert G.eligible(SCR / fn) == "", (fn, G.eligible(SCR / fn)); assert G.todo_label(SCR / fn) == "auto-run if approved"
assert sorted(e["id"] for e in REG if e.get("kind") == "pc-setting") == ["1890", "2596", "3765"]     # nobody else slipped into the class
# the same class with another key, or a clean copy, still passes (the class is a rule, not a file name)
assert G.eligible(cfg(CFG.replace("governor_week_stop", "fast_local"), key="fast_local")) == ""
assert OR.problems(REG) == [], OR.problems(REG)

# 2. the REFUSED kinds (one test each); the real registry entries of these stay owner-only
for sid in ("reviews_to_plan", "2425", "2456", "3295", "3385", "4149", "2886", "2799", "2634", "1837", "2067", "2807", "1881", "talk_rule"):
    e = next(x for x in REG if x["id"] == sid); assert e["kind"] == "owner-only", sid; never(SCR / e["file"], "owner-only")
# money / limits: a money-named key (even if the registry says so), and money words in the code
for k in ("reviews_to_plan", "api_credit_budget", "monthly_billing", "plan_limit_paid", "spend_cap"): never(cfg(CFG.replace("governor_week_stop", k), key=k))
never(cfg(CFG + "\n# x\nBILLING = 1\nprint(BILLING)\n", ), "money")
# keys / secrets
for k in ("auth_token", "api_key", "secret_value", "password"): never(cfg(CFG.replace("governor_week_stop", k), key=k))
never(cfg(CFG + "\nprint(token)\n"), "secret"); never(cfg(CFG + "\nprint('the password is', pw)\n"), "secret")
never(cfg(CFG, secret=True), "secret"); never(tsk(secret=True), "secret")
# permissions / Claude settings / instruction text: another file than the local runner config, in the constants or in the code
for path in ("tools/runner/config.toml", ".claude/settings.json", "CLAUDE.md", "tools/runner/config.local.toml.bak", "../config.local.toml"):
    never(cfg(CFG.replace('"tools/runner/config.local.toml"', repr(path))))
never(cfg(CFG + '\nopen("CLAUDE.md", "w").write("x")\n')); never(cfg(CFG + '\n(root / "CLAUDE.md").write_text("x")\n'))
never(cfg(CFG + '\nloc.with_name("settings.json").write_text("{}")\n')); never(cfg(CFG + '\nX = "permissions.allow"\n'), "settings")
never(cfg(CFG + '\nHOME_CLAUDE = ".claude/settings.local.json"\n'), "settings")
# the key must be the one the registry names, and a plain lower-case name
never(cfg(CFG, key="fast_local"), "key")
never(cfg(CFG.replace('"governor_week_stop"', '"Governor-Week"'), key="Governor-Week"))
# privacy
never(cfg(CFG + "\nKID = kid_name\n"), "privacy"); never(cfg(CFG + "\nX = 'playlog'\n"), "privacy")
# deletes / force push / anything else that runs or leaves the file
never(cfg(CFG + "\nimport shutil\nshutil.rmtree(bak)\n")); never(cfg(CFG + "\nimport os\nos.remove(loc)\n")); never(cfg(CFG + "\nbak.unlink()\n"))
never(cfg(CFG + "\nPath('x').unlink(missing_ok=True)\n")); never(cfg(CFG + "\nloc.rename(bak)\n")); never(cfg(CFG + "\nloc.replace(bak)\n"))
never(cfg(CFG + '\nsubprocess.run(["git", "push", "--force"])\n')); never(cfg(CFG + '\nsubprocess.run(["curl", "http://x"])\n'))
never(cfg(CFG + '\nsubprocess.run(["git", "reset", "--hard"])\n')); never(cfg(CFG + '\nsubprocess.Popen("calc", shell=True)\n'))
for bad in ("import os", "import shutil", "import urllib.request", "import socket", "import ctypes", "from os import system", "import importlib"): never(cfg(CFG + "\n" + bad + "\n"), "import")
for bad in ('eval("1")', 'exec("1")', '__import__("os")', 'open("x", "w")', 'compile("1", "x", "exec")'): never(cfg(CFG + "\n" + bad + "\n"))
# a write that is not the config, its backup or the backup folder
never(cfg(CFG + '\n(root / "x.txt").write_text("x")\n')); never(cfg(CFG + '\nPath.home().joinpath("x").write_text("x")\n'))
# the class needs ALL the other script rules too (backup, undo, --check, strict flags, 'Nothing changed')
for old, new, word in (("backup", "xx", "backup"), ("undo", "xx", "undo"), ("allow_abbrev=False", "allow_abbrev=True", "flag"), ("Nothing changed", "xx", "nothing")):
    why = G.eligible(cfg(re.sub(old, new, CFG, flags=re.I))); assert word in why.lower(), (old, why)
assert "--check" in G.eligible(cfg(CFG.replace('"--check"', '"--dry"')))
# class / scope must be explicit: no scope, a wrong scope, an agent-kind copy, an owner-only copy, an unknown task
never(mk("c.py", CFG, config_key="governor_week_stop"), "scope"); never(mk("c.py", CFG, scope="anything", config_key="governor_week_stop"), "scope")
never(mk("c.py", CFG, kind="agent", scope="runner-config", config_key="governor_week_stop"))        # no kind pc-setting = nothing looser than today
never(mk("c.py", CFG, kind=None, scope="runner-config", config_key="governor_week_stop"))
never(mk("c.py", CFG, kind="owner-only", reason="settings", scope="runner-config", config_key="governor_week_stop"), "owner-only")
never(cfg(CFG, reason=""), "reason"); never(mk("c.py", CFG, scope="runner-config", config_key="governor_week_stop", reason=None), "reason")
# a runner-config script may not declare the own-task scope and the other way round
never(mk("c.py", CFG, scope="own-task", task="recover", config_key=None)); never(mk("k.py", TASK, scope="runner-config", config_key="governor_week_stop"))
# own-task: only OUR task, only query / create of it, nothing else
import recover as RC
never(tsk(TASK.replace(RC.TASK, "Windows Update"), task="recover"), "task")                      # the script names a task that is not ours
never(tsk(TASK.replace(RC.TASK, "Windows Update"), task="Windows Update"), "task")
never(tsk(TASK, task="Windows Update"), "task")                                    # registry names a task that is not ours
never(tsk(TASK + '\nrun(["schtasks", "/Delete", "/TN", TASK, "/F"])\n')); never(tsk(TASK + '\nX = "schtasks /Delete /TN x"\n'))
never(tsk(TASK + '\nrun(["powershell", "-c", "x"])\n')); never(tsk(TASK + '\nX = "/RU SYSTEM"\n')); never(tsk(TASK + '\nrun(["reg", "add", "HKLM"])\n'))
never(tsk(TASK + '\nrun(["schtasks", "/Create", "/TN", "Other", "/TR", "x"])\n')); never(tsk(TASK + '\nsubprocess.run(["net", "user"])\n'))
never(tsk(TASK + '\nrun(["schtasks", "/Query", "/TN", "Other"])\n'))
never(tsk(TASK + '\nimport shutil\n')); never(tsk(TASK + '\nPath("x").write_text("x")\n')); never(tsk(TASK + '\n(HERE / "x").write_text("x")\n'))
never(tsk(TASK.replace("recover.install_cmd(", "recover.other_cmd(")))
never(tsk(TASK + '\nrecover.uninstall()\n'))
never(tsk(TASK + '\nprint(token)\n'), "secret"); never(tsk(TASK + '\nX = "CLAUDE.md"\n'))
print("ok #4119 class refusals")

# 3. the gate: an approved pc-setting script runs only after the independent approver; the approver is told the class; DENY / unsure = card
calls = []
def approve(p): calls.append(p); return "VERDICT: APPROVE one local runner key, backup and undo"
def deny(p): return "VERDICT: DENY more than it says"
real = SCR / "3765_week_stop_100.py"
cards.clear(); rev = G.review(real, "w", approver=approve, home=T / "home", card=card)
assert rev["status"] == "approved" and not cards, rev
assert "pc-setting" in calls[0] and "runner-config" in calls[0] and "governor_week_stop" in calls[0] and "CHECK:" in calls[0], calls[0][:300]
assert G.PROMPT.format(name="x", head="h", src="s", code=0, chk="c", args=[]) != calls[0]                # the class has its own, stricter prompt
a = [json.loads(l) for l in (T / "home" / "script_gate.jsonl").read_text().splitlines()]; assert a[-1]["verdict"] == "APPROVE" and "pc-setting" in a[-1]["note"], a[-1]
cards.clear(); r = G.review(real, "w", approver=deny, home=T / "home", card=card); assert r["status"] == "owner_card" and len(cards) == 1
r = G.review(real, "w", approver=lambda p: "looks fine", home=T / "home", card=card); assert r["status"] == "owner_card"
# a refused (never) script never reaches the approver: the card comes at once
calls.clear(); cards.clear(); r = G.review(cfg(CFG.replace("governor_week_stop", "api_credit_budget"), key="api_credit_budget"), "w", approver=approve, home=T / "home", card=card)
assert r["status"] == "owner_card" and not calls and cards and "owner only" in cards[0], (r, cards)
# run_reviewed: a script changed after review is refused (hash), and the class check runs again on the run path through request()
p = cfg(); rev = G.review(p, "w", approver=approve, home=T / "home", card=card); assert rev["status"] == "approved"
p.write_text(CFG + "\nimport os\n", encoding="utf-8"); assert G.run_reviewed(p, [], rev, home=T / "home")["status"] == "refused"
print("ok #4119 gate")

# 4. the registry rules (owner_run.problems): the class needs scope, a reason and the one key / task; the owner's command for it says "agents run it"
import shutil
SD = T / "sd"; SD.mkdir()
for fn in ("3765_week_stop_100.py", "1890_recover_task.py"): shutil.copy(SCR / fn, SD / fn)
g1 = {"id": "a", "file": "3765_week_stop_100.py", "status": "pending", "kind": "pc-setting", "scope": "runner-config", "config_key": "governor_week_stop", "reason": "r", "added": "2026-12-14T00:00:00Z"}
g2 = {"id": "b", "file": "1890_recover_task.py", "status": "pending", "kind": "pc-setting", "scope": "own-task", "task": "recover", "reason": "r", "added": "2026-12-14T00:00:00Z"}
assert OR.problems([g1, g2], SD) == [], OR.problems([g1, g2], SD)
def bad(word, **ch):
    e = {k: v for k, v in dict(g1, **ch).items() if v is not None}; got = OR.problems([e, g2], SD); assert any(word in x for x in got), (word, ch, got)
bad("scope", scope=None); bad("scope", scope="x"); bad("reason", reason=None); bad("reason", reason=" "); bad("config_key", config_key=None); bad("config_key", config_key="api_credit_budget")
bad("secret", secret=True); bad("kind", kind="whatever")
e2 = {k: v for k, v in dict(g2, task="Windows Update").items()}; assert any("task" in x for x in OR.problems([g1, e2], SD))
e2 = {k: v for k, v in g2.items() if k != "task"}; assert any("task" in x for x in OR.problems([g1, e2], SD))
good = g1
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = OR.give("3765", clip=lambda s: False)
assert rc == 1 and "script_gate.py" in buf.getvalue() and "not the owner's" in buf.getvalue(), buf.getvalue()
# a script the gate refused once is shown to the owner as owner-only; an approval clears that mark
hd = T / "ohome"; hd.mkdir(); OR.mark_gate_refused("3765_week_stop_100.py", "old refusal", folder=hd)
assert OR.effective([good], {}, OR.read_refused(hd))[0]["kind"] == "owner-only"
assert OR.clear_gate_refused("3765_week_stop_100.py", folder=hd) is True and OR.read_refused(hd) == {} and OR.clear_gate_refused("3765_week_stop_100.py", folder=hd) is False
print("ok #4119 registry")

# 5. the three scripts do not say any more that agents never run them
for fn in ("3765_week_stop_100.py", "2596_fast_local.py", "1890_recover_task.py"):
    head = (SCR / fn).read_text(encoding="utf-8")[:900]
    assert "Agents never run it" not in head and "script_gate" in head and "4119" in head, fn

# 6. the owner script for the CLAUDE.md wording: today's wording forbids these runs ('settings'); the script changes words only, fits the size cap, never edits CLAUDE.md itself
import importlib.util
sp = importlib.util.spec_from_file_location("o4119", SCR / "4119_pc_setting_rule.py"); O = importlib.util.module_from_spec(sp); sp.loader.exec_module(O)
text = (TOOLS.parent / "CLAUDE.md").read_text(encoding="utf-8")
if O.MARK in text: print("CLAUDE.md already holds the #4119 rule")
else:
    new, err = O.apply(text); assert not err and len(new) <= O.CAP and O.MARK in new and "pc-setting" in new, err
    assert new.count("never auto-run") == 1 and "wording_gate.py" in new and "money" in new and "privacy" in new and "force pushes" in new    # hard stops stay in the sentence
    assert O.apply(new)[1], "applied twice must be refused or no-op"
    d = O.unified(text, new); assert d.startswith("--- a/CLAUDE.md") and d.count("\n-") >= 1
r = os.popen(f'{sys.executable} "{SCR / "4119_pc_setting_rule.py"}" --nope 2>&1').read(); assert "unrecognized" in r or "error" in r
print("ok #4119 owner script")
