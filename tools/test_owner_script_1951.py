"""#1951: the owner script sets balance_snapshot_usd + snapshot_time: --check changes nothing, backup first, unexpected file = nothing changed,
unknown flag = exit 2. Run: python3 tools/test_owner_script_1951.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "1951_credit_snapshot.py"
spec = importlib.util.spec_from_file_location("owner1951", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="oh-")
def budget(obj):
    p = Path(tempfile.mkdtemp(prefix="b1951-")) / "credit_budget.json"; p.write_text(json.dumps(obj), encoding="utf-8"); return p
p = budget({"monthly_credit_usd": 200, "balance_snapshot_usd": 129.22, "snapshot_time": "2026-12-02T22:27:00"}); before = p.read_bytes()
assert m.main(87.5, check=True, path=p) == 0 and p.read_bytes() == before and not list(Path(os.environ["OREN_HOME"]).rglob("*.json")), "--check changes nothing"
assert m.main(87.5, path=p, now=1796400000) == 0
f = json.loads(p.read_text(encoding="utf-8"))
assert f == {"monthly_credit_usd": 200, "balance_snapshot_usd": 87.5, "snapshot_time": "2026-12-04T16:00:00Z"}, f
baks = list((Path(os.environ["OREN_HOME"]) / "backups").rglob("credit_budget.json")); assert len(baks) == 1 and baks[0].read_bytes() == before, "backup first"
for bad in (budget([1, 2]), Path(tempfile.mkdtemp()) / "missing.json"):
    assert m.main(10, path=bad) == 1, bad
q = budget({"a": 1}); qb = q.read_bytes(); assert m.main(-3, path=q) == 1 and q.read_bytes() == qb, "a non-positive amount changes nothing"
r = subprocess.run([sys.executable, str(SCRIPT), "10", "--force"], capture_output=True, text=True, env={**os.environ, "OREN_CREDIT_BUDGET_FILE": str(q)})
assert r.returncode == 2 and q.read_bytes() == qb, "unknown flag = exit 2, nothing changed"
print("ok #1951 owner script")
