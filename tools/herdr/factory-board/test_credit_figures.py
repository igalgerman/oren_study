"""#3612: the runner's credit figure (credit_pace) and the panel's credit balance (credit_budget.json) are built from ONE fixture and must not be
readable as the same thing: they agree, or the panel marks the pace figure as the month-limit headroom and carries the account balance next to it.
Run: python3 tools/herdr/factory-board/test_credit_figures.py"""
import json, os, sys, tempfile, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
os.environ.setdefault("OREN_TEST", "1")
import board as B
import credit_pace

NOW = 1_800_000_000                                       # 2027-01-15, inside the cycle that ends on the 29th
os.environ["OREN_API_CREDIT_FILE"] = os.path.join(tempfile.gettempdir(), "no-such-api-credit.json")
os.environ["OREN_CREDIT_CONFIG"] = os.path.join(tempfile.gettempdir(), "no-such-config.toml")

def fixture(month_spend):
    """-> (runs dir, cfg): the console note says 31 USD of credit left and `month_spend` of the 200 USD month limit used; the hand snapshot says 31."""
    d = Path(tempfile.mkdtemp())
    (d / "credit_review_ledger.jsonl").write_text(json.dumps({"ts": NOW - 100, "cost_usd": 0.0, "status": "ok"}), encoding="utf-8")
    bf = d / "budget.json"
    bf.write_text(json.dumps({"balance_snapshot_usd": 31.0, "snapshot_time": "2027-01-14", "next_refill": "2027-02-15", "monthly_credit_usd": 200}), encoding="utf-8")
    os.environ["OREN_CREDIT_BUDGET_FILE"] = str(bf)
    cfg = {"credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "console_balance_usd": 31, "console_month_spend_usd": month_spend, "console_note_date": "2027-01-10"}}
    return d, cfg

class Figures3612(unittest.TestCase):
    def both(self, month_spend):
        d, cfg = fixture(month_spend)
        run = credit_pace.compute(cfg, d, NOW, date(2027, 1, 15))
        c = B._credit(d, NOW, cfg)
        return run, c

    def test_limit_used_up_the_panel_says_the_pace_figure_is_the_limit_headroom(self):
        run, c = self.both(200)                              # the month limit is used up, the account still holds 31
        self.assertEqual(c["pace"]["left"], round(run["balance"], 2))             # the panel shows the runner's own figure
        self.assertIn(f"{run['balance']:.2f} USD left", run["line"])               # the runner's line says the same number
        self.assertEqual((c["pace"]["left"], c["balance"]), (0.0, 31.0))          # ... and it is NOT the account balance
        self.assertTrue(c["pace"]["by_limit"], "a figure that differs from the account balance must be marked as the limit headroom")
        self.assertEqual(c["pace"]["account"], c["balance"])                      # the account balance travels with it, so the panel can label both

    def test_no_limit_pressure_the_two_figures_agree(self):
        run, c = self.both(50)                               # 150 headroom, 31 credit: the credit is the smaller cap
        self.assertEqual(c["pace"]["left"], c["balance"])
        self.assertFalse(c["pace"]["by_limit"])

    def test_any_disagreement_is_always_marked(self):
        for spend in (0, 50, 169, 170, 190, 200, 260):
            run, c = self.both(spend)
            if abs(c["pace"]["left"] - c["balance"]) > 0.01: self.assertTrue(c["pace"]["by_limit"], f"month spend {spend}: unmarked disagreement")

if __name__ == "__main__": unittest.main()
