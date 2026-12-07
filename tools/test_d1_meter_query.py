"""#2664: the D1 meter query must use only filter keys Cloudflare knows (datetimeHour_geq / _lt)."""
import importlib.util, re
from pathlib import Path
spec = importlib.util.spec_from_file_location("d1m", Path(__file__).parent / "d1_meter.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
m = re.search(r"filter:\{([^}]*)\}\)\{sum", M.QUERY)
assert m, "no d1AnalyticsAdaptiveGroups filter in QUERY"
keys = sorted(k.strip() for k in re.findall(r"(\w+)\s*:", m.group(1)))
assert keys == ["datetimeHour_geq", "datetimeHour_lt"], keys
assert "datetimeGt" not in M.QUERY and "datetimeLt" not in M.QUERY
print("ok")
