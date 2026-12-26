"""#4119 PC-setting class of the script gate: ONE narrow class (registry kind `pc-setting`) may run through script_gate after the independent approver:
an allowlist of the three reviewed scripts pinned by file hash (3765, 2596, 1890); any other file or changed byte is refused; and the whole class is refused
while CLAUDE.md on main lacks the #4119 wording. A DENY mark stays until the script content changes.
Run: python3 tools/runner/test_pc_setting.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(TOOLS))
T = Path(tempfile.mkdtemp(prefix="pcset-test-")); os.environ["RUNNER_RUNS"] = str(T / "runs")
import script_gate as G
import pc_setting as PC
RULE_ON = "x " + PC.RULE_MARK + " y"; PC.main_claude_md = lambda: RULE_ON      # main carries the #4119 wording (the off state is tested in 2b)
import owner_run as OR
SCR = TOOLS / "owner_scripts"
import sys as _sys; _sys.path.insert(0, str(SCR)); from _registry import load as _load_registry   # #5281: one file per script
REG = _load_registry(SCR / "registry")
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
def cfg(text=CFG, key="governor_week_stop", **kw): return mk("3765_week_stop_100.py", text, scope="runner-config", config_key=key, **kw)
def tsk(text=TASK, task="recover", **kw): return mk("1890_recover_task.py", text, scope="own-task", task=task, **kw)
def never(p, word=""):
    why = G.eligible(p); assert why.startswith("never:") and word.lower() in why.lower(), (why, word); return why

# 1. the three pending scripts of the issue are in the class and pass the static gate (needs the approver next)
for sid, fn in (("3765", "3765_week_stop_100.py"), ("2596", "2596_fast_local.py"), ("1890", "1890_recover_task.py")):
    e = next(x for x in REG if x["id"] == sid)
    assert e["kind"] == "pc-setting" and e["reason"].strip() and e["scope"] in ("runner-config", "own-task"), e
    assert G.eligible(SCR / fn) == "", (fn, G.eligible(SCR / fn)); assert G.todo_label(SCR / fn) == "auto-run if approved"
assert sorted(e["id"] for e in REG if e.get("kind") == "pc-setting") == ["1890", "2596", "3765"]     # nobody else slipped into the class
assert OR.problems(REG) == [], OR.problems(REG)

# 2. the allowlist: other file / changed content / fourth script refused; owner-only copies stay owner-only
for sid in ("reviews_to_plan", "2425", "2456", "3295", "3385", "4149", "2886", "2799", "2634", "1837", "2067", "2807", "1881", "talk_rule"):
    e = next(x for x in REG if x["id"] == sid); assert e["kind"] == "owner-only", sid; never(SCR / e["file"], "owner-only")
never(cfg(CFG + "\n"), "hash"); never(cfg(CFG.replace("1", "2", 1)), "hash")                        # ONE changed byte
never(tsk(TASK + " "), "hash"); never(tsk(TASK.replace("a", "b", 1)), "hash")
never(cfg(CFG.replace("governor_week_stop", "fast_local"), key="fast_local"), "hash")           # a clean variant is a different script
never(mk("4th_script.py", CFG, scope="runner-config", config_key="governor_week_stop"), "reviewed")  # a fourth script (even with identical content under another name)
never(mk("c.py", CFG, scope="runner-config", config_key="governor_week_stop"), "reviewed")
# the registry entry of a pinned file: scope, reason, secret, kind
FN = "3765_week_stop_100.py"; DATA = CFG.encode()
def pin(**kw): return PC.refusal(DATA, dict({"file": FN, "scope": "runner-config", "reason": "r"}, **kw), RULE_ON)
assert pin() == ""
assert "scope" in pin(scope=None) and "scope" in pin(scope="x") and "reason" in pin(reason="") and "secret" in pin(secret=True) and "scope" in pin(scope="own-task")
# no kind pc-setting = not the class prompt: the general approver judges what it does (#5726), with money and settings among its hard stops, and its DENY is the owner's card
_p = mk(FN, CFG, kind="agent", scope="runner-config", config_key="governor_week_stop"); _seen = []; _cards = []
_r = G.review(_p, "w", approver=lambda t: _seen.append(t) or "VERDICT: DENY money or a paid limit", home=T / "home", card=lambda t, why, s: _cards.append(why))
assert _r["status"] == "owner_card" and _cards == ["money or a paid limit"] and len(_seen) == 1 and "PC-setting class" not in _seen[0], _r
assert "- money or a paid limit" in _seen[0] and "- permissions or settings" in _seen[0] and "not run yet" in _seen[0]
never(mk(FN, CFG, kind="owner-only", reason="settings", scope="runner-config", config_key="governor_week_stop"), "owner-only")
# the other script rules still apply to the pinned files (a pinned file cannot lose them: the hash would change), the gate keeps checking them
assert all(re.search(rx, CFG, re.I) for _, rx in G.RULES)
print("ok #4119 class refusals")

# 2b. gate and CLAUDE.md rule never take effect separately: main without the wording = the whole class refused; with it = allowed
for fn in ("3765_week_stop_100.py", "2596_fast_local.py", "1890_recover_task.py"):
    assert G.eligible(SCR / fn, claude_md="the old line: settings") .startswith("never:") and "CLAUDE.md" in G.eligible(SCR / fn, claude_md=""), fn
    assert G.eligible(SCR / fn, claude_md=RULE_ON) == "", fn
cm = []; r = G.review(SCR / FN, "w", approver=lambda p: cm.append(p) or "VERDICT: APPROVE ok", home=T / "home", card=card, claude_md="old wording")
assert r["status"] == "owner_card" and not cm, r                                                # never reaches the approver
assert PC.refusal(DATA, {"file": FN, "scope": "runner-config", "reason": "r"}, "... pc-setting ...").startswith("the #4119 wording"), "a bare word must be refused"   # RULE_MARK is the exact new sentence
import approver as AP
assert "approval rules" in AP.needs_owner([{"path": "tools/runner/pc_setting.py", "status": "modified"}]), "pc_setting.py is an approval path: the owner decides"
orig = PC.main_claude_md; PC.main_claude_md = lambda: "old wording"; assert G.eligible(SCR / FN).startswith("never:"); PC.main_claude_md = lambda: RULE_ON; assert G.eligible(SCR / FN) == ""; PC.main_claude_md = orig
PC.main_claude_md = orig; PC.main_claude_md = lambda: RULE_ON
print("ok #4119 rule/gate together")

# 3. the gate: an approved pc-setting script runs only after the independent approver; the approver is told the class; DENY / unsure = card
calls = []
def approve(p): calls.append(p); return "VERDICT: APPROVE one local runner key, backup and undo"
def deny(p): return "VERDICT: DENY more than it says"
real = SCR / "3765_week_stop_100.py"
cards.clear(); rev = G.review(real, "w", approver=approve, home=T / "home", card=card)
assert rev["status"] == "approved" and not cards, rev
assert "pc-setting" in calls[0] and "runner-config" in calls[0] and "governor_week_stop" in calls[0] and "CHECK:" in calls[0], calls[0][:300]
assert "PC-setting class" in calls[0] and "HARD STOPS" not in calls[0]                # the class has its own, stricter prompt
a = [json.loads(l) for l in (T / "home" / "script_gate.jsonl").read_text().splitlines()]; assert a[-1]["verdict"] == "APPROVE" and "pc-setting" in a[-1]["note"], a[-1]
cards.clear(); r = G.review(real, "w", approver=deny, home=T / "home", card=card); assert r["status"] == "owner_card" and len(cards) == 1
r = G.review(real, "w", approver=lambda p: "looks fine", home=T / "home", card=card); assert r["status"] == "owner_card"
# a refused (never) script never reaches the approver: the card comes at once
calls.clear(); cards.clear(); r = G.review(cfg(CFG + "\n"), "w", approver=approve, home=T / "home", card=card)
assert r["status"] == "owner_card" and not calls and cards and "owner only" in cards[0], (r, cards)
# run_reviewed: a script changed after review is refused (hash), and the class check runs again on the run path through request()
p = mk(FN, CFG, scope="runner-config", config_key="governor_week_stop"); rev = G.review(p, "w", approver=approve, home=T / "home", card=card); assert rev["status"] == "approved"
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
# a script the gate refused once is shown to the owner as owner-only (the mark goes only when the file content changes, see below)
import hashlib
hd = T / "ohome"; hd.mkdir(); OR.mark_gate_refused("3765_week_stop_100.py", "old refusal", folder=hd, head=hashlib.sha256((SCR / "3765_week_stop_100.py").read_bytes()).hexdigest())
assert OR.effective([good], {}, OR.read_refused(hd))[0]["kind"] == "owner-only"
# a DENY stays until the script content changes: an approval or a retry never clears the mark of the same hash
assert not hasattr(OR, "clear_gate_refused")
fh = hd / "h"; fh.mkdir(); import hashlib
real_hash = hashlib.sha256((SCR / "3765_week_stop_100.py").read_bytes()).hexdigest()
OR.mark_gate_refused("3765_week_stop_100.py", "DENY x", folder=fh, head=real_hash)
cards.clear(); r = G.review(SCR / "3765_week_stop_100.py", "w", approver=approve, home=T / "home", card=card); assert r["status"] == "approved"      # a later approval ...
G.review(SCR / "3765_week_stop_100.py", "w", approver=approve, home=T / "home", card=card)                                                      # ... and a retry
assert "3765_week_stop_100.py" in OR.read_refused(fh), "an approval or retry must not clear the mark of the same hash"
OR.mark_gate_refused("3765_week_stop_100.py", "again", folder=fh, head=real_hash); assert "3765_week_stop_100.py" in OR.read_refused(fh)
hs = fh / "gate_refused_hash.json"; hs.write_text(json.dumps({"3765_week_stop_100.py": "0" * 64})); assert OR.read_refused(fh) == {}       # the content changed: the mark is gone
# #4196: the hash binding holds for EVERY gate-refused script (kind agent too): a changed script is a new script and gets a fresh approver review
ag = next(e["file"] for e in REG if e.get("kind", "agent") == "agent" and (SCR / e["file"]).is_file())
fa = hd / "a"; fa.mkdir(); OR.mark_gate_refused(ag, "DENY y", folder=fa, head=hashlib.sha256((SCR / ag).read_bytes()).hexdigest()); assert ag in OR.read_refused(fa)
(fa / "gate_refused_hash.json").write_text(json.dumps({ag: "0" * 64})); assert ag not in OR.read_refused(fa)
# #4196: an old mark with no hash entry (made before #4119) on a pinned pc-setting script is dropped once: its content was re-reviewed and re-marked under #4119;
# an old hashless mark on any other script stays (fail-safe), and a new refusal of the pinned script is recorded again with its hash
fo = hd / "old"; fo.mkdir(); (fo / "gate_refused.json").write_text(json.dumps({"1890_recover_task.py": "old DENY", ag: "old DENY"}))
assert OR.read_refused(fo) == {ag: "old DENY"}, OR.read_refused(fo)
e1890 = next(x for x in REG if x["id"] == "1890"); assert OR.effective([e1890], {}, OR.read_refused(fo))[0]["kind"] == "pc-setting"
assert OR.mark_gate_refused("1890_recover_task.py", "new DENY", folder=fo, head="1" * 64) and "1890_recover_task.py" in json.loads((fo / "gate_refused.json").read_text())
assert json.loads((fo / "gate_refused_hash.json").read_text())["1890_recover_task.py"] == "1" * 64
fb = hd / "bad"; fb.mkdir(); (fb / "gate_refused.json").write_text(json.dumps({"1890_recover_task.py": "old DENY"})); (fb / "gate_refused_hash.json").write_text("{not json")
assert OR.read_refused(fb) == {"1890_recover_task.py": "old DENY"}, "a bad hash file keeps every mark (fail-safe)"
# #4196: permission words in a config key, and a real permissions script (1858 allow rules), stay out of the class
bad("config_key", config_key="perm_level"); bad("config_key", config_key="allow_list"); bad("config_key", config_key="deny_rules")
never(SCR / "1858_allow_rules.py", "owner-only")
never(mk("1858_allow_rules.py", (SCR / "1858_allow_rules.py").read_text(encoding="utf-8"), scope="runner-config", config_key="governor_week_stop"), "reviewed")   # relabelled pc-setting: not pinned
print("ok #4119 registry")

# 5. the three scripts do not say any more that agents never run them
for fn in ("3765_week_stop_100.py", "2596_fast_local.py", "1890_recover_task.py"):
    head = (SCR / fn).read_text(encoding="utf-8")[:900]
    assert "Agents never run it" not in head and "script_gate" in head and "4119" in head, fn

# 6. the owner script for the CLAUDE.md wording: today's wording forbids these runs ('settings'); the script changes words only, fits the size cap, never edits CLAUDE.md itself
import importlib.util
sp = importlib.util.spec_from_file_location("o4119", SCR / "4119_pc_setting_rule.py"); O = importlib.util.module_from_spec(sp); sp.loader.exec_module(O)
text = (TOOLS.parent / "CLAUDE.md").read_text(encoding="utf-8")
assert O.MARK == PC.RULE_MARK
# #4196: the new wording keeps the real paths (under tools/) and says the class is NONE of the never-list, not an exception to it
assert "except" not in O.MARK and "none of these" in O.MARK, O.MARK
assert all("`tools/owner_scripts/" in new_ for _, new_ in O.REPO if "TEMPLATE.py" in new_) and not any("`owner_scripts/" in r for _, r in O.REPO)
if O.MARK in text: print("CLAUDE.md already holds the #4119 rule")
else:
    new, err = O.apply(text); assert not err and len(new) <= O.CAP and O.MARK in new and "pc-setting" in new, err
    assert new.count("never auto-run") == 1 and "wording_gate.py" in new and "money" in new and "privacy" in new and "force pushes" in new    # hard stops stay in the sentence
    assert O.apply(new)[1], "applied twice must be refused or no-op"
    assert O.MARK == PC.RULE_MARK and O.MARK in new, "the script marker is the gate marker"
    d = O.unified(text, new); assert d.startswith("--- a/CLAUDE.md") and d.count("\n-") >= 1
r = os.popen(f'{sys.executable} "{SCR / "4119_pc_setting_rule.py"}" --nope 2>&1').read(); assert "unrecognized" in r or "error" in r
print("ok #4119 owner script")
