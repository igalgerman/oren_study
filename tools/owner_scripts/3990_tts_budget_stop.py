#!/usr/bin/env python3
"""Owner script (#3990; #1486, #1673). HELD (registry status blocked: planning only, owner 15 Dec 2026): it does nothing until the owner says go and the registry entry is set to pending.
Second monthly voice block on Google's side: a 1 USD monthly budget on the Google Cloud project that holds the text-to-speech API, wired to a tiny function that switches
off ONLY texttospeech.googleapis.com when the real cost reaches the budget. Our own character cap (TTS_CAP, #3870/#3915) stays the first line and is not touched. Design: docs/design/3990-google-tts-budget-stop.md.
It touches money (a budget on a billing account), so it is owner-only (never auto-run). No key is read, shown or stored: gcloud uses the owner's own login.
Rules: read-only checks first (the project, its billing account, that TTS is on, that nothing of ours exists yet); backup of what it read (outside the repo, path printed); changes nothing if something is unexpected; prints the undo.
  --check  = dry run: only READS from Google, changes NOTHING (no file, no resource, no setting, no backup) and prints what it would create.
  --undo   = removes exactly the things this script made (the budget, the function, the topic, the service account, the role) and switches the TTS API back on.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
  no flags = the real run. Run from any folder: python3 <repo>/tools/owner_scripts/3990_tts_budget_stop.py [--check | --undo]"""
import argparse, json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

API = "texttospeech.googleapis.com"           # the ONLY service this ever switches off (also hard-coded in FUNCTION_SRC, never read from a message)
NAME = "tts-budget-stop"                      # topic, function and service account share it; the budget and the role are named from it
BUDGET_NAME, ROLE_ID, BUDGET_USD, REGION = "tts-1usd-backup", "ttsBudgetStop", 1, "us-central1"
ROLE_PERMS = "serviceusage.services.disable,serviceusage.services.get,serviceusage.operations.get"   # nothing else: no billing, no other service
NEEDED_APIS = ("pubsub.googleapis.com", "cloudfunctions.googleapis.com", "cloudbuild.googleapis.com", "run.googleapis.com", "eventarc.googleapis.com", "artifactregistry.googleapis.com", "billingbudgets.googleapis.com", "cloudresourcemanager.googleapis.com", "iam.googleapis.com", "serviceusage.googleapis.com")

FUNCTION_SRC = '''import base64, json, os
import google.auth, requests
from google.auth.transport.requests import Request
API = "texttospeech.googleapis.com"
def stop_tts(event, context=None):
    """Pub/Sub message of a billing budget: when the real cost has reached the budget, switch off the text-to-speech API (and nothing else). Safe to repeat."""
    msg = json.loads(base64.b64decode(event["data"]).decode("utf-8")) if isinstance(event, dict) and "data" in event else (event or {})
    cost, budget = float(msg.get("costAmount", 0)), float(msg.get("budgetAmount", 0))
    if budget <= 0 or cost < budget:
        print("tts-budget-stop: cost %s of %s: nothing to do" % (cost, budget)); return "ok"
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"]); creds.refresh(Request())
    url = "https://serviceusage.googleapis.com/v1/projects/%s/services/%s:disable" % (os.environ["PROJECT_ID"], API)
    r = requests.post(url, headers={"Authorization": "Bearer " + creds.token}, json={"disableDependentServices": False}, timeout=30)
    print("tts-budget-stop: cost %s reached budget %s: disabled %s -> HTTP %s" % (cost, budget, API, r.status_code)); r.raise_for_status(); return "disabled"
'''

def real_run(args):
    """Run one gcloud command -> (exit code, stdout). Tests replace this."""
    g = shutil.which("gcloud")
    if not g: return 127, "gcloud is not installed or not on PATH"
    p = subprocess.run([g, *args], capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout if p.returncode == 0 else p.stdout + p.stderr).strip()

def read_state(run):
    """Read-only look at Google. -> (state dict, problem text or '')."""
    rc, out = run(["config", "get-value", "project"])
    if rc == 127: return {}, out
    proj = out.strip()
    if rc or not proj or proj == "(unset)": return {}, "gcloud has no project set (or you are not logged in): run 'gcloud auth login' and 'gcloud config set project <the TTS project>'"
    rc, num = run(["projects", "describe", proj, "--format=value(projectNumber)"])
    if rc or not num.strip().isdigit(): return {}, f"cannot read project {proj}: {num}"
    rc, ba = run(["billing", "projects", "describe", proj, "--format=value(billingAccountName)"])
    ba = ba.strip().split("/")[-1] if not rc else ""
    if not ba: return {}, f"project {proj} has no billing account (nothing can be spent, nothing to guard), or you cannot read it"
    rc, cur = run(["billing", "accounts", "describe", ba, "--format=value(currencyCode)"])   # the budget is in USD: a billing account in another currency would make '1 USD' wrong, so refuse it before anything is created
    if rc or cur.strip().upper() != "USD": return {}, f"billing account {ba} currency is {cur.strip() if not rc else 'unreadable (' + cur + ')'}, not USD: the 1 USD budget would not mean 1 USD."
    rc, tts = run(["services", "list", "--enabled", f"--project={proj}", f"--filter=config.name={API}", "--format=value(config.name)"])
    if rc: return {}, f"cannot list services of {proj}: {tts}"
    rc, buds = run(["billing", "budgets", "list", f"--billing-account={ba}", "--format=value(displayName)"])
    if rc: return {}, f"cannot list budgets of billing account (needs Billing Account Viewer/Costs Manager): {buds}"
    rc, fns = run(["functions", "list", f"--project={proj}", f"--filter=name~/{NAME}$", "--format=value(name)"])
    sa = f"{NAME}@{proj}.iam.gserviceaccount.com"   # a half-way stop can leave only these three behind, so look for them too
    rc_t, tp = run(["pubsub", "topics", "list", f"--project={proj}", f"--filter=name~/topics/{NAME}$", "--format=value(name)"])
    rc_r, rl = run(["iam", "roles", "list", f"--project={proj}", f"--filter=name~/roles/{ROLE_ID}$", "--format=value(name)"])
    rc_s, sv = run(["iam", "service-accounts", "list", f"--project={proj}", f"--filter=email={sa}", "--format=value(email)"])
    st = {"project": proj, "number": num.strip(), "billing_account": ba, "tts_enabled": API in tts.split(),
          "budget_exists": BUDGET_NAME in buds.split("\n"), "function_exists": bool(fns.strip()) if not rc else False,
          "topic_exists": bool(tp.strip()) if not rc_t else False, "role_exists": bool(rl.strip()) if not rc_r else False, "sa_exists": bool(sv.strip()) if not rc_s else False}
    return st, ""

def plan(st):
    p, n = st["project"], st["number"]
    sa = f"{NAME}@{p}.iam.gserviceaccount.com"
    return [
        (f"enable the helper APIs ({len(NEEDED_APIS)}: pubsub, functions, build, run, eventarc, ...)", ["services", "enable", *NEEDED_APIS, f"--project={p}"]),
        (f"create the topic {NAME}", ["pubsub", "topics", "create", NAME, f"--project={p}"]),
        (f"create the role {ROLE_ID} with only: {ROLE_PERMS}", ["iam", "roles", "create", ROLE_ID, f"--project={p}", f"--permissions={ROLE_PERMS}", "--title=TTS budget stop (only switches off one API)", "--stage=GA"]),
        (f"create the service account {NAME}", ["iam", "service-accounts", "create", NAME, f"--project={p}", "--display-name=TTS budget stop"]),
        (f"give it ONLY that role on {p}", ["projects", "add-iam-policy-binding", p, f"--member=serviceAccount:{sa}", f"--role=projects/{p}/roles/{ROLE_ID}", "--condition=None"]),
        (f"deploy the function {NAME} (switches off {API} only)", ["functions", "deploy", NAME, "--gen2", f"--region={REGION}", "--runtime=python312", "--source=@SRC@", "--entry-point=stop_tts",
            f"--trigger-topic={NAME}", f"--service-account={sa}", f"--set-env-vars=PROJECT_ID={p}", f"--project={p}"]),
        (f"create the budget {BUDGET_NAME}: {BUDGET_USD} USD per calendar month, project {p} only, alert at 100 percent to the topic",
         ["billing", "budgets", "create", f"--billing-account=@BA@", f"--display-name={BUDGET_NAME}", f"--budget-amount={BUDGET_USD}USD", "--calendar-period=month",
          f"--filter-projects=projects/{n}", "--threshold-rule=percent=1.0", f"--notifications-rule-pubsub-topic=projects/{p}/topics/{NAME}"]),
    ]

ANY_OF_OURS = ("budget_exists", "function_exists", "topic_exists", "role_exists", "sa_exists")
GONE = ("not found", "not_found", "does not exist", "no such")   # a step whose thing is already gone counts as done

def undo_steps(st):
    p = st["project"]; sa = f"{NAME}@{p}.iam.gserviceaccount.com"
    return [
        ("delete the budget", ["billing", "budgets", "delete", "@BUDGET@"]),
        ("delete the function", ["functions", "delete", NAME, "--gen2", f"--region={REGION}", f"--project={p}", "--quiet"]),
        ("remove the role from the service account", ["projects", "remove-iam-policy-binding", p, f"--member=serviceAccount:{sa}", f"--role=projects/{p}/roles/{ROLE_ID}", "--condition=None"]),
        ("delete the service account", ["iam", "service-accounts", "delete", sa, f"--project={p}", "--quiet"]),
        ("delete the role", ["iam", "roles", "delete", ROLE_ID, f"--project={p}", "--quiet"]),
        ("delete the topic", ["pubsub", "topics", "delete", NAME, f"--project={p}"]),
        (f"switch {API} back on", ["services", "enable", API, f"--project={p}"]),
    ]

def main(check=False, undo=False, run=real_run, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    st, bad = read_state(run)
    if bad: print(bad + " Nothing changed."); return 1
    print(f"Project: {st['project']}  billing account: {st['billing_account']}  {API}: {'on' if st['tts_enabled'] else 'OFF'}")
    if undo:
        if not any(st[k] for k in ANY_OF_OURS): print("Nothing of ours is there. Nothing changed."); return 0
        steps = undo_steps(st)
    else:
        if st["budget_exists"] and st["function_exists"]: print(f"Already done: budget {BUDGET_NAME} and function {NAME} exist. Nothing changed."); return 0
        if any(st[k] for k in ANY_OF_OURS): print("Half of it is there already (budget, function, topic, role or service account). Run --undo first. Nothing changed."); return 1
        if not st["tts_enabled"]: print(f"{API} is OFF in this project: nothing to guard (or the block already tripped; see the recovery doc). Nothing changed."); return 1
        steps = plan(st)
    for i, (what, _) in enumerate(steps, 1): print(f"  {i}. {what}")
    if check: print("CHECK: read-only; would do the steps above. Our own character cap is not touched. Nothing changed."); return 0
    bak = Path(backup_dir or Path.home() / "factory_backups" / f"3990-{time.strftime('%Y%m%d-%H%M%S')}"); bak.mkdir(parents=True, exist_ok=True)
    (bak / "state-before.json").write_text(json.dumps(st, indent=1), encoding="utf-8"); print(f"Backup: {bak}")
    src = Path(tempfile.mkdtemp(prefix="t3990-")); (src / "main.py").write_text(FUNCTION_SRC, encoding="utf-8")
    (src / "requirements.txt").write_text("google-auth\nrequests\nfunctions-framework\n", encoding="utf-8")
    for what, args in steps:
        args = [a.replace("@SRC@", str(src)).replace("@BA@", st["billing_account"]) for a in args]
        if "@BUDGET@" in args:   # the budget's full name is looked up now (read-only), by our display name
            rc, nm = run(["billing", "budgets", "list", f"--billing-account={st['billing_account']}", f"--filter=displayName={BUDGET_NAME}", "--format=value(name)"])
            if rc or not nm.strip(): print(f"Skipped (not found): {what}"); continue
            args = [nm.strip().split("\n")[0] if a == "@BUDGET@" else a for a in args]
        rc, out = run(args)
        if rc and undo and any(g in out.lower() for g in GONE): print(f"ok (already gone): {what}"); continue
        if rc: print(f"FAILED: {what}: {out}\nStopped half-way. Undo: " + _py.cmd("tools/owner_scripts/3990_tts_budget_stop.py --undo")); return 2
        print(f"ok: {what}")
    shutil.rmtree(src, ignore_errors=True)
    if undo: print(f"Done. {API} is on again; our budget block is gone. Our own cap still guards."); return 0
    st2, bad = read_state(run)
    if bad or not (st2["budget_exists"] and st2["function_exists"]): print(f"Done check FAILED ({bad or 'budget or function missing'}). Undo: " + _py.cmd("tools/owner_scripts/3990_tts_budget_stop.py --undo")); return 2
    print(f"Done check: budget {BUDGET_NAME} and function {NAME} exist, {API} is on. Undo: " + _py.cmd("tools/owner_scripts/3990_tts_budget_stop.py --undo"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: only read from Google, change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="remove what this script made and switch the TTS API back on")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
