# Executor state (HANDOFF NOW 2026-12-04 07:53)
## Now
- Night watch ENDED (5 of 5 sent 07:30). No cron jobs left. Nothing running in my session.
- Owner (4 Dec): stop the 1906 chain (I closed 1906; runner still opened PR 1949 for it, told inspector). Owner wants only a working Slack line, quick live tests, no PR/CI chain, "not hours". All Slack testing moved to the inspector (owner was in wrong tab). Only the inspector role may post (slack_io.py ... --as inspector); I never post.
- Slack live tests 1-3 (inspector posts, I read bridge log): test 3 at 07:44: DM posted OK (log "out dm posted"); dot request only "out dot queued"; no ROY ACK test-2, no owner reply in 3 min; a "dropped in:subtype" flag every 60 s since 07:44. Bridge pid 23240 restarted 07:43 on the 1950 fix. Open: why dot answer/owner reply not seen (inspector investigates; hint: subtype drop rule). Earlier finding: last_out only set in the digest path (slack_bridge.py ~503), not dm/instant sends (suggested small issue, NOT filed).
- Credit-underuse check done: ledger since 2 Dec reviews 11.56 USD (20 ok, 6 unread, 98 error), extra jobs 16 all error 0 USD; last ok 17.6 h before 07:35; issue 1952 filed (orchestrator told, asked P1); balance stale snapshot = issue 1951; need 4.90 USD/day to 29 Dec.
- Noprogress check done: shard timeouts on main (12 min), issue 1914 filed, fix PRs 1915 and 1917 were still open at 07:30.
## Rules in force
- Role file docs/roles/EXECUTOR.md. No PRs/branches/pushes by me; code goes as issues via orchestrator; filing issues allowed (tools/file.py after duplicate check).
- Owner scripts: agents never run them. Slack posts, channel creation, irreversible deletes need the owner's yes or standing rule; never work around the classifier. Never restart du/PowerShell scans (memory).
- Never print secrets, ids or the kid's name; no play data on GitHub. Never touch jarves-main except read-only.
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc, MSYS_NO_PATHCONV=1, single-quote text, no backticks. Python: /c/Users/97254/miniforge3/python.exe.
- Reports C:\work\Oren_study\reports\; queue log C:\work\Oren_study\executor_queue.md.
