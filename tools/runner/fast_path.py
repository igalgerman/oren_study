"""#2596 Fast path: urgent runner/tooling fixes start at once, in their own lane slot, with review and CI in parallel; the PR merges only when green.
Written in docs/agents/flow-runner.md ('Fast path').
Three entries, one flow: SOS (factory stalled, #2595), WARNING (working lanes differ from allowed lanes, #2597, or another warning state; the
orchestrator owns it) and OWNER (the owner said do it now). Labels: `fast-path` (SOS + warning, needs a `Reason:` line) and `owner-now`
(needs the owner's own verified words). Scope: runner and tooling files only, never the game. Hard stops stay: settings, permissions, paid API,
secrets, force push, merging without green CI, a used-up week.
Pure functions; runner.select() gives a ready fast issue one extra slot (config `fast_lanes`, default 1) and queue_key puts owner-now first.
`settle` reverts the live local change when review or CI fails; `log_use` writes the one log line per use (time, why, files, outcome)."""
import json, os, posixpath, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); import trust
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
FAST, NOW = "fast-path", "owner-now"
LOG = "fast_path.log"
PATHS = ("sos", "warning", "owner")
GAME_LABELS = ("core", "game")                  # a fast task is never game work
SCOPE_OK = ("tools/", "docs/agents/")      # NOT .claude/ (settings, permissions and hooks live there: a hard stop)
KINDS = {"sos": "fast-sos", "warning": "fast-warning"}
REASON = re.compile(r"^\s*Reason:\s*(\S.*)$", re.M | re.I)

def is_fast(labels):
    return bool({FAST, NOW} & set(labels or ()))

def urgent(labels):
    """The pace hold and the governor stop do not hold a fast task back (the week stop at 99 % still does: stop_filter)."""
    return is_fast(labels)

def in_scope_labels(labels):
    """select(): a fast task with a game/core label gets no fast slot."""
    return not (set(GAME_LABELS) & set(labels or ()))

def scope_ok(files):
    """'' when every file is runner/tooling/docs, else why not. The game folder and anything else is never a fast-path change."""
    files = list(files or ())
    if not files: return "no files named: a fast-path change lists its files"
    bad = [f for f in files if not posixpath.normpath(str(f).replace("\\", "/")).startswith(SCOPE_OK)]      # #5924: "tools/../x" is x
    return f"out of scope (the game and other files never use the fast path): {', '.join(bad)}" if bad else ""

def kind_label(kind):
    """The label that names a fast-path kind in the log: 'sos' -> fast-sos, 'warning' -> fast-warning, else ''."""
    return KINDS.get(kind, "")

def path_of(labels):
    """The log's path name from the labels: owner (owner-now), warning / sos (fast-sos, fast-warning next to fast-path), else 'unset'."""
    l = set(labels or ())
    if NOW in l: return "owner"
    for k, lab in KINDS.items():
        if lab in l: return k
    return "unset"

def owner_order_ok(src, owner_id):
    """'' when `src` is the owner's own order, else why not. src (all keys optional):
    via 'chat' + quote                                       -> the owner's words in chat
    via 'slack' + user + quote + thread == order_thread      -> Slack text from the owner's verified user id, same thread
    via 'dot' + from_owner + user + quote + same thread      -> Dot relays the owner with the verified Slack user id and the quote;
                                                                Dot unsure = the owner confirms first (`unsure` + `confirmed`)
    via 'dot' + relay_switch + the verified Dot id + quote + same thread -> only while the private switch dot/relay_owner_order is on and under its daily cap (#3715, dot_do.py)
    Anything else (Dot ACK or idea, a bot, an agent, text without a quote) is never an owner order (#608)."""
    src = src or {}; via = src.get("via"); quote = (src.get("quote") or "").strip()
    if via not in ("chat", "slack", "dot"): return "not the owner's own words (only chat, verified Slack or a verified Dot relay count)"
    if not quote: return "no owner quote"
    if via == "chat": return ""
    relay = via == "dot" and bool(src.get("relay_switch"))      # #3715 the verified Dot id stands for the owner only while his private switch is on (dot_do.relay_ok)
    if relay:
        import dot_do; why = dot_do.relay_ok(src.get("user"), task=src.get("task"), quote=src.get("quote"), thread=src.get("thread"))
        if why: return why
    elif not owner_id or src.get("user") != owner_id: return "author is not the owner (no verified owner Slack user id)"
    if not src.get("thread") or src.get("thread") != src.get("order_thread"): return "not the same thread as the order"
    if via == "dot" and not relay:
        if not src.get("from_owner"): return "Dot does not say it is from the owner"
        if src.get("unsure") and not src.get("confirmed"): return "Dot is unsure: the owner confirms first"
    return ""

def label_refused(label, texts, src, owner_id):
    """The labeler: '' when `label` may be set. fast-path needs a `Reason: <one line>`; owner-now needs the verified owner order."""
    if label == FAST:
        t = texts if isinstance(texts, (list, tuple)) else [texts]
        return "" if any(REASON.search(x or "") for x in t) else "label 'fast-path' refused: no reason line. Add `Reason: <why>` first."
    if label == NOW:
        why = owner_order_ok(src, owner_id)
        return f"label 'owner-now' refused: {why}" if why else ""
    return ""

def trusted_texts(d):
    """#5924: the issue body and the comments of trusted authors only (a `Reason:` line of anyone else counts for nothing)."""
    return [d.get("body", "")] + [c.get("body", "") for c in trust.only(d.get("comments", []))]

def log_use(n, path_, why, files, outcome, path=None, now=None):
    """ONE line per use, appended to .runs/fast_path.log: time | issue | path | why | files | outcome. Returns the line."""
    t = time.strftime("%Y-%m-%d %H:%M", time.localtime(now or time.time()))
    one = lambda s: " ".join(str(s).split())
    line = f"{t} | #{n} | {path_} | {one(why)} | {', '.join(files or []) or '-'} | {one(outcome)}"
    p = Path(path or RUNS / LOG)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f: f.write(line + "\n")
    except OSError: pass
    return line

def revert_cmd(shas):
    return ["git", "revert", "--no-edit", *shas]

def settle(n, shas, check, revert, path=None, why="", files=(), now=None, reason=""):
    """The live local change of fast-path issue n (commits `shas`, oldest first) after the review/CI result `check` ('green' or anything else):
    green = 'merged' (the PR merges as usual); not green = revert(shas newest first) -> 'reverted', or 'revert-failed' (said loudly, logged).
    Every outcome is one log line."""
    if check == "green": out = "merged"
    elif not shas: out = "red (nothing live to revert)"
    else: out = "reverted" if revert(list(reversed(shas))) else "revert-failed"
    log_use(n, why or "-", reason or why, list(files), f"{out} (check {check})", path=path, now=now)
    return out

def _git(checkout, args, timeout):
    """git in `checkout`: UTF-8 output (#1111), no console window on the owner's PC (#1861)."""
    import subprocess
    return subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=__import__("runner").no_window())

def live_shas(n, checkout, run=None):
    """The live local commits of fast-path issue n: commits of the checkout not on origin/main whose message has the line `Fast-path: #n`
    (the worker writes it on every live commit), oldest first. [] when none or git fails."""
    try:
        r = (run or (lambda a: _git(checkout, a, 60)))(
            ["log", "--reverse", "--format=%H", f"--grep=^Fast-path: #{n}$", "origin/main..HEAD"])
        return r.stdout.split() if r.returncode == 0 else []
    except Exception: return []

def finish(n, result, labels, checkout, files=(), path=None, now=None):
    """The end of a run of a fast-path issue: `result` is the string process() returned. DONE -> merged; BLOCKED -> the check failed:
    the live commits are reverted (git revert in `checkout`); anything else (PARKED, ...) is still waiting. Not a fast task -> None.
    Writes the one log line (path, why = the result line, files)."""
    if not is_fast(labels): return None
    res = str(result or "")
    if res.startswith("DONE"): check = "green"
    elif res.startswith("BLOCKED") or res.startswith("STUCK"): check = "red"
    else: return "waiting"
    def revert(shas):
        r = _git(checkout, revert_cmd(shas)[1:], 120)
        if r.returncode != 0: _git(checkout, ["revert", "--abort"], 60)
        return r.returncode == 0
    return settle(n, live_shas(n, checkout) if check == "red" else [], check, revert, path=path, why=path_of(labels), files=files, now=now, reason=res[:80])

def _owner_id():
    """The owner's verified Slack user id, read by slack_bridge.load_conf from the private folder; '' when unreadable."""
    try:
        import slack_bridge
        c = slack_bridge.load_conf()
        return c.owner_id if c else ""
    except Exception: return ""

def main(argv=None):
    """CLI (the labeler and the log):
    fast_path.py label <issue> fast-path --kind sos|warning   |   label <issue> owner-now [--via chat|slack|dot --quote T --user U --thread TS --order-thread TS --from-owner --unsure --confirmed]
    fast_path.py log <issue> <sos|warning|owner> <why> <outcome> [file ...]
    fast_path.py scope <file> ...     (exit 2 = a file is out of scope)"""
    import argparse
    a = list(sys.argv[1:] if argv is None else argv)
    if a and a[0] == "scope":
        why = scope_ok(a[1:]); print(why or "in scope"); return 2 if why else 0
    if a and a[0] == "log" and len(a) >= 5:
        print(log_use(a[1], a[2], a[3], a[5:], a[4])); return 0
    if a and a[0] == "label" and len(a) >= 3:
        ap = argparse.ArgumentParser(prog="fast_path.py label"); ap.add_argument("issue"); ap.add_argument("label")
        for k in ("via", "quote", "user", "thread", "order-thread", "kind"): ap.add_argument("--" + k, default="")
        for k in ("from-owner", "unsure", "confirmed"): ap.add_argument("--" + k, action="store_true")
        try: o = ap.parse_args(a[1:])
        except SystemExit: return 2
        import runner as R
        rc, out = R.gh("issue", "view", o.issue, "--json", "body,comments")
        d = json.loads(out) if rc == 0 else {}
        texts = trusted_texts(d)
        src = {"via": o.via, "quote": o.quote, "user": o.user, "thread": o.thread, "order_thread": o.order_thread, "from_owner": o.from_owner, "unsure": o.unsure, "confirmed": o.confirmed}
        why = label_refused(o.label, texts, src, _owner_id()) if o.label in (FAST, NOW) else "only fast-path or owner-now"
        if not why and o.label == FAST and not kind_label(o.kind): why = "label 'fast-path' needs --kind sos|warning (the log names the path)"
        if why: print(why); return 2
        extra = ["--add-label", kind_label(o.kind)] if o.label == FAST else []
        print(R.gh("issue", "edit", o.issue, "--add-label", o.label, *extra)[1]); return 0
    print(main.__doc__); return 2

if __name__ == "__main__": sys.exit(main())
