---
name: flow-inspector
description: Inspector rules moved out of FLOW.md: what is sent to the inspector (noise rules, #2356) and the owner asks ledger (#2602). Use when you are the inspector, send anything to the inspector, or touch ask_ledger.py.
---
# flow-inspector (moved from FLOW.md, #4909; text unchanged)

## Inspector noise (#2356)
- Executor and orchestrator send the inspector only `NEEDS OWNER:` / `NEEDS YOU:` (an answer to its ask is `NEEDS YOU:`), max 3 lines + a report path; status/FYI: `journal_events.py note <source> <text>` (#3357). Over 5 untagged a day: ONE alarm to the orchestrator (`inspector_notes.py`, nightly).
- Roy: a plain status ask uses `STATUS` (answered by script); a do-this ask uses `DO <task>` (#3716; dot-protocol.md); a track-this ask uses `ADD TASK` (an ADD TASK that names the owner, a priority, an approval or a decision is filed AND still reaches the inspector, guard in `dot_exec.py`). Anything the script cannot answer with certainty (analysis, why, plans, free text, `ASK`) reaches the inspector.
- Moved: `REFRESH ... restarted` -> watchdog log only (`REFRESH FAILED` still to the inspector); owner-order-open-2h -> orchestrator only; relayed cloud worker reports -> orchestrator.
- Never filtered: owner chat and shell, owner Slack text and yes/no, DOT APPROVAL COUNTS, TIERS ALARM, hard-stop refusals, FACTORY NO, ROY REQUEST UNANSWERED, DOT NO ACK, refused posts, instant alarms, REFRESH FAILED, any NEEDS OWNER line.

## Owner asks ledger (#2602)
Each owner chat message is split into items, each ONE line in the private ledger (`tools/runner/ask_ledger.py`, file `ask_ledger.json` in the private folder, never GitHub): the owner's words, the issue number or the answer given, the status. The inspector runs `python3 tools/runner/ask_ledger.py add "<message>"` at the start of its turn and closes every item with `file <id> <issue>` or `answer <id> <text>`; `list` shows the queue (a repeated ask is `REPEAT`, keeps its first date and is listed first). An item with no issue or answer after 10 min raises ONE alarm to the orchestrator (watchdog `ask_ledger_tick`, every loop; ids and counts only). Before ending a reply the inspector prints `python3 tools/runner/ask_ledger.py check` (`asks: asked N, answered or filed N`); a mismatch exits 1 and the Stop hook `.claude/hooks/ask_gate.py` blocks the inspector's reply (other roles never; fails open on error). Test: `tools/runner/test_ask_ledger.py`.
