"""#4344 part 2B: the owner's own tasks at intake (no card). Run: python3 tools/runner/test_task_class.py
Checks of design section 16, part 2B. Pure functions, no gh, no model, never the owner channel."""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import task_class as T

fails = []
def check(name, ok, extra=""):
    if not ok: fails.append(name + (": " + str(extra) if extra else ""))

def iss(n=1, labels=(), title="t", body="", author="x"):
    return {"number": n, "title": title, "body": body, "labels": list(labels), "author": {"login": author}}

# ---- 1. one sample per group ----
check("owner label", T.classify(iss(labels=["owner-order", "creator:agent"])) == "owner")
for lab in ("owner-decision", "owner-reported", "owner-now", "owner-worker", "keep-owner", "ready-for-human"):
    check("owner label " + lab, T.classify(iss(labels=[lab])) == "owner", lab)
check("creator tag owner", T.classify(iss(labels=["creator:owner"])) == "owner")
check("careful: core on a factory task", T.classify(iss(labels=["creator:health", "core"])) == "careful")
for lab in ("game", "area:game", "P0", "express", "in-progress", "manual"):
    check("careful label " + lab, T.classify(iss(labels=["creator:agent", lab])) == "careful", lab)
check("careful: epic parent", T.classify({**iss(labels=["creator:agent"]), "epic_parent": True}) == "careful")
check("careful: open PR", T.classify({**iss(labels=["creator:agent"]), "open_pr": True}) == "careful")
check("ordinary: a script's issue", T.classify(iss(labels=["creator:followup", "P3"], title="Follow-up: x")) == "ordinary")
check("ordinary: a role session's issue", T.classify(iss(labels=["creator:agent"])) == "ordinary")
check("hands-off: privacy", T.classify(iss(labels=["creator:agent"], title="Show the kid's privacy settings")) == "hands-off")

# ---- 2. hands-off: privacy, money, security, a secret, and an owner's task with a game label ----
for what, kw in (("privacy", dict(body="Reduce what the play log keeps.")), ("play data", dict(title="Where the play data goes")),
                 ("money", dict(title="Lower the paid limit of the API")), ("billing", dict(body="Check the billing cap")),
                 ("security", dict(body="Close a security hole in the proxy")), ("a secret", dict(body="Rotate the secret in the workflow")),
                 ("an api key", dict(body="the API key is read from env"))):
    check("hands-off " + what, T.classify(iss(labels=["creator:agent"], **kw)) == "hands-off", what)
    check("hands-off beats owner " + what, T.classify(iss(labels=["owner-order"], **kw)) == "hands-off", what)
for g in ("game", "area:game", "core"):
    check("owner's task with a game label is hands-off: " + g, T.classify(iss(labels=["owner-order", g])) == "hands-off", g)
check("a factory game task is careful, not hands-off", T.classify(iss(labels=["creator:agent", "game"])) == "careful")
check("tokens (usage) are not a secret", T.classify(iss(labels=["creator:agent"], body="tokens per merge went up")) == "ordinary")
check("label privacy", T.classify(iss(labels=["creator:agent", "privacy"])) == "hands-off")

# ---- 3. an issue it cannot place counts as the owner's ----
check("not a dict", T.classify(None) == "owner" and T.classify("x") == "owner")
check("no label list", T.classify({"number": 3, "title": "x"}) == "owner")
check("no creator tag and no machine title family", T.classify(iss(labels=["P2"], title="Make the home screen faster")) == "owner")
check("no tag but a machine title family is a factory task", T.classify(iss(labels=["P2"], title="Deploy failed")) == "ordinary")
check("odd input never raises", T.classify({"labels": [None, 3]}) in T.GROUPS)

# ---- 4. his body quote counts only on an issue by the owner or the bot ----
import trust
q = "Owner order (16 Dec): do it"
check("quote by the owner's account", T.classify(iss(labels=["creator:agent"], body=q, author=trust.OWNER)) == "owner")
check("quote by the bot", T.classify(iss(labels=["creator:agent"], body=q, author=trust.BOTS[0])) == "owner")
check("quote by a stranger is no owner order", T.classify(iss(labels=["creator:agent"], body=q, author="stranger")) == "ordinary")
check("a part keeps his label", T.classify({**iss(labels=["creator:agent"]), "part_of_owner_task": True}) == "owner")

# ---- 5. never held ----
check("owner never held", T.never_held(iss(labels=["owner-order"])))
check("careful never held", T.never_held(iss(labels=["creator:agent", "core"])))
check("hands-off never held", T.never_held(iss(labels=["creator:agent"], body="security")))
for lab in ("P0", "express", "bug", "main-red", "canary"):
    check("never held " + lab, T.never_held(iss(labels=["creator:health", lab])), lab)
check("main-red creator never held", T.never_held(iss(labels=["creator:main-red"])))
check("an ordinary issue can be held", not T.never_held(iss(labels=["creator:followup"])))

# ---- 6. flags: OWNER mark, one hint line, ASSUMED ----
check("OWNER mark", T.owner_flag_mark("owner") == " OWNER" and T.owner_flag_mark("ordinary") == "")
h = T.flag_line("owner", "Q2", "would undo the change merged on 12 Dec")
check("one hint line for an owner task", h.count("\n") == 0 and "Q2" in h and "not a hold" in h, h)
check("a hint line for a careful task", T.flag_line("careful", "READY", "x").startswith("Skeptic hint"))
check("no hint line for the others", T.flag_line("ordinary", "Q1", "x") == "" and T.flag_line("hands-off", "Q1", "x") == "")
check("ASSUMED line", T.assumed_line("take the  recommended\nreading") == "ASSUMED: take the recommended reading")

# ---- 7. over 20 percent of 20 owner orders doubtful: owner flags only on script-found conflicts ----
def lines(k, n=20): return [{"doubtful": i < k} for i in range(n)]
check("4 of 20 is not over 20 percent", not T.owner_flags_narrowed(lines(4)))
check("5 of 20 is over 20 percent", T.owner_flags_narrowed(lines(5)))
check("fewer than 20 orders: no verdict", not T.owner_flags_narrowed(lines(5, 10)))
check("only the last 20 count", not T.owner_flags_narrowed([{"doubtful": True}] * 30 + [{"doubtful": False}] * 20))

# ---- 8. the owner channel is never called (static and live) ----
src = (HERE / "task_class.py").read_text(encoding="utf-8")
check("task_class imports no owner channel module", not any(f"import {m}" in src for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo", "owner_action", "msg")))
import importlib
poisoned = []
for m in ("owner_q", "owner_card", "owner_push", "owner_cards", "owner_todo"):
    try: mod = importlib.import_module(m)
    except Exception: continue
    for name in dir(mod):
        fn = getattr(mod, name)
        if callable(fn) and not name.startswith("_") and getattr(fn, "__module__", "") == m:
            setattr(mod, name, lambda *a, _n=f"{m}.{name}", **k: poisoned.append(_n));
T.classify(iss(labels=["owner-order"])); T.flag_line("owner", "Q2", "x"); T.never_held(iss(labels=["owner-order"]))
check("the owner channel is never called", not poisoned, poisoned)

# ---- D5: kid-safety tasks are hands-off too (review of PR 4516) ----
for t in ("Kid safety: block outside links on the game screens", "Unsafe content filter for TTS sentences", "Child safety check for new missions", "Remove harmful content from the word lists"):
    check("hands-off kid-safety: " + t, T.classify(iss(labels=["creator:agent"], title=t)) == "hands-off", t)
check("label kid-safety", T.classify(iss(labels=["creator:agent", "kid-safety"], title="Review the new screen")) == "hands-off")
check("an ordinary title stays ordinary", T.classify(iss(labels=["creator:agent"], title="Speed up the build step")) == "ordinary")

if fails:
    print("FAIL:\n  " + "\n  ".join(fails)); sys.exit(1)
print("ok")
