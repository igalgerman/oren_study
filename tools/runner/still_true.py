"""#4343 part 1B: the shared "still true" check of the task-hygiene design (section 13). No model, no gh, no file: pure and injectable.
Every automatic filer registers ONE small function `fn(info) -> bool` that answers "is the condition still true now?"; the filer asks it before an issue is
made ready, the pre-start check (Build 2) asks the same function again before a start.
- register(kind, fn) / unregister(kind) / registered(kind)
- check(kind, info) -> True | False | None  (None = no verdict: no check registered, flag `still-true` off, or the check could not read)
- ready_after(kind, info, passes=None, key=None, need=None) -> bool: True when the issue may be made READY. No check registered, or the flag is off = True (a filer
  with no check behaves as today). A check that says False resets the count and holds; a check with no verdict holds and keeps the count. `need` passes in a row
  (NEED: alarm-text 2 = "ready only after it passes twice", health 2 = "still bad on a second read"; others 1). `passes` is the caller's dict (persisted by the caller);
  without one a module dict is used.
The four builtin checks (main-red, deploy, health, alarm-text) read plain fields of `info`; filers may register their own over them."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hygiene_flags as HF

NEED = {"alarm-text": 2, "health": 2}
_REG, _PASSES = {}, {}

def register(kind, fn): _REG[kind] = fn
def unregister(kind): _REG.pop(kind, None)
def registered(kind): return kind in _REG

def check(kind, info=None):
    fn = _REG.get(kind)
    if fn is None or not HF.on("still-true"): return None
    try:
        v = fn(info or {})
    except Exception:
        return None
    return None if v is None else bool(v)

def ready_after(kind, info=None, passes=None, key=None, need=None):
    if not registered(kind) or not HF.on("still-true"): return True
    p = _PASSES if passes is None else passes
    k = str(key if key is not None else (info or {}).get("id", kind))
    v = check(kind, info)
    if v is None: return False
    p[k] = (int(p.get(k, 0)) + 1) if v else 0
    ready = v and p[k] >= int(NEED.get(kind, 1) if need is None else need)
    if not ready: HF.acted("still-true")      # #5907: it held one back
    return ready

# builtin checks: red main = the latest read of the head is still a failure; deploy failed = the deploy status is not success and not only a superseded/pregen run was
# cancelled; health = the metric is still red; alarm text = the alarm key is still raised.
register("main-red", lambda i: i.get("kind") == "red" and i.get("failed", 1) > 0)
register("deploy", lambda i: i.get("status") not in ("success", "superseded") and not i.get("superseded_only"))
register("health", lambda i: i.get("c") == "r")
register("alarm-text", lambda i: bool(i.get("active")))
