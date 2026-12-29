"""#5309: the run folder without the runner module (#5283: its import took 2.5 s). The runner's own folder when it is loaded, else RUNNER_RUNS, else .runs here."""
import os, sys
from pathlib import Path

def runs():
    R = sys.modules.get("runner")
    return R.RUNS if R else Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
