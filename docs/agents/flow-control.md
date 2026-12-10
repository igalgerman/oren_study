# Control sessions and models (moved out of FLOW.md, #1322)
Read it when you hand off, restart or refresh a control role, or change its model.

Control sessions (#923): each role keeps a short rolling state file and hands off with `python tools/runner/handoff.py save <role>` (kept on this PC only, nothing public, #2964; private notes in `~/.oren/roles/`); `python tools/runner/recover.py refresh <role>` hands off and restarts an idle role fresh (same Remote Control name, never `--continue`).
Control models (#1128): `[control_models]` in `tools/runner/config.toml` is the ONE place for each control role's model + effort; every restart path starts from it, and a change is logged in `.runs/handoff.log`. A `/model` switch by hand lasts only until the next restart: change the config to keep it.


## Inspector noise (#2356)
- Executor and orchestrator send the inspector at most 3 lines, each starting `NEEDS OWNER:` / `NEEDS YOU:` / `FYI:`, plus the path of the full report file (never the report itself).
- Roy: a plain status ask uses `STATUS` (answered by script); a track-this ask uses `ADD TASK` (an ADD TASK that names the owner, a priority, an approval or a decision is filed AND still reaches the inspector, guard in `dot_exec.py`). Anything the script cannot answer with certainty (analysis, why, plans, free text, `ASK`) reaches the inspector.
- Moved: `REFRESH ... restarted` -> watchdog log only (`REFRESH FAILED` still to the inspector); owner-order-open-2h -> orchestrator only; relayed cloud worker reports -> orchestrator.
- Never filtered: owner chat and shell, owner Slack text and yes/no, DOT APPROVAL COUNTS, TIERS ALARM, hard-stop refusals, FACTORY NO, ROY REQUEST UNANSWERED, DOT NO ACK, refused posts, instant alarms, REFRESH FAILED, any NEEDS OWNER line.
