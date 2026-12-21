#!/usr/bin/env python3
"""#4687 The one way to clear `blocked` + `needs-orchestrator` of an issue: `python3 tools/runner/unblock.py <n> [--check]` (the logic is in startable.py)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import startable
if __name__ == "__main__": sys.exit(startable.main(sys.argv[1:]))
