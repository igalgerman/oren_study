# Executor state (HANDOFF NOW 2026-12-03 16:05: no open task, no sub-agent or watcher running)
## Now
- Nothing open. Every item waits for a TASK message; no checkpoint exists.
- Older detail: docs/agents/executor-history.md (working tree, uncommitted: no PRs by me).
## Done 3 Dec (all reported to inspector t60h)
- board-running (cause: Running now = lanes.json + live issue locks only; fix = count run-N windows, already merged as 1802), progress-alarm-1203, retro-effect (reports/retro-effect-3dec.md: 13 of 21 retro recs fixed, 6 not found), chatgpt-channel (reports/chatgpt-channel-3dec.md).
- Slack: owner script reports/owner-scripts/slack-setup.py (old slack-poc.py = stub), manifest slack-manifest-v2.json (app factory-link, socket mode), tokens in ~/.oren/slack (old ~/.oren/slack-poc still read). Owner OK on issue 1828 covers: diagnose, one POC-002 reply (DONE 15:53), one POC-003 mention post (DONE 15:56). Result: Roy did NOT answer a bot mention. Channel id C0CP3K7GT4N is PUBLIC. Permanent bridge = issue 1831, not built; no more Slack posts without a new owner yes.
- handoff save of 3 Dec 13:xx was killed by low memory once; state shrunk to under 4000 chars.
## Rules in force
- Role file docs/roles/EXECUTOR.md. No PRs/branches/pushes by me; code goes as issues via orchestrator; filing issues allowed (tools/file.py after duplicate check).
- Owner scripts: agents never run them, except where the owner said yes directly (recorded on an issue) for that script only.
- Non-code tasks may come from the inspector; report to sender + one line to orchestrator.
- Owner-asked work never limited; no unasked usage reports; Opus only when the task says owner asked (marker owner-opus).
- Never print secrets or the kid's name; no play data on GitHub.
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc, MSYS_NO_PATHCONV=1, single-quote text, no backticks. Python: /c/Users/97254/miniforge3/python.exe.
- Reports C:\work\Oren_study\reports\; queue log C:\work\Oren_study\executor_queue.md.
