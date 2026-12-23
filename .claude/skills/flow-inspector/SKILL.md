---
name: flow-inspector
description: Inspector rules moved out of FLOW.md: the owner asks ledger (#2602). Use when you are the inspector, send anything to the inspector, or touch ask_ledger.py.
---
# flow-inspector (moved from FLOW.md, #4909; text unchanged)

## Owner asks ledger (#2602)
Each owner chat message is split into items, each ONE line in the private ledger (`tools/runner/ask_ledger.py`, file `ask_ledger.json` in the private folder, never GitHub): the owner's words, the issue number or the answer given, the status. The inspector runs `python3 tools/runner/ask_ledger.py add "<message>"` at the start of its turn and closes every item with `file <id> <issue>` or `answer <id> <text>`; `list` shows the queue (a repeated ask is `REPEAT`, keeps its first date and is listed first). An item with no issue or answer after 10 min raises ONE alarm to the orchestrator (watchdog `ask_ledger_tick`, every loop; ids and counts only). Before ending a reply the inspector prints `python3 tools/runner/ask_ledger.py check` (`asks: asked N, answered or filed N`); a mismatch exits 1 and the Stop hook `.claude/hooks/ask_gate.py` lists the open items and blocks the inspector's reply (other roles never; fails open on error). Test: `tools/runner/test_ask_ledger.py`.
