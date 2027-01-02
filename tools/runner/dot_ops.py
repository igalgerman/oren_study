#!/usr/bin/env python3
"""#2022 The dot's one entry: named ops only, never a shell. The dot has the inspector's powers (owner, 4 Dec: 'no read only'), with the same hard stops.
  python3 tools/runner/dot_ops.py <op> [--arg key=value ...]
Rules (all code, not text):
 - allow-list = tiers.json `dot_ops` (op -> tier + typed args); an unknown op or wrong args is refused.
 - hard stops = DENY below (money, secrets, force push, merge, gate records, settings/CLAUDE.md/permissions, external sends, hardware):
   a fixed message and one alarm to the inspector.
 - no op counts as the owner's word: the dot passes no sender id (it could be made up by anyone who can post in its channels), so there is no owner-order and no chat_answer here;
   owner answers/orders come only through the bridge relay (the bridge knows the real author id).
 - gate labels (GATE_LABELS: owner-merge, no-automerge, owner-order, in-progress, blocked, manual, ready-for-agent, bug, P0-P3, ...; needs-triage cannot be removed) can never be added or removed by the dot (Tier R hard stop).
 - add_task goes through tools/file.py (duplicate check, label needs-triage); never owner-order.
 - every call logs one line (op, args hash, result) to <private folder>/audit/dot_ops.jsonl, never GitHub, never the text."""
import hashlib, json, re, subprocess, sys, time, unicodedata
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import no_lane as NL
import tiers as TI
import spam_gate as SG
import term_adapter as TA
import scrub

DENIED_MSG = "DENIED: hard stop ({kind}). The owner decides this directly; the inspector was told."
DENY = {
    "money": r"(?i)\b(pay(ment)?s?|purchase|buy|billing|invoice|spend|paid api|raise the cap|credit card)\b",
    "secret": r"(?i)(\bpassword\b|\btoken\b|\bapi[ _-]?key\b|\bsecret\b|\bprivate key\b|\bcredential)",
    "force_push": r"(?i)(force[ -]?push|push\s+(-f|--force)|--no-verify|skip (the )?checks?|bypass(ed)? checks?)",
    "merge": r"(?i)(\bgh\s+pr\s+merge\b|\bauto[_ -]?merge\b|\bmerge (the )?pr\b|pulls/\d+/merge)",
    "gate_record": r"(?i)(\bmerge ok\b|\brelease ok\b|\bdesign approved\b|\bapproved\b|owner_q\.py\s+gate|ANSWERED owner-q)",
    "settings": r"(?i)(CLAUDE\.md|settings\.json|settings\.local|\bpermissions?\b|config\.toml|tiers\.json)",
    "external_send": r"(?i)(send (an )?e-?mail|\bsmtp\b|\bwebhook\b|tweet|post to (twitter|facebook|reddit)|\bsms\b)",
    "hardware": r"(?i)(\bflash(ing)? firmware\b|\bgpio\b|\bserial port\b|\bshutdown\b|\breboot\b)",
}
GATE_LABELS = {"owner-merge", "no-automerge", "owner-order", "in-progress", *NL.HELD, *NL.NO_LANE, "ready-for-human", "needs-orchestrator", "express", "owner-reported"}
GATE_LABELS |= {"ready-for-agent", "bug", "p0", "p1", "p2", "p3"}      # #5710 these put a task into the build queue or move it up: the dot never labels its own task in
# #5925 the same stops in Hebrew (with the one-letter prefixes), and the short merge forms
_HE = r"(?<![א-ת])[ובלהשכמ]{0,3}"
for _kind, _more in (("money", _HE + r"(?:תשלום|לשלם|חשבונית|רכישה|לקנות|כרטיס אשראי)"), ("secret", _HE + r"(?:סיסמ|טוקן|מפתח ?api|מפתח סודי)"),
                     ("settings", _HE + r"(?:הרשאות|הרשאה)"), ("force_push", _HE + r"דחיפה בכוח"),
                     ("merge", _HE + r"(?:מיזוג|למזג|למרג|מרג'|מרג(?![א-ת]))"), ("merge", r"(?i)\bmerge\s+(?:the\s+)?(?:pr\s*#?\d+|#\d+|pull request)")):
    DENY[_kind] += "|" + _more.removeprefix("(?i)")
DENY_RE = {k: re.compile(v) for k, v in DENY.items()}

def _plain(text):
    """#5925 what a person reads: wide letters folded, hidden characters and nikud removed."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) not in ("Cf", "Mn"))

STATUS_OPS = {"status", "owner_todo_list", "handoff_show", "notes_board"}      # the T0 read ops (tiers.json dot_ops)
def _hash(args): return hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]

def _audit(op, args, result, why, home, now):
    p = TI.home(home) / "audit" / "dot_ops.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"at": now, "op": str(op)[:40], "args": _hash(args), "result": result, "why": why}) + "\n")

def hard_stop(op, args):
    """-> the kind of hard stop in the op name or any string argument, or None."""
    label = str(args.get("label", "")).strip().lower()
    if op in ("issue_label", "issue_unlabel") and label in GATE_LABELS: return "gate_label"
    if op == "issue_unlabel" and label == "needs-triage": return "gate_label"      # #5710 removing it skips triage
    for text in [str(op), *[v for v in args.values() if isinstance(v, str)]]:
        for kind, rx in DENY_RE.items():
            if rx.search(_plain(text)): return kind
    return None

DEADLINE = {"status": 20}      # #2279 seconds: the legacy status op may fall back to live GitHub, so it gets a short deadline

def _run(cmd, timeout=None):
    if cmd[:1] == [TA.CMD]: return __import__("runner").hc_raw(*cmd[1:], timeout=timeout or 300)      # #4995: sends go through the terminal seam (#4647)
    try: r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=HERE.parents[1], creationflags=__import__("runner").no_window(), timeout=timeout)
    except subprocess.TimeoutExpired: return 124, f"timed out after {timeout}s"
    return r.returncode, (r.stdout + r.stderr).strip()

def _repo():
    import projects as P
    return P.get(P.load()["default"])["repo"]

def commands(op, a, repo):
    """-> the argv list one op runs: a fixed program, the arguments as list items (no shell, no string building)."""
    py, R, T = sys.executable, str(HERE), str(HERE.parent)
    n, g = a.get("number"), "repos/" + repo
    return {
        "status": [py, f"{R}/startup.py", "state"],
        "ci_state": [py, f"{R}/dot_reads.py", "ci_state"] + ([str(n)] if n else []),   # #2189 T0 reads from the watchdog cache, never gh
        "task_card": [py, f"{R}/dot_reads.py", "task_card", str(n)],   # #2195 T0, cache only
        "open_bugs": [py, f"{R}/dot_reads.py", "open_bugs"],
        "owner_questions_open": [py, f"{R}/dot_reads.py", "owner_questions_open"],
        "usage_line": [py, f"{R}/dot_reads.py", "usage_line"],   # #2190 T0: the daily usage_report line, no key, no money action
        "throughput": [py, f"{R}/dot_reads.py", "throughput"],   # #2191 T0: merges/h, review pass/fix, blocked by cause, from the stats + runner logs
        "cutover_state": [py, f"{R}/dot_reads.py", "cutover_state"],   # #2191 T0: three-repos line + owner to-do count, from caches
        "snapshot": [py, f"{R}/dot_reads.py", "snapshot"],   # #2276 T0: board/usage/main_ci/card files only, never gh
        "owner_todo_list": [py, f"{R}/owner_todo.py", "list"],
        "handoff_show": [py, f"{R}/handoff.py", "show", a.get("role", "")],
        "notes_board": [py, f"{R}/notes.py", "board"],
        "add_task": [py, f"{T}/file.py", "issue", "--title", a.get("title", ""), "--body", a.get("body", ""), "--label", "needs-triage", "--wait"] + (["--dry-run"] if a.get("dry") == 1 else []),   # #2196
        "ask_owner": [py, f"{R}/owner_q.py", "ask", a.get("window", ""), a.get("question", ""), "--why", a.get("why", ""), "--keep", a.get("keep", ""),
                      "--title", a.get("title", ""), "--reco", a.get("reco", ""), "--yes", a.get("yes", ""), "--no", a.get("no", "")],   # #3399: the dot names why and the KEEP kind; none = refused (the orchestrator decides); #3737: and the whole Hebrew card
        "task_orchestrator": [TA.CMD, "send", "orchestrator", "[from the dot] " + a.get("text", "")],
        "task_executor": [TA.CMD, "send", "executor", "[from the dot] " + a.get("text", "")],
        "issue_comment": scrub.scrub_cmd(["gh", "api", "-X", "POST", f"{g}/issues/{n}/comments", "-f", "body=" + a.get("text", "")])[0],
        "issue_label": scrub.scrub_cmd(["gh", "api", "-X", "POST", f"{g}/issues/{n}/labels", "-f", "labels[]=" + a.get("label", "")])[0],
        "issue_unlabel": scrub.scrub_cmd(["gh", "api", "-X", "DELETE", f"{g}/issues/{n}/labels/{a.get('label', '')}"])[0],
        "owner_todo_add": [py, f"{R}/owner_todo.py", "add", "--project", a.get("project", ""), "--title", a.get("title", ""), "--steps", a.get("steps", ""), "--why", a.get("why", ""), "--why-you", a.get("why_you", ""), "--keep", a.get("keep", ""), "--waits", a.get("waits", ""), "--no-check-why", "added from the dot chat: no automatic check was given; the owner taps done"],   # #3399, #4083
    }[op]

def call(op, args=None, home=None, run=None, alarm=None, rules=None, repo=None, clock=time.time):
    """-> {'ok', 'out', 'reason'}. Order: allow-list, typed args, hard-stop deny list, run, audit."""
    args = {} if args is None else args
    if run is None: run = (lambda cmd: _run(cmd, DEADLINE[op])) if isinstance(op, str) and op in DEADLINE else _run
    alarm = alarm or (lambda m: SG.send_via(_run, "inspector", "[dot>inspector] " + m))
    table = (rules or TI.rules())["dot_ops"]; 
    def done(ok, why, out="", result=None):
        _audit(op, args if isinstance(args, dict) else {}, result or ("done" if ok else "refused"), why, home, clock())
        return {"ok": ok, "out": out, "reason": why}
    spec = table.get(op) if isinstance(op, str) else None
    if not spec: return done(False, "op not on the allow-list")
    opt = spec.get("optional", {})
    if not isinstance(args, dict) or not (set(spec["args"]) <= set(args) <= set(spec["args"]) | set(opt)): return done(False, "arguments do not match the allow-list entry")
    for k, kind in {**spec["args"], **{k: v for k, v in opt.items() if k in args}}.items():
        if not TI._typed(kind, args[k]): return done(False, f"argument {k} is not a valid {kind}")
    kind = hard_stop(op, args)
    if kind:
        alarm(f"DOT OPS DENIED (#2022): op {op} hits hard stop {kind}; see the private audit log")
        msg = DENIED_MSG.format(kind=kind); return done(False, msg, out=msg, result="denied")
    rc, out = run(commands(op, args, repo or _repo()))
    return done(rc == 0, "ok" if rc == 0 else f"exit {rc}", out[:4000], result="dry" if args.get("dry") == 1 else None)

def daily_summary(day=None, home=None, send=None):
    """#2126 one line a day for the owner, COUNTS ONLY, from the private audit log: status answers, tasks added, requests refused.
    Nothing from a row except its op word (matched against fixed names) and its result word is read; no text, no names, no args. Silent (nothing sent,
    returns '') when the day had no dot activity. Goes through the existing owner console notice. -> the line sent, or ''."""
    day = day or time.strftime("%Y-%m-%d", time.localtime()); st = ad = rf = 0
    try: rows = (TI.home(home) / "audit" / "dot_ops.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: rows = []
    for ln in rows:
        try: r = json.loads(ln)
        except ValueError: continue
        if not isinstance(r, dict) or not isinstance(r.get("at"), (int, float)) or time.strftime("%Y-%m-%d", time.localtime(r["at"])) != day: continue
        if r.get("result") in ("refused", "denied"): rf += 1
        elif r.get("op") == "add_task": ad += 1
        elif r.get("op") in STATUS_OPS: st += 1
    try: import dot_delivery; dl = dot_delivery.rate_line()      # #2626 counted delivery rate of the inspector -> dot link
    except Exception: dl = ""
    if not (st or ad or rf or dl): return ""
    line = f"Dot ops {day}: {st} status answers, {ad} tasks added, {rf} requests refused." + (" " + dl + "." if dl else "")
    if send is None:
        import owner_push as OP; send = OP.console_notice
    send(line); return line

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv: print("usage: dot_ops.py <op> [--arg k=v ...] | --daily-summary"); return 2
    if argv == ["--daily-summary"]: print(daily_summary() or "no dot activity today: nothing sent"); return 0
    op, args, i = argv[0], {}, 1
    sp = TI.rules()["dot_ops"].get(op) or {}; spec = {**sp.get("args", {}), **sp.get("optional", {})}   # #2196: optional args convert too
    while i < len(argv):
        if argv[i] == "--arg" and i + 1 < len(argv) and "=" in argv[i + 1]:
            k, v = argv[i + 1].split("=", 1); args[k] = int(v) if spec.get(k) in ("int", "flag") and v.isdigit() else v; i += 2
        else: print("unknown flag " + argv[i]); return 2
    r = call(op, args); print(r["out"] or r["reason"]); return 0 if r["ok"] else 1

if __name__ == "__main__": sys.exit(main())
