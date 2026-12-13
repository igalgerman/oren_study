# #3343: one task-and-report rule, kept in FLOW.md. python tools/runner/test_task_report_rule_3343.py
import os; os.environ["OREN_TEST"] = "1"
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def rd(p): return (ROOT / p).read_text(encoding="utf-8")
FILES = ["FLOW.md", "ORCHESTRATOR.md", "docs/agents/orchestrator-reference.md", "docs/roles/EXECUTOR.md",
         "docs/roles/INSPECTOR_HANDOFF.template.md", "tools/runner/recover.py"]
bad = [f for f in FILES if re.search(r"FYI to the orchestrator", rd(f), re.I)]
assert not bad, bad
assert "Task and report rule" in rd("FLOW.md"), "FLOW.md must hold the rule once"
assert rd("FLOW.md").count("**Task and report rule**") == 1
for f in FILES[1:5]:
    assert "FLOW.md" in rd(f), f + " must link to FLOW.md"
# no 'hc keys ... enter' step except for HANDOFF NOW
for f in ["docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md", "ORCHESTRATOR.md"]:
    for line in rd(f).splitlines():
        if re.search(r"hc keys[^\n]*enter", line): assert "HANDOFF NOW" in line, (f, line[:100])
# the executor's report section answers whoever sent the task, not only the orchestrator
_ex = rd("docs/roles/EXECUTOR.md"); _sec = _ex.split("## How you report")[1].split("\n## ")[0]
assert "msg.py send orchestrator" not in _sec and "whoever sent" in _sec and "msg.py send <sender>" in _sec, _sec
# relay_report docstring names the orchestrator (what the code does)
src = rd("tools/runner/runner.py"); i = src.index("def relay_report")
doc = src[i:i + 300]; assert "orchestrator" in doc and "inspector" not in doc.split('"""')[1], doc
# one control-session count, one observer schedule (every 3 h)
assert "4 control sessions" in rd("ORCHESTRATOR.md")
for f in ["docs/agents/flow-observer.md", "docs/agents/cloud-tasks.md", "tools/runner/ai_observer.py", "tools/runner/config.toml"]:
    assert not re.search(r"hourly (cloud|CLOUD)|every hour", rd(f)), f + ": observer says hourly"
print("ok #3343 task-and-report rule")
