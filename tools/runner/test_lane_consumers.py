# #3062: every lane / ready counter reads the ONE working-lane definition (lane_count.working). A consumer that counts `in-progress` labels by its own rule fails
# here BY NAME. python3 tools/runner/test_lane_consumers.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import ast, sys
from pathlib import Path
D = Path(__file__).resolve().parent
# consumer name -> (file, function)
# select() (runner.py) is left out on purpose: it is the lane-cap READER that takes the `off` set the consumers above build from lane_count.working, and it must keep
# the canary-slot arithmetic (in-progress canaries minus off runs) itself; it never produces a lane count of its own for display or alarms.
CONSUMERS = {
    "lane cap (core limit)":     ("runner_gov.py", "core_limit_pass"),
    "lane cap (pass choice)":    ("runner.py", "pass_choice"),
    "lane cap (run pass)":       ("runner.py", "run_pass"),
    "lane floor / idle alarm":   ("watchdog.py", "idle_alarms"),
    "lane-cap-old (alarms)":     ("watchdog.py", "alarms_once"),
    "lane line (live idle)":     ("watchdog.py", "live_idle_full"),
    "no-progress alarm":         ("watchdog.py", "progress_alarm_tick"),
}

def own_count(src, fn):
    """True when function fn tests the in-progress label itself (an `"in-progress" in labels` test in code)."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == fn:
            for n in ast.walk(node):
                if isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant) and n.left.value == "in-progress" and isinstance(n.ops[0], ast.In): return True
    return False

def bad(consumers=CONSUMERS):
    out = []
    for name, (f, fn) in consumers.items():
        src = (D / f).read_text(encoding="utf-8")
        if own_count(src, fn): out.append(f"{name}: {f}:{fn} counts 'in-progress' by its own rule (use lane_count.working)")
    return out

# the checker itself: it sees an own count and a clean reader
assert own_count('def f(i):\n    return sum("in-progress" in x["labels"] for x in i)\n', "f")
assert not own_count('def f(i):\n    import lane_count\n    return len(lane_count.working(i))\n', "f")
b = bad()
assert not b, "consumers with their own lane count:\n  " + "\n  ".join(b)
print("ok")
