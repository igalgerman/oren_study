---
name: owner-task
description: Owner worker (#2649). Start a worker for any task the owner names ("work on this: ..."), local herdr tab owner-task-<issue> (default) or cloud. Use when the owner tells the inspector or any session a task to do now.
---
Run the ONE command (same code path as the inspector):

`python3 tools/runner/owner_task.py start --where local|cloud --quote '<the owner's own words>' '<task in plain words>'`

- The quote is required (refused without it, #608). Dot relay: add `--via dot --from-owner --user <verified id> --thread <ts> --order-thread <ts>`; unsure = ask the owner first, then `--unsure --confirmed`.
- Print its one line (tab name or cloud link) to the owner. No cap on count; the governor only warns.
- Usage: `python3 tools/runner/owner_task.py usage [--day|--week]`.
