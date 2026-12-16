"""#3957: every AUTOMATIC filer makes an issue with exactly one `area:` label and, when that project has sub-projects, exactly one `sub:` label. The real
filer functions run (runner.post_followup, runner.post_polish, run_cap.on_cap with runner.cap_adapters -> tools/file.py); only subprocess.run is a
fake GitHub, so the real chokepoint (runner.run -> scrub.scrub_cmd -> mission.tag_cmd) is what tags. Run: python3 tools/runner/test_area_filers.py"""
import contextlib, io, json, os, subprocess, sys, tempfile
from pathlib import Path
TMP = tempfile.mkdtemp(prefix="runs-filers-")
os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"   # #4343: this test pins the diagnosis ISSUE of today; the comment mode is in test_creator_fixes.py
os.environ.update(OREN_HOME=TMP, OREN_NO_APP_MINT="1", RUNNER_NO_HERDR="1")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
sys.argv.append("--dry-run")

created = []   # (title, labels) of every issue the fake GitHub created
def gh_fake(argv):
    number = 9000 + len(created) + 1
    url = f"https://github.com/o/r/issues/{number}"
    fields = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("-f", "-F", "--field", "--raw-field")]
    if argv[1:3] == ["issue", "create"]:
        title = argv[argv.index("--title") + 1]
        labels = [x for i, a in enumerate(argv[:-1]) if a == "--label" for x in argv[i + 1].split(",")]
        created.append((title, labels)); return url + "\n"
    if argv[1] == "api" and any(f.startswith("title=") for f in fields) and any(a.endswith("/issues") for a in argv):
        created.append((next(f[6:] for f in fields if f.startswith("title=")), [f[9:] for f in fields if f.startswith("labels[]=")]))
        return json.dumps({"number": number, "html_url": url})
    if argv[1:3] == ["issue", "view"]: return json.dumps({"state": "OPEN", "labels": [], "comments": []})
    return "[]" if argv[1] == "api" or "--json" in argv else ""

def fake_run(cmd, *a, **k):
    cmd = [str(x) for x in cmd]
    if len(cmd) > 1 and cmd[1].endswith("file.py"):             # the diagnosis issue: tools/file.py, in this process
        out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = F.main(cmd[2:])
        return subprocess.CompletedProcess(cmd, rc, out.getvalue(), "")
    if Path(cmd[0]).name.lower().startswith("gh"): return subprocess.CompletedProcess(cmd, 0, gh_fake(cmd), "")
    if Path(cmd[0]).name.lower().startswith("git"): return subprocess.CompletedProcess(cmd, 0, "x\ny\nz\n" if "show" in cmd else "", "")
    raise AssertionError(f"unexpected command: {cmd[:4]}")

import file as F, mission as M, run_cap, severity
import runner as R
real_run = subprocess.run
subprocess.run = fake_run

def one_each(what, want_sub):
    assert len(created) == 1, (what, created)
    title, labels = created.pop()
    area, sub = [x for x in labels if x.startswith("area:")], [x for x in labels if x.startswith("sub:")]
    assert area == ["area:factory"] and sub == want_sub, (what, title, labels)

def run_filers(want):
    """want = {filer: the expected sub labels}"""
    (Path(TMP) / "polish-core.num").unlink(missing_ok=True)      # post_polish remembers its list: each pass creates a new one
    R.post_followup(7, 5, severity.parse_findings("FINDING: 3 @a.py:2 medium A\nFINDING: 4 @a.py:3 low B")); one_each("follow-up", want["follow-up"])
    R.post_polish(7, "core", 5, "a small thing to polish"); one_each("polish list", want["polish"])
    n = want["task"]
    assert run_cap.on_cap(n, "6 model starts (cap 6)", **R.cap_adapters()) == "replanned"; one_each("diagnosis", want["diagnosis"])
    R.gh("api", "-X", "POST", f"repos/{R.REPO}/issues", "-f", "title=Health: T3 red", "-f", "labels[]=P1"); one_each("health (REST)", want["health"])

try:
    real_subs = M.sub_list
    # 1. no sub-project list: exactly one project label, no sub label (as before level 2)
    M.sub_list = lambda cfg=None: {}
    run_filers({"follow-up": [], "polish": [], "diagnosis": [], "health": [], "task": 41})
    # 2. a FAKE list: words pick one, else the default
    M.sub_list = lambda cfg=None: {"factory": {"l": {"name": "L", "words": "polish|follow-up", "default": False}, "d": {"name": "D", "words": "", "default": True}}}
    run_filers({"follow-up": ["sub:l"], "polish": ["sub:l"], "diagnosis": ["sub:d"], "health": ["sub:d"], "task": 42})
    # 3. the real, owner-approved list
    M.sub_list = real_subs
    run_filers({"follow-up": ["sub:leftovers"], "polish": ["sub:leftovers"], "diagnosis": ["sub:backlog"], "health": ["sub:health"], "task": 43})
finally:
    subprocess.run = real_run
print("ok: area filers")
