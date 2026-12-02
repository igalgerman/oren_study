# Executor state (HANDOFF NOW 2026-12-02 23:07: no open task, no sub-agent or watcher running)
## HANDOFF NOW 2026-12-02 23:07: also done after the 23:00 save, all reported
- board-reload-fix: board-reload.py status parse fixed (raw porcelain), --check run by me OK; owner reruns.
- starts-1605: 10 starts = 2 worker launches, 4 resolves, 4 reviews (rebase churn on a docs batch waiting for owner merge-OK while main moves); not reset; advice: reset once only when the owner can tap at once; PR 1690 head c70b99ab DIRTY, last verdict FIX (flow-runner.md tester line stale).
- Reminder: single-quote hc send text, no backticks.
- No checkpoint exists for any open item; each waits for a TASK message.
## Earlier (kept below)
## HANDOFF NOW 2026-12-02 22:57: also done after 22:25, all reported to inspector/orchestrator
- pregen-dryrun: 4433 of 9055 sentences missing (G3 51.04), about 99k new chars (estimate), month used 34161 of 250000, 12 daily runs at 400/day; source = last pregen job log, no audio made.
- pc-load-1732: I4 steady 82-93 percent, RAM-driven (claude 7, node 12); per-process list DENIED; fix = restart executor (260k context) and refresh orchestrator.
- usage-overuse: week 65 percent, 24h split lanes 9.4, 1614 local 1.7, orchestrator 1.24; credit lane works live (issues 1772, 1777 ok, 0.38-0.45 USD); no-new-work projection about 80 percent at the 5 Dec 17:00 reset.
- board-reload: script reports/owner-scripts/board-reload.py written, NOT run (owner runs --check first).
- Credit lane is ON (owner ran 1669 script 22:23). Watchdog restarted by orchestrator/inspector after my backtick mistake (memory no-backticks-in-hc-send).
- No checkpoint exists for any open item; each waits for a TASK message.
## Earlier (kept below)
## HANDOFF NOW 2026-12-02 22:25: tasks 1725-1762 and the 2 Dec evening work, all reported
- 1725: credit retest PASSED after fix 1766 (PASS-NOTES on both PRs, 0.89 USD; retests total about 3.8 of 6 USD). Switch-on = owner to-do 9eaf8d75 + script reports/owner-scripts/1669_credit_lane_switch_on.py; owner ran it 22:23 (lane ON, backup config.toml.bak-1669-20261202-222321). Old cards oa-1577 and credit-compare dropped. Issue 971 edit history fully deleted. CLOUD_WATCH ok.
- credit-unread (inspector, urgent): owner's own compare run at 22:2x said unread but left NO ledger line; cause unproven; advice sent: KEEP ON (unread falls back to the normal reviewer); first live ledger lines (no compare flag) to be looked at by inspector/orchestrator; unread twice = set OFF. No checkpoint exists.
- 1745 push check, 1747 orchestrator usage, 1752 usage report, 1759/1760 video tips (skill deny does NOT hide skills: no gain; owner may run -Undo), 1761 script fix (test written, NOT run), 1762 short-reply script + FLOW split plan, inspector-slim script (negligible gain): reports/usage-*.md and reports/owner-scripts/*. None run by me.
- MY MISTAKE 22:13: backticks inside a double-quoted hc send ran hc kill and hc rm on the watchdog window; my restart was DENIED; orchestrator/inspector restarted it (live 22:24). Memory note no-backticks-in-hc-send. Always single-quote hc send text.
- Rules: no PRs/branches by me; owner scripts never run by me; owner-opus only when the task says so.
- No checkpoint exists for any open item; each waits for a TASK message.
## Earlier (kept below)
## HANDOFF NOW 2026-12-02 18:48: all tasks of the day done and reported
- 1685/1685b: 3 privacy edit-history originals deleted in the GitHub UI (1561, 971, 276; list shows 'Deleted'); 971 still has 2 middle versions (not asked). Playwright browser was signed in by the owner. Click path: revision row -> Delete revision -> Remove.
- 1686: PC start rows OK (ver b4e82e2); per-field stamps not checked (no stamp field found).
- 1693: export 280/280 in ~/.oren/privacy_export_787 (keep); apply: 630 done, 83 already clean, 0 failed; counts commented on 787 and 1693.
- 1718: approver is ON, no bug; 6 of 10 PRs by the owner's own rule, 4 workflow PRs by an over-broad regex; filed issue 1722 (needs owner OK, loosens a rule).
- 1724: credit lane OFF; retest after fix 1672 NOT run (2 runs at ~07:35, both before the fix, 1.10 USD); issue 1669 open; no switch-on card found; PRs 1687, 1695, 1696 merged.
- No checkpoint exists for any open item; each waits for a TASK message.
## Earlier today (08:43 handoff), kept below
## HANDOFF NOW 2026-12-02 08:43: all 2 Dec tasks done and reported
- 1660 night usage: reports/executor-1660.md (3.9 pts, 28 PRs merged). 1651 timelines: reports/timeline-2dec.md. 1653 owner items: reports/owner-open-2dec.md (20 items, 15 KEEP). MISTAKE: my sub-agent ran owner script 1607_owner_load.py with a guessed flag -> branch owner/1607-claude-md + PR 1670 opened (open, owner/inspector decides close or merge). Rule: sub-agents never run a script they have not read.
- 1652/1652b/1669 credit lane script: reports/credit-lane-check.ps1 (fixed: temp .py file, Set-Location repo, last 15 lines). NOT run end to end; the stub PowerShell test was DENIED by auto mode (not retried). Owner re-run is the first real test. Ledger: no new spend.
- 787b dry run: plan reports/privacy-cleanup-plan-2dec.txt (714 changes: 48 titles, 477 comments, 185 bodies, 4 history). Owner question NOT asked by me (inspector decides; script: python tools/privacy_cleanup.py --dry-run asks it). 1675 masked sample: ~/.oren/privacy_cleanup_sample_masked.txt (279 delete lines, not 277).
- 1654 saves check, 1676 device rule (rule reported to orchestrator; header-field issue offered, not filed), 1650 console check (partly: login/key not checkable).
- 1678 deep dive (Opus, owner asked): reports/log-save-deep-dive-2dec.md; filed 1680-1683, comments on 1677, 1073, PR 1678. Owner-only privacy note (family save id fixed + no key on /api/save; 1614 is the fix) told to inspector, not on GitHub.
- No checkpoint exists for any open item above; each waits for a TASK message.
## HANDOFF NOW 2026-12-02 04:43: no open task, no sub-agent or watcher running (state confirmed, nothing new started)
## HANDOFF NOW 2026-12-01 20:58: no open task, no sub-agent or watcher running
- TASK 1332 DONE: filed 1591-1593; comments on 1472, 1340, 1587.
- TASK 787 DONE (Opus, owner asked): reports/executor-787.md; summary to inspector. Later owner-approved: repo igalgerman/a made PRIVATE 20:20 (only that). Never write the name.
- TASK 1566 DONE (Opus, owner asked): private C:/Users/97254/.oren/reports/executor-1566*.md; filed 1601-1604; comments on 1594, 1073, 1595. Play work files (private) in ~/.oren/tmp1566/.
- TASK 1602 (PC play correction) DONE: report corrected, 1602 body+comment updated. Refetch done 20:38 (part recovered, rest lost); comments on 1602, 1601, 1073; reported.
- TASK 1608 DONE (Sonnet): comment on 1608; private report ~/.oren/reports/executor-1608.md (read its top; reported to inspector).
- TASK 1614 DONE (Sonnet): backup + private design note in ~/.oren (details only there); reported to inspector and orchestrator.
- PR 1596 (Fixes 1594) covers only the sync cause; the rest is 1601 (told orchestrator).
## Earlier handoff 2026-12-01 19:58: no open task, no sub-agent or watcher running
- 1 Dec: inspector TASKS 1337 (old week watcher retired), 1568, 1567, 1512, 1332 all DONE and reported. Queue log is current.
- 1568: 1564->1582, 1558->1583, 1559->1584; private backup ~/.oren/deleted_issues_1568/; reports/executor-1568.md. The name is still widely elsewhere on the public repo (reported, changed nothing; never post this on GitHub).
- 1567: owner runs C:\work\Oren_study\set-log-read-key.ps1 (never run it).
- Waiting on the owner (told): revoke/delete the key-looking FILE NAME in C:\work\Oren_study (never open or print it); run the key script.

## Rules in force
- Research (TASK 86, from the owner-approved list): one owner per research topic; reuse the last report before researching again.
- Role file: docs/roles/EXECUTOR.md. ONE PR PATH: no PRs, branches or pushes by the executor; code goes as issues through the orchestrator. Filing issues is allowed (tools/file.py, after a duplicate check).
- Tasks: code via the orchestrator only; non-code tasks may come from the inspector. Report to the sender + one line to the orchestrator.
- OWNER rule (30 Nov, via inspector, owner's word 'yes'): limit only work the system starts BY ITSELF (no unasked usage reports or investigations beyond ONE cheap Sonnet usage report a day). Anything the owner asks for is never limited. Approves nothing else from reports/executor-69.md or 70.
- 30 Nov 09:08 orchestrator usage alarm: my sub-agents 13.1% of the day (limit 10%): no new sub-agent unless the owner asks. Repeated 30 Nov after TASK 81 (12.6%): none running, nothing looping.
- hc: /c/Users/97254/AppData/Local/Programs/herdr-core/hc; send by name + `hc keys <name> enter`; MSYS_NO_PATHCONV=1. Python: /c/Users/97254/miniforge3/python.exe.
- Queue log: C:\work\Oren_study\executor_queue.md. Reports: C:\work\Oren_study\reports\.
- Owner replies: plain words, with the plan table; explain issue numbers; say they/them for unstated people.

## Open for me
- TASK 90 apply check 2026-12-01 03:04 (read-only, file hashes): 16/16 files match the proposed version, 0/16 still the old version; backups folder: True.
- TASK 89 (inspector) DONE 2026-11-30 23:47: reports/executor-89.md (Opus medium, owner asked); sent to inspector and orchestrator. Nothing filed. New unfiled findings: T3 jump (32/35), governor base-burn figure, 640 zero-token background starts.
- TASK 87 (inspector) DONE 30 Nov ~23:00: reports/executor-87.md (API credit $229: $100 ends 22 Dec 02:00, $129.22 ends 28 Dec 11:30). Proposes ONE Agent SDK review lane. Owner decided (30 Nov, via inspector): no pacing, governor does not limit it, runs until used up then stops, next grant restarts; report updated. No key, no paid call, nothing filed. Official pages disagree on `claude -p`. A bundled measurement command was DENIED by auto mode (Undermining Oversight); not retried, those items marked not measured.
- TASK 77 DONE 30 Nov 14:12: reports/executor-77.md (pooled 1.48x local; 4-point test inconclusive); sent to both. No open task. Possible full-week compare after Sat 5 Dec 17:00 if asked.
- Repo move: OWNER SAID YES (chat, 30 Nov ~09:10) to the pre-flight FIX WORK only (not the #787/#790 privacy lists, first import, switch, settings, rename). Passed to orchestrator; issues #1369-#1376 filed. #796 is manual. PC steps (first import, switch) are mine when dispatched. Report: C:/work/Oren_study/reports/executor-80.md (NO-GO on 30 Nov; fixes 1 Dec, switch 3 Dec, rename 6-7 Dec, estimates).

## Done 30 Nov (all reported)
- Owner asked in my chat: factory faults passed to orchestrator, inbox filed #1383-#1389 (#1383 P1 = handoff refresh held; #1384 and #1386 wait on #1337); refresh-by-overlap issue filed #1382 (P3). Owner told.

## Open (not mine unless tasked)
- TASK 81 (inspector, done 11:08): reports/executor-81.md. #1341/PR #1394 waited on cloud tester test-1341 (runner timeout ~11:35); select() counts review-passed runs against lanes. Fixes A (P1) and B (P2) sent to orchestrator to file.
- Screenshots (terminal text; never upload) remain in session scratchpads; public issue text copy in this session's scratchpad\gh (cleanup was denied).
- TASK 64: setting console secrets was DENIED by the permission check; do not retry without the owner's direct permission. TASK 72 and 82: process lookups were DENIED; not worked around.
- refresh requested 2026-12-02 23:23 (orchestrator): nothing new, no open task
- HANDOFF NOW again 2026-12-02 23:23: nothing new, no open task
