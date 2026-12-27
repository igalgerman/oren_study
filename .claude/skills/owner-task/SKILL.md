---
name: owner-task
description: Owner worker (#2649). Start a worker for any task the owner names ("work on this: ..."), local herdr tab owner-task-<issue> (default) or cloud. Use when the owner tells the inspector or any session a task to do now.
---
Run the ONE command (same code path as the inspector):

`python3 tools/runner/owner_task.py start --where local|cloud --quote '<the owner's own words>' '<task in plain words>'`

- The quote is required (refused without it, #608). Dot relay: add `--via dot --from-owner --user <verified id> --thread <ts> --order-thread <ts>`; unsure = ask the owner first, then `--unsure --confirmed`.
- Another machine (#5325): only when the owner names it: `--where <machine>` (a name in `worker_machines`; none by default); move a worker: `python3 tools/runner/owner_task.py move-to <issue> local|<machine>`.
- Print its one line (tab name or cloud link) to the owner. No cap on count; the governor only warns.
- Usage: `python3 tools/runner/owner_task.py usage [--day|--week]`.
- Follow-up (#2881): `python3 tools/runner/owner_task.py follow-up <issue> --same-task '<text>'`, only to clarify the SAME task. New work, even a small add-on, gets its own issue (`start`). Piling new work on a running worker led to two builds of one change.
- The owner says Codex ("run #n with Codex"): not this command; use `python3 tools/runner/codex_task.py` as in `docs/agents/codex.md` (#4087), and tell them the plan percent before and after.
- Progress file (#4830): every owner worker keeps `<reports_dir>/owner-task-<issue>-progress.md` (setting `reports_dir`, tools/runner/config.toml with config.local.toml over it; holds: done, in progress, next, owner decisions) and updates it after every step; its first message says so. A restarted or replacement worker reads that file FIRST and resumes from it. The ~120k context notice (setting `handoff_owner_task_tokens`) tells the worker to update the file before it is restarted.
- Auto-close (#4910): the watchdog closes a worker's tab when it is DONE (PR merged, issue closed, or RESULT: DONE) and quiet: 10 min when it said `RESULT: DONE`, else 30 min; never within 30 min of the owner's last message. Never while work remains: its parent issue (body `Parent: #n`, `Part of #n`, `on issue n`) is still open, or its progress file lists open items (`- [ ]` lines, or bullets under a `Next` / `In progress` heading). The owner says keep it open: `python3 tools/runner/owner_task.py keep-open <issue>` (label `keep-open`; never closed until he says close: `... keep-open <issue> --off`).
