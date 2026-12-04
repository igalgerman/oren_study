# Executor state (HANDOFF NOW 2026-12-04 ~12:35)
## Now
- Nothing running in my session. No cron. No background jobs pending.
- Done 4 Dec: dot-spam source (my live test, not a loop); branch 1900 already gone, PR ref still holds 7 commits, purge request text at reports/purge-request-1962.txt (owner submits to GitHub Support); issue 1962 commented; card for issue 875 marked answered; credit lane restarted: owner raised limit, jobs ok again (review 0.37, docs_drift 0.93 USD); issue 1983 (pause lane on usage-limit error, board credit tile misleading) and issue 1988 (credit_jobs.log cp1255 crash) filed.
- Open, not mine to act: balance snapshot needs the owner script 1951_credit_snapshot.py with 184.82 (agents never run it); table delivery of the Slack acceptance (inspector, --deliver --as inspector); prompt delivery to the dot channel (inspector posts).
- Live Slack acceptance (slack_accept.py --live, ~10 min, posts real requests): run 1 and 2 failed all rows; run 3 (12:00, files reports/slack-accept-live-1963a? and 1963b.txt) still NOT WORKING rows 1-5, row 6 PENDING. Dot study (reports/dot-study-1986.md, dot-prompt-big.md): dot answers only while a person-started session is alive; answers top-level ROY ACK/NACK but bridge wants a thread FACTORY OK/NO; dot_channel was the public oren-tasks (rename not run, owner not in it). When the inspector says the prompt is in place: re-run live, report table to inspector/orchestrator, do not deliver.
## Rules in force
- Role file docs/roles/EXECUTOR.md. No PRs/branches/pushes by me; code goes as issues (tools/file.py after duplicate check).
- Only the inspector posts to Slack. My Slack post and process-list (CimInstance) attempts were denied by the classifier: never retry or work around. Owner scripts: never run, never hand-edit the owner files in ~/.oren.
- Never print secrets, ids or the kid's name; no play data on GitHub. Reading Slack history is allowed read-only with ids masked.
- Sub-agents on Sonnet; Opus only with owner-opus marker.
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc, MSYS_NO_PATHCONV=1, single-quote text, no backticks. Python: /c/Users/97254/miniforge3/python.exe (use PYTHONIOENCODING=utf-8 for credit jobs).
- Long waits: run in nohup background to a file under TEMP/x, poll with a loop under 10 min.
- Reports C:\work\Oren_study\reports\; queue log C:\work\Oren_study\executor_queue.md.
