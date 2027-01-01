"""Runner rungs (#4912 split, move 1 #5050): models, effort, fix rungs, red escalation, review plan. Moved unchanged from runner.py;
runner.py re-exports every name here (`from runner_rungs import *`). Names the tests patch on runner (and runner's own config) are read
through _R() at call time, so a fake set on runner reaches this code (test_runner_split.py checks it)."""
import json, re, sys
import causes, fast_path, owner_order, review_cut, tester
import prio_ladder

def _R(): return sys.modules["runner"]

__all__ = ['lane_a_cli', 'owner_order_tools', 'lane_of', 'priority_of', 'OWNER_ORDER', 'queue_key', 'raised_of', 'ladder', 'ladder_rows', 'order_key', 'started', 'nice_only', 'MODEL_IDS', '_MODEL_RANK', 'model_name', 'model_of', '_EFFORTS', 'raise_effort', 'effort_of', 'with_effort', 'STATUS_ROLES', 'floors', 'LADDER', 'OPUS_HIGH', '_rung_index', 'next_rung', 'concrete_fix', 'CONCRETE_MIN', 'fix_step_up_round', 'tester_model', 'fix_rung', 'apply_shift', 'smart_start', 'router', 'read_block_kind', 'restart_pick', 'read_rung', 'write_rung', 'rung_name', 'red_escalation', 'reviewer_model', 'RULE_FILES', 'RULE_DIRS', 'diff_files', 'rule_file', 'docs_only', 'review_plan', 'one_context_block', 'resolver_pick', 'label_pick']

def lane_a_cli(tools):
    """#1860: extra claude flags for a lane A run (after `--disallowedTools *DENY_TOOLS`): deny the write tools, load only Read/Grep/Glob/Bash."""
    return owner_order.LANE_A_CLI if list(tools) == owner_order.LANE_A_TOOLS else []

def owner_order_tools(labels, lane):
    """#1860: lane A of an owner order (label owner-order on a review issue): the strict read-only list, no scripts, no git writes; None = the usual list."""
    return owner_order.LANE_A_TOOLS if lane == "review" and OWNER_ORDER in labels else None

# ---------- pure logic (unit-tested in test_runner.py) ----------
def lane_of(labels):
    for l in ("core", "pack", "review"):
        if l in labels:
            return l
    return "core"

def priority_of(labels):
    """0-3 from a P0..P3 label; P2 (normal) when missing."""
    for n in range(4):
        if f"P{n}" in labels:
            return n
    return 2

OWNER_ORDER = "owner-order"      # #1860: an order the owner gave himself: first in the queue, nothing else changes (no extra lane, no brake bypass)

def queue_key(i, eff=None, marks=None, rungs=None):
    """#5720: the rung first (prio_ladder: show stopper, owner order, project, high, nice to have); inside a rung owner-now, owner-order, express, bug, P0..P3, oldest."""
    l = i["labels"]; own = priority_of(l); p = min(own, (eff or {}).get(i["number"], own))
    rung = (rungs or {}).get(i["number"]) or prio_ladder.rung_of(l, p if p < own else None, marks)
    return (rung, fast_path.NOW not in l, OWNER_ORDER not in l, "express" not in l, "bug" not in l, p, i["createdAt"])

def raised_of(issues):
    """#5068 (i): {number: priority} of the tasks that block others (unblock_priority.py; never above P1). Unreadable = {} (the plain order), said in the log.
    review of 5093: the open owner cards come from the watchdog's last pass (UP.cards_seen), so a task with an open owner question is raised neither here nor in its log."""
    try:
        import unblock_priority as UP; runs = getattr(sys.modules.get("runner"), "RUNS", None) or __import__("os").environ.get("RUNNER_RUNS")
        return UP.effective(issues, UP.cards_seen(runs) if runs else set())
    except Exception as e:      # review of 5086: one line in the runner's log too, so a rule that is off is seen
        msg = f"#5068 pick order: the priority raise failed ({e!r:.120}), plain order used"
        try: _R().log_line(msg)      # runner.log + the screen
        except Exception: __import__("sys").stderr.write(msg + "\n")
        return {}

def ladder(issues, eff, marks):
    """#5720: {number: rung} of the open tasks. A rung 5 task that any task of rung 1-4 waits on, directly or through a chain, is rung 4: else neither would ever start."""
    out = {i["number"]: prio_ladder.rung_of(i["labels"], eff.get(i["number"]), marks) for i in issues}
    import unblock_priority as UP
    for b, deps in UP.waiting_on(issues).items():
        if out[b] == 5 and any(out[d] < 5 for d in deps): out[b] = 4
    return out

def order_key(issues):
    """The sort key of every start queue: queue_key with the effective priority (raised_of)."""
    eff, marks = raised_of(issues), prio_ladder.project_marks()
    rungs = ladder(issues, eff, marks)
    return lambda i: queue_key(i, eff, marks, rungs)

def ladder_rows(issues):
    """#5720: queue.json `ladder`: [[number, rung words]] of every open task in start order, rung 5 left out."""
    eff, marks = raised_of(issues), prio_ladder.project_marks(); rungs = ladder(issues, eff, marks)
    return [[i["number"], prio_ladder.rung_name(i["labels"], rungs[i["number"]])] for i in sorted(issues, key=lambda i: queue_key(i, eff, marks, rungs)) if rungs[i["number"]] < 5]

def started(n):
    """True when a run of issue n saved its model rung on this machine (write_rung at the start)."""
    try: return (_R().RUNS / str(n) / "rung").exists()
    except (OSError, KeyError, AttributeError): return False

def nice_only(issues):
    """#5720: the numbers of the rung 5 tasks no worker starts. A task a worker already started (its run saved a model rung) still finishes."""
    eff, marks = raised_of(issues), prio_ladder.project_marks()
    return {n for n, r in ladder(issues, eff, marks).items() if r == 5 and not started(n)}

MODEL_IDS = {"haiku": "haiku", "sonnet": "sonnet", "opus": "opus", "fable": "claude-fable-5-2"}
_MODEL_RANK = ["haiku", "sonnet", "opus", "fable"]

def model_name(labels):
    """#65: short name from a model:<x> label; MODEL (config, sonnet) when missing or unknown. Two labels: the most capable wins."""
    found = [m for m in _MODEL_RANK if f"model:{m}" in labels]
    return found[-1] if found else _R().MODEL

def model_of(labels):
    """Value for `claude --model`."""
    return MODEL_IDS.get(model_name(labels), _R().MODEL)

_EFFORTS = ["low", "medium", "high", "xhigh", "max"]

def raise_effort(level):
    """#713: the floor is medium everywhere; `low` is never used."""
    return level if level in _EFFORTS[1:] else "medium"

def effort_of(labels):
    """#713: level for `claude --effort` from an effort:<level> label; default medium, never below medium; two labels: the highest wins."""
    found = [e for e in _EFFORTS if f"effort:{e}" in labels]
    return raise_effort(found[-1] if found else None)

def with_effort(start, effort, model=None, **fixed):
    """#713: a cloud `start` that adds --effort (and, #714, a fixed --model unless the call gives one) to every session of this run."""
    fixed = {k: v for k, v in fixed.items() if v is not None}
    if model: return lambda *a, **k: start(*a, effort=effort, **{"model": model, **fixed, **k})
    return lambda *a, **k: start(*a, effort=effort, **{**fixed, **k})

STATUS_ROLES = {"dashboard_ai", "summary"}   # #714: the only roles that may run on Haiku (pure status/summary steps)

def floors(role, model, effort=None, labels=()):
    """#714: the owner's quality floors in ONE place -> (model, effort) a step may run with.
    Effort never below medium. Reviewer always opus: medium, high when the issue is effort:high|xhigh (#4806: model:opus alone stays medium, docs/agents/models.md).
    Haiku only for STATUS_ROLES; any other role on haiku is raised to sonnet."""
    eff = raise_effort(effort)
    if role == "reviewer":
        high = "effort:high" in labels or "effort:xhigh" in labels
        want = "high" if high else "medium"
        if _EFFORTS.index(eff) < _EFFORTS.index(want): eff = want
        return "opus", eff
    if model in (None, "haiku") and role not in STATUS_ROLES: model = "sonnet"
    return model or "haiku", eff

def resolver_pick(k):
    """#714: (model, effort) of resolve round k: sonnet medium; opus medium from the 2nd failure of the same conflict. #5108: one place for the run, the watchdog and the hand start."""
    return _R().floors("resolver", "opus" if k >= 2 else "sonnet")

def label_pick(n):
    """#5108: (model, effort) of a start outside a runner lane (a fix round by hand, an owner worker): the issue's labels (what the inbox chose), through the floors. Unreadable labels = the config default."""
    labels = []
    try:
        rc, out = _R().gh("issue", "view", str(n), "--json", "labels")
        if rc == 0: labels = [l["name"] for l in json.loads(out).get("labels", [])]
        else: _R().log_line(f"{_R().now()} #{n}: labels unreadable: this start runs on the default model")
    except Exception as e: _R().log_line(f"{_R().now()} #{n}: labels unreadable ({e!r}): this start runs on the default model")
    return _R().floors("worker", _R().model_of(labels), _R().effort_of(labels))

# #716: each failed review/test moves the next fix run one rung up; max/fable stay owner-only. #4806: Sonnet high is no rung: Sonnet medium climbs straight to Opus medium.
LADDER = [("sonnet", "medium"), ("opus", "medium"), ("opus", "high"), ("opus", "xhigh")]
OPUS_HIGH = LADDER.index(("opus", "high"))

def _rung_index(model, effort):
    eff = raise_effort(effort)
    if model == "opus": return 1 + min(_EFFORTS.index(eff) - 1, 2)
    return 0                                         # sonnet (and a haiku raised to sonnet) at any effort: the next rung is opus medium

def next_rung(model, effort):
    """#716: (model, effort) one rung up the ladder; never above opus-xhigh; fable (and effort max) stay as they are."""
    if model == MODEL_IDS["fable"] or effort == "max": return model, effort
    return LADDER[min(_rung_index(model, effort) + 1, len(LADDER) - 1)]

def concrete_fix(review_text):
    """Pure (#1654): True when a FIX review already gives the concrete fix (every RED comes with it, CLAUDE.md): a `VERDICT: FIX` line with at least
    CONCRETE_MIN characters of points after it. A bare or missing verdict, a tester FAIL (a repro, not a fix) or no review text is not concrete."""
    for l in reversed((review_text or "").splitlines()):
        l = l.strip()
        if l.upper().startswith("VERDICT: FIX"): return len(l[len("VERDICT: FIX"):].strip()) >= CONCRETE_MIN
    return False

CONCRETE_MIN = 20

def fix_step_up_round():
    """#1340: the fix round from which the model steps up (default 2: the first FIX keeps the worker's rung). 1 = off = the old rule (every FIX steps up).
    [stage_models] fix_step_up_round in config.toml; a broken value gives the default."""
    v = (_R().CFG.get("stage_models") or {}).get("fix_step_up_round", 2)
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else 2

def tester_model(level):
    """#1340: the model a tester of this level really runs on: [stage_models] tester (a model name, default sonnet, every level including T3);
    "" or an unknown name = off = the old rule (tester.model_for: T3 Opus). The reviewer stage has no switch: always Opus (floors)."""
    m = (_R().CFG.get("stage_models") or {}).get("tester", "sonnet")
    return m if m in MODEL_IDS else tester.model_for(level)

def fix_rung(rnd, model, effort, concrete=False, from_round=None):
    """#716: the rung of fix round rnd (1, 2). #1340: fix rounds before from_round (config fix_step_up_round, default 2) keep the worker's rung; from there each
    round steps up (from_round=1 = the old rule: rnd steps from the worker's rung). The last round (FIX_ROUNDS) is at least opus-high.
    #1654 concrete: the review already named the fix, so the round runs at most at the normal high effort (opus-high), not xhigh; a review-less or unclear case keeps its rung."""
    cur = (model, effort)
    if from_round is None: from_round = fix_step_up_round()
    for _ in range(max(0, rnd - from_round + 1)): cur = next_rung(*cur)
    if rnd >= _R().FIX_ROUNDS and cur[0] != MODEL_IDS["fable"] and _rung_index(*cur) < OPUS_HIGH and cur[1] != "max": cur = LADDER[OPUS_HIGH]
    if concrete and cur[0] == "opus" and cur[1] == "xhigh": cur = LADDER[OPUS_HIGH]
    return cur

def apply_shift(shift, model, effort, lane):
    """#719: the governor's budget shift (0 or +1, #711) at the start of a worker run: +1 and a core task move one rung up the ladder
    (sonnet -> opus medium -> opus high ...); 0 changes nothing; never lowers (no negative shift). Floors are applied by the caller."""
    if shift != 1 or lane != "core": return model, effort
    return next_rung(model, effort)

def smart_start(model, now=None, until=None, log=None):
    """#5758 (owner 24 Dec 2026): until config `smart_until` (ISO time) a worker starts at least on Opus: it wins over a model:sonnet label and the label lint. Never lowers;
    past the time, "" or an unreadable value = unchanged, so it ends by itself."""
    end = _R()._ts(_R().CFG.get("smart_until") if until is None else until)
    if not end or (_R().time.time() if now is None else now) >= end or model not in ("haiku", "sonnet"): return model
    if log: _R().log_to(log, f"[runner] worker {model} -> opus until {_R().CFG.get('smart_until')} (smart_until, #5758)")
    return "opus"

def router():
    """#5857: provider_run.py (and providers.py and harness.py under it) as they are on disk now: a running lanes poller starts the next worker with a merged router fix,
    without waiting for its own restart (25 Dec: the merged Opus fix was live, the poller still started Sonnet)."""
    return _R().fresh_group([sys.modules["harness"], sys.modules["providers"], sys.modules["provider_run"]], _R().log_line)[-1]

def read_block_kind(n):
    """#3348: 'model' | 'wait' | None (the last run of n did not end blocked)."""
    try: return causes.restart_rung((_R().RUNS / str(n) / "rung.blocked").read_text())
    except OSError: return None

def restart_pick(n, wm, eff):
    """#3852 (was inline in process_locked): (model, effort, upgrade, kept, block_kind) of a start. A blocked restart (rung file) starts one rung above
    its last run after a model failure (#716), keeps the rung after a wait/infra block (#3348); the rung.blocked marker is consumed. No earlier run: unchanged."""
    upgrade = kept = bk = None
    if read_rung(n):
        bk = read_block_kind(n)
        if bk == "wait": wm, eff = read_rung(n); kept = "blocked restart (kept rung: wait or infra)"
        else: wm, eff = next_rung(*read_rung(n)); upgrade = "blocked restart (model failure)"
        try: (_R().RUNS / str(n) / "rung.blocked").unlink()
        except OSError: pass
    return wm, eff, upgrade, kept, bk

def read_rung(n):
    """#716: the last (model, effort) a run of issue n used, when that run ended blocked (rung + rung.blocked files); else None."""
    try:
        if not (_R().RUNS / str(n) / "rung.blocked").exists(): return None
        m, e = (_R().RUNS / str(n) / "rung").read_text().split()
        return m, e
    except (OSError, ValueError): return None

def write_rung(n, model, effort):
    try:
        (_R().RUNS / str(n)).mkdir(parents=True, exist_ok=True)
        (_R().RUNS / str(n) / "rung").write_text(f"{model} {effort}")
    except OSError: pass

def rung_name(model, effort):
    return f"{'fable' if model == MODEL_IDS['fable'] else model}-{effort}"

def red_escalation(n, reviews):
    """#303: comment when the reviewer is still RED after the last fix round: every review, for the orchestrator (never the owner)."""
    each = 9000 // max(1, len(reviews))
    parts = [f"### Review {i}\n```\n{(t or '').strip()[-each:]}\n```" for i, t in enumerate(reviews, 1)]
    missing = (f" (an auto-resume starts with none: these are the reviews of this run only, {len(reviews)} of {_R().FIX_ROUNDS + 1})"
               if len(reviews) != _R().FIX_ROUNDS + 1 else "")             # #1127: count FIX_ROUNDS, not the reviews this run holds
    return (f"Runner: the reviewer is still RED after {_R().FIX_ROUNDS} fix rounds (the last one with Opus). "
            f"For the orchestrator: decide (fix by hand, split, or close). All reviews of #{n}{missing}:\n\n" + "\n\n".join(parts))

def reviewer_model(labels):
    """Reviewer: always opus (#714, via floors)."""
    return _R().floors("reviewer", None, None, labels)[0]

# #1478: review savings. The canary's review runs on Sonnet (the one explicit exception to 'reviewer is Opus'); a docs-only PR gets a lighter
# review (Sonnet, short checklist) EXCEPT rule files, Tier R and risky code, which keep the full Opus review; a polish PR posts no new polish notes.
RULE_FILES = ("CLAUDE.md", "FLOW.md", "ORCHESTRATOR.md", "MANAGER.md")
RULE_DIRS = ("docs/roles/", "docs/agents/", ".claude/")       # .claude/: slash-command and skill prompts

def diff_files(diff):
    """Pure (#1478): the changed paths of a unified diff (`gh pr diff`); [] when empty or unreadable."""
    return re.findall(r"^diff --git a/\S+ b/(\S+)", diff or "", re.M)

def rule_file(path):
    """Pure (#1478): rules the agents follow (CLAUDE.md, FLOW.md, any *CLAUDE.md, docs/roles, docs/agents, .claude/, prompts): a change there keeps the full review."""
    p = (path or "").replace("\\", "/")
    return (p in RULE_FILES or p.startswith(RULE_DIRS) or p.rsplit("/", 1)[-1].endswith("CLAUDE.md")
            or "prompt" in p.lower())

def docs_only(files):
    """Pure (#1478): every changed file is a doc (.md/.txt), none a rule file or a Tier R path. [] -> False."""
    return bool(files) and all(f.lower().endswith((".md", ".txt")) and not rule_file(f) and not _R().tier_r_path(f) for f in files)

def review_plan(labels, title, diff, effort=None):
    """#1478: how this PR is reviewed -> {model, effort, light, polish}. always Opus (floors, medium or higher; #4397: no Sonnet exception for the canary or a docs-only PR);
    an unreadable diff, a Tier R issue label and any rule/Tier R path keep the full review."""
    model = _R().floors("reviewer", None, effort, labels)[0]
    effort, why = _R().review_effort_pick(labels, diff_files(diff), effort)                 # #4339: Opus medium by default; high for Tier R, core, money, security
    tier_r = bool({"no-automerge", "owner-merge"} & set(labels))
    light = "canary" not in labels and not tier_r and docs_only(diff_files(diff))
    return {"model": model, "effort": effort, "why": why, "light": light, "polish": (title or "").startswith(_R().POLISH_TITLE)}

def one_context_block(n, pr, plan):
    """#4858 / #5615 (config review_one_context): '' = today's prompt (an even PR, a light review, the trial off). An odd PR: one context, the Acceptance list pasted. Never raises."""
    R = _R()
    if plan.get("light") or not review_cut.one_context(R.CFG, pr, R.RUNS): return ""
    try:
        import view
        rc, out = R.gh("issue", "view", str(n), "--json", "number,title,body,author")
        acc = view.acceptance(json.loads(out)) if rc == 0 and out.strip() else ""
        return review_cut.one_context_text(acc, n, pr, R.cur_repo())
    except Exception: return ""
