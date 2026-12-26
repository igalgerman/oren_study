"""#3990: the held owner script of the second (Google side) monthly voice block. A fake gcloud records every call.
Proves: --check only reads; nothing is run for real; the real run follows the plan, backs up first, ends with a done check; a repeat is 'already done';
the function can switch off ONLY the TTS API and only when the cost reached the budget; the role has only service-usage permissions; the script is held
(registry blocked, refuses itself in every mode) and unknown flags exit 2; no secret in the script or the design doc. Run: python3 tools/test_owner_script_3990.py"""
import base64, importlib.util, json, re, subprocess, sys, tempfile, types
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
SCRIPT = HERE / "owner_scripts" / "3990_tts_budget_stop.py"
spec = importlib.util.spec_from_file_location("owner3990", SCRIPT); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

class Fake:
    """A pretend gcloud: state of the project; every call is recorded; a failing command can be set."""
    def __init__(self, tts=True, budget=False, fn=False, fail=None, project="p-test", billing=True, cur="USD", topic=False, role=False, sa=False):
        self.tts, self.budget, self.fn, self.fail, self.project, self.billing, self.cur, self.calls = tts, budget, fn, fail, project, billing, cur, []
        self.topic, self.role, self.sa = topic, role, sa
    def __call__(self, a):
        self.calls.append(a); j = " ".join(a)
        if self.fail and self.fail in j: return 1, "boom"
        if a[:2] == ["config", "get-value"]: return 0, self.project
        if a[:2] == ["projects", "describe"]: return 0, "123456789"
        if a[:3] == ["billing", "projects", "describe"]: return 0, ("billingAccounts/AAAA-BBBB" if self.billing else "")
        if a[:3] == ["billing", "accounts", "describe"]: return 0, self.cur
        if a[:2] == ["services", "list"]: return 0, (S.API if self.tts else "")
        if a[:3] == ["billing", "budgets", "list"]: return 0, (S.BUDGET_NAME if self.budget else "") if not any("filter" in x for x in a) else ("billingAccounts/AAAA-BBBB/budgets/xyz" if self.budget else "")
        if a[:2] == ["functions", "list"]: return 0, (f"projects/{self.project}/locations/x/functions/{S.NAME}" if self.fn else "")
        if a[:3] == ["pubsub", "topics", "list"]: return 0, (f"projects/{self.project}/topics/{S.NAME}" if self.topic else "")
        if a[:3] == ["iam", "roles", "list"]: return 0, (f"projects/{self.project}/roles/{S.ROLE_ID}" if self.role else "")
        if a[:3] == ["iam", "service-accounts", "list"]: return 0, (f"{S.NAME}@{self.project}.iam.gserviceaccount.com" if self.sa else "")
        for k, att in (("pubsub topics", "topic"), ("iam roles", "role"), ("iam service-accounts", "sa")):   # create / delete change the pretend state; deleting what is gone is NOT_FOUND
            if " ".join(a[:2]) == k and a[2] == "create": setattr(self, att, True)
            if " ".join(a[:2]) == k and a[2] == "delete":
                if not getattr(self, att): return 1, "NOT_FOUND: it does not exist"
                setattr(self, att, False)
        if a[:3] == ["billing", "budgets", "create"]: self.budget = True
        if a[:2] == ["functions", "deploy"]: self.fn = True
        if a[:3] == ["billing", "budgets", "delete"]: self.budget = False
        if a[:2] == ["functions", "delete"]: self.fn = False
        return 0, ""
    writes = lambda self: [c for c in self.calls if not (c[:2] in (["config", "get-value"], ["projects", "describe"], ["services", "list"], ["functions", "list"]) or c[:3] in (["pubsub", "topics", "list"], ["iam", "roles", "list"], ["iam", "service-accounts", "list"], ["billing", "accounts", "describe"], ["billing", "projects", "describe"], ["billing", "budgets", "list"]))]

bk = Path(tempfile.mkdtemp(prefix="bk3990-"))
# --check: reads only, no backup, no write command
f = Fake(); assert S.main(check=True, run=f, backup_dir=bk / "c") == 0 and f.writes() == [] and not (bk / "c").exists(), f.writes()
# real run: backup first, the seven steps in order, scoped to the project, done check
f = Fake(); assert S.main(run=f, backup_dir=bk / "a") == 0
w = f.writes(); assert len(w) == 7 and [c[0] for c in w] == ["services", "pubsub", "iam", "iam", "projects", "functions", "billing"], w
assert json.loads((bk / "a" / "state-before.json").read_text())["project"] == "p-test"
b = " ".join(w[6]); assert "--budget-amount=1USD" in b and "--calendar-period=month" in b and "--filter-projects=projects/123456789" in b and "percent=1.0" in b and "--billing-account=AAAA-BBBB" in b, b
assert not any(c[:2] == ["services", "disable"] for c in w), "the install never switches anything off"
role = " ".join(w[2]); assert f"--permissions={S.ROLE_PERMS}" in role and all(p.startswith("serviceusage.") for p in S.ROLE_PERMS.split(",")), role
assert f"--role=projects/p-test/roles/{S.ROLE_ID}" in " ".join(w[4]), "the service account gets only the small role"
# a repeat is already done, nothing written; half there = refuse
f2 = Fake(budget=True, fn=True); assert S.main(run=f2, backup_dir=bk / "b") == 0 and f2.writes() == [] and not (bk / "b").exists()
f2 = Fake(budget=True); assert S.main(run=f2, backup_dir=bk / "b2") == 1 and f2.writes() == []
# unexpected = nothing changed: no gcloud, no project, no billing, TTS already off
for name, fk in (("no project", Fake(project="(unset)")), ("no billing", Fake(billing=False)), ("tts off", Fake(tts=False)), ("not USD", Fake(cur="EUR")), ("currency unreadable", Fake(cur=""))):
    assert S.main(run=fk, backup_dir=bk / "x") == 1 and fk.writes() == [] and not (bk / "x").exists(), name
assert S.main(run=lambda a: (127, "gcloud is not installed"), backup_dir=bk / "x") == 1
# a failing step stops half-way with exit 2 and prints the undo; the later steps do not run
f = Fake(fail="iam roles create"); assert S.main(run=f, backup_dir=bk / "f") == 2 and not any(c[0] == "billing" and c[1] == "budgets" and c[2] == "create" for c in f.calls)
# --undo removes only ours, then switches the TTS API on
f = Fake(budget=True, fn=True); assert S.main(undo=True, run=f, backup_dir=bk / "u") == 0
w = f.writes(); assert w[0][:3] == ["billing", "budgets", "delete"] and w[0][3].endswith("/budgets/xyz") and w[-1][:2] == ["services", "enable"] and S.API in w[-1], w
assert S.main(undo=True, run=(g := Fake()), backup_dir=bk / "u2") == 0 and g.writes() == [], "nothing of ours = nothing to undo"
# a half-way stop (the deploy failed: topic, role, service account made; no budget, no function): --undo removes those three, a missing step is done, then a re-run works
f = Fake(fail="functions deploy"); assert S.main(run=f, backup_dir=bk / "h") == 2 and f.topic and f.role and f.sa and not f.budget and not f.fn
f.fail = None; assert S.main(run=f, backup_dir=bk / "h2") == 1, "half there: the install refuses and says to undo"
n0 = len(f.calls); assert S.main(undo=True, run=f, backup_dir=bk / "h3") == 0 and not (f.topic or f.role or f.sa), "undo removes topic, role and service account"
assert S.main(undo=True, run=f, backup_dir=bk / "h4") == 0, "a second undo finds nothing"
f = Fake(topic=True, role=True, sa=True); f.role = True; assert S.main(undo=True, run=f, backup_dir=bk / "h5") == 0   # binding removal on a missing account/role may say not found: still done
assert S.main(run=f, backup_dir=bk / "h6") == 0 and f.budget and f.fn, "re-run after undo works"
# the function: only TTS, only at cost >= budget, safe on junk
posts = []
fake_mods = {"google": types.ModuleType("google"), "google.auth": types.ModuleType("google.auth"), "google.auth.transport": types.ModuleType("google.auth.transport"),
             "google.auth.transport.requests": types.ModuleType("google.auth.transport.requests"), "requests": types.ModuleType("requests")}
class Cr: token = "t"; refresh = lambda self, r: None
fake_mods["google.auth"].default = lambda scopes=None: (Cr(), "p")
fake_mods["google.auth.transport.requests"].Request = lambda: None
class R_: status_code = 200; raise_for_status = lambda self: None
fake_mods["requests"].post = lambda url, **k: posts.append((url, k)) or R_()
fake_mods["google"].auth = fake_mods["google.auth"]
saved = {k: sys.modules.get(k) for k in fake_mods}; sys.modules.update(fake_mods)
try:
    ns = {"__name__": "fn"}; import os; os.environ["PROJECT_ID"] = "p-test"; exec(S.FUNCTION_SRC, ns)
finally:
    for k, v in saved.items(): sys.modules.pop(k, None) if v is None else sys.modules.__setitem__(k, v)
msg = lambda c, b: {"data": base64.b64encode(json.dumps({"costAmount": c, "budgetAmount": b}).encode()).decode()}
assert ns["stop_tts"](msg(0.5, 1)) == "ok" and posts == [], "under the budget: nothing is switched off"
assert ns["stop_tts"](msg(0, 1)) == "ok" and ns["stop_tts"](msg(5, 0)) == "ok" and ns["stop_tts"]({}) == "ok" and posts == [], "no cost / no budget / junk: nothing"
assert ns["stop_tts"](msg(1, 1)) == "disabled" and len(posts) == 1
assert posts[0][0] == f"https://serviceusage.googleapis.com/v1/projects/p-test/services/{S.API}:disable" and posts[0][1]["json"] == {"disableDependentServices": False}, posts
ns["stop_tts"]({"data": base64.b64encode(json.dumps({"costAmount": 3, "budgetAmount": 1, "service": "compute.googleapis.com"}).encode()).decode()})
assert posts[1][0].endswith(f"/services/{S.API}:disable"), "the service name never comes from the message"
assert len(re.findall(r"googleapis\.com/v1/projects/%s/services/%s", S.FUNCTION_SRC)) == 1 and S.FUNCTION_SRC.count(":disable") == 1
# held: registry blocked + owner-only money + note; every mode refuses (exit 1), unknown flags still exit 2 through argparse
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = {e["id"]: e for e in _load_registry(HERE / "owner_scripts" / "registry")}["3990"]
assert reg["file"] == SCRIPT.name and reg["status"] == "blocked" and reg["kind"] == "owner-only" and reg["reason"] == "money" and reg["note"], reg
for fl in ([], ["--check"], ["--undo"]):
    r = subprocess.run([sys.executable, "-B", str(SCRIPT), *fl], cwd=ROOT, capture_output=True, text=True); assert r.returncode == 1 and "held" in r.stdout.lower(), (fl, r.stdout, r.stderr)
for fl in (["--bogus"], ["--check", "--bogus"], ["--check", "--undo"]):
    p = subprocess.run([sys.executable, "-B", "-c", "import sys,importlib.util as u;s=u.spec_from_file_location('m',sys.argv[1]);m=u.module_from_spec(s);s.loader.exec_module(m);m.parse(sys.argv[2:])", str(SCRIPT), *fl], capture_output=True, text=True)
    assert p.returncode == 2, (fl, p.returncode)
# no secret anywhere: no key-looking text, and the doc names no real project or account
doc = (ROOT / "docs" / "design" / "3990-google-tts-budget-stop.md").read_text(encoding="utf-8")
for t in (SCRIPT.read_text(encoding="utf-8"), doc):
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}|-----BEGIN|\bGOOGLE_TTS_KEY\s*=|\bbilling[Aa]ccounts/[0-9A-F]{6}-", t), "a secret-looking text"
print("ok #3990 tts budget stop owner script")
