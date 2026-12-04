"""#1352 monthly API credit (direct API calls, never claude -p): off switch, owner gate, key only in the request header, refusal fallback, alert. Run: python3 tools/runner/test_api_credit.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
kf = os.path.join(tempfile.mkdtemp(), "key"); open(kf, "w").write("sk-test-123\n"); os.environ["OREN_API_KEY_FILE"] = kf
import json, sys, time
sys.argv.append("--dry-run")
import runner as R
import api_credit as A
import ai_governor as G

NOW = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))
sent = []; reply = {"type": "message", "content": [{"type": "text", "text": "ANS"}], "usage": {"input_tokens": 1000, "output_tokens": 500}}
def fake(url, headers, body, timeout):
    sent.append((url, headers, body))
    if isinstance(reply, Exception): raise reply
    return reply
A.POST = fake
def cfg(**k): R.CFG["api_credit"] = {"enabled": True, "jobs": ["ai_governor"], "monthly_usd": 10, "cycle_day": 1, "owner_confirmed_no_autoreload": True, **k}
def reset(): sent.clear(); A._save({})

assert R.CFG["api_credit"]["enabled"] is False and R.CFG["api_credit"]["owner_confirmed_no_autoreload"] is False   # shipped: off
R.CFG["api_credit"] = {"enabled": False, "jobs": ["ai_governor"]}; reset(); assert A.ask("ai_governor", "p", now=NOW) is None and not sent
cfg(enabled=True, owner_confirmed_no_autoreload=False); reset(); assert A.ask("ai_governor", "p", now=NOW) is None and not sent   # owner gate
cfg(); reset(); assert A.ask("ai_observer", "p", now=NOW) is None and not sent                                                         # job not listed
cfg(); reset(); assert A.ask("ai_governor", "hello", "sonnet", now=NOW) == "ANS"
url, h, b = sent[0]; assert url.endswith("/v1/messages") and h["x-api-key"] == "sk-test-123" and b["model"] == "claude-sonnet-5-5"
assert "ANTHROPIC_API_KEY" not in os.environ and "sk-test" not in json.dumps(A._load()) and A.spent(NOW) > 0
for _ in range(40): A.ask("ai_governor", "p", now=NOW)           # no stop at any share of the amount
assert len(sent) == 41
for bad in ({"type": "error", "error": {"message": "Your credit balance is too low"}}, RuntimeError("HTTP 400 credit balance too low sk-test-123")):
    reply = bad; assert A.ask("ai_governor", "p", now=NOW) is None
assert "sk-test" not in json.dumps(A._load())
# the governor asks the API first, then the claude path when refused
reply = {"type": "message", "content": [{"type": "text", "text": "{}"}], "usage": {}}; assert G.ask("x") == (True, "{}")
reply = {"type": "error", "error": {"message": "credit balance too low"}}; G.RUN = lambda *a, **k: __import__("subprocess").CompletedProcess(a, 0, "CLI", ""); assert G.ask("x") == (True, "CLI")   # refused -> the plain path
reply = RuntimeError("x"); G.RUN = lambda *a, **k: __import__("subprocess").CompletedProcess(a, 0, "CLI", ""); assert G.ask("x") == (True, "CLI")
cfg(enabled=False); assert G.ask("x") == (True, "CLI")
# missing key -> None
cfg(); reply = {"type": "message", "content": [{"type": "text", "text": "A"}]}; A.KEYFILE = A.Path(kf + "-none"); assert A.ask("ai_governor", "p", now=NOW) is None
# unused alert: once, only late in the cycle
cfg(); reset(); late = time.mktime((2026, 11, 26, 12, 0, 0, 0, 0, -1))
assert A.unused_alert(NOW) is None and "unused" in A.unused_alert(late) and A.unused_alert(late) is None
reset(); A._save({"calls": [{"at": late, "usd": 5}]}); assert A.unused_alert(late) is None
# #2053 the direct API spend (ai_governor) is also a ledger row, so the credit pace balance counts it (the console counts it; the ledger did not)
import credit_pace as CP, datetime as _dt
A.KEYFILE = A.Path(kf)
cfg(); reset(); reply = {"type": "message", "content": [{"type": "text", "text": "A"}], "usage": {"input_tokens": 1_000_000, "output_tokens": 0}}
LROW = A.Path(R.RUNS) / "credit_review_ledger.jsonl"; LROW.unlink() if LROW.exists() else None
assert A.ask("ai_governor", "p", "sonnet", now=NOW) == "A"
rows = [json.loads(l) for l in LROW.read_text(encoding="utf-8").splitlines()]
assert len(rows) == 1 and rows[0]["job"] == "ai_governor" and rows[0]["source"] == "api_credit" and abs(rows[0]["cost_usd"] - 3.0) < 1e-9 and rows[0]["ts"] == NOW, rows
_today = _dt.date(2026, 11, 20); _c = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200}}
assert abs(CP.compute(_c, R.RUNS, NOW, _today)["balance"] - 197.0) < 1e-9, "the pace balance counts the API spend"
reply = {"type": "error", "error": {"message": "x"}}; n = len(LROW.read_text(encoding="utf-8").splitlines()); A.ask("ai_governor", "p", now=NOW + 5)
assert len(LROW.read_text(encoding="utf-8").splitlines()) == n, "a refused call spent nothing: no row"
print("ok")
