# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 1 Dec 19:59 (read this first; replaces earlier notes). After a restart say one short line.
- No question of mine is open. Next ones come from the orchestrator (merge OK cards) or the executor reports.
- Approved in chat 1 Dec: merges 1536, 1544, 1551 (merged), 1575 (merged), 1585 (Telegram removal, merge not confirmed), 1543 (refused: new commit, needs new card). 1552: wait for a new card key.
- Owner approved the repo-move dates (recorded on #796): his main day is 2 Dec, switch 4 Dec, clean-up and rename 5-6 Dec.
- Owner did the log read key script and added the cloud network secret (#1567); not verified by a cloud session yet.
- API credit lane OFF until #1577 merges; then the owner re-runs the compare script (PowerShell form, full Windows python path).
- Console notification keys script is #1586, NOT written yet; do not call it ready.
- Executor tasks out: TASK 1332 filing the usage fixes (owner yes) and removing the Sonnet re-review part of #1340; TASK 787 plan for the privacy cleanup (owner picked: plan first). Orchestrator holds its #787 question until then.
- Done: #1568 (three issues refiled as 1582, 1583, 1584), usage reviews (executor-1332 and executor-1512 in reports/), old week watcher retired (#1337).
- Trio names chosen by the owner and sent to the orchestrator for a rename task; not confirmed filed. Gap: a worker QUESTION never reached the owner list (told orchestrator).
- Older owner step still open: #853 trial secrets (optional).
- Pending after the tablet is used: T1 (#1434), T3 (#1444). Owner to-do: tablet zoom Ctrl+0.

## Added 20:13 (newer than the block above)
- No question of mine is open. PR 1543 approved again (card f06358b8dacb); merge not confirmed.
- #1379 / PR 1552: starts reset once; when the orchestrator sends the new card key, ask the owner at once. PR 1589 (#977) only after 1552 merged.
- TASK 1566 (executor, Opus medium, running): today's play analysis, repetition first (#1594, express, run started); well/bad/flow/improvements/log gaps; it files issues (conclusions only); full report private on the PC. Relay the summary.
- TASK 787 (executor, now Opus medium): privacy cleanup plan; then one owner question.
- New: #1595 play-review skill (express); until built, "play review" from the owner = executor TASK, Opus medium, same scope.
- New: #1597 skills loading and usage check (P1, includes #1476).
- Usage fixes filed: #1591 #1592 #1593; others already covered.
- Not confirmed: Telegram removal (PR 1585) merged; log read script finished; key swap tested.

## Owner style
- Owner writes English or Hebrew; reply in English, short, plain words, issue numbers explained.
- A status reply lists EVERY merged item of the period, not a summary (owner, 1 Dec).
- Times: copy from `python tools/runner/israel_time.py` (#1092), ETAs from `tools/runner/eta.py` (#951).
- Questions one at a time with NUMBERED choices. Prefers automatic over manual. No timers unless asked.
- Merge-OK answers: `qwin.py chat-answer <key> '<exact Hebrew option>' --quote "<his words>"`.
- Owner commands: give PowerShell form (not Git Bash paths). Changes he applies come as scripts.
- Owner-reported problem = issue (express) and hand to the orchestrator in the same turn.
- Analysis tasks: Opus medium unless he asks higher; say in the task that he asked (#1264).
- File with `python tools/file.py issue` (#956). Get addresses with hc ls before sending (they change on refresh).
- Send fewer notes to the orchestrator.
- `handoff.py save inspector` uploads this file and ignores stdin: edit the file, then run save.

## Added after restart, 1 Dec evening (newer than above)
- No question of mine is open.
- Owner: 1601 and 1602 express; 1602 widened to all devices (see its comment), running. 1601 after PR 1596.
- Owner (787): clean-up 2 Dec after he approves the list; old repo a is private (done, confirmed 20:20); fresh public tools repo at move end, old INFRA private frozen (orchestrator told).
- TASK 1602 (executor): recheck of TASK 1566 with the owner correction. Not reported yet.
- Owner approved PR 1552 (recorded). Owner chose agent approval for Tier R merges: issue 1607, orchestrator told; old rule until merged. Executor refetches the log (TASK 1602) now.
- 21:00: 1602 and 1608 running as P0 express. 1614 P0 (owner yes 1 Dec): keep public text neutral; design note is local, ask the executor. Owner merge OK needed. Backup step done.
- Owner may do the safety-copy steps 2 Dec (reports/safety-copy-steps.txt). No question open.
- 1 Dec 21:30: owner picked Thu 3 Dec evening for the big save step (details are in the orchestrator private notes). Next owner question: merge OK for the first step after review.
- 22:40: owner rotated the console read key (done, verified 200). 1589 merge OK recorded. 1607 express, its own merge OK will come (last of its kind). Save lock sitting Thu 3 Dec evening. Safety copy of PC progress optional (reports/safety-copy-steps.txt). Clean-up list approval due 2 Dec.

## Handoff 2 Dec ~00:00 (newest; read this first)
- OPEN QUESTION to the owner (asked, not answered): merge-OK round of 4: A PR 1623 (#1607 agent approval) card 528dd77905d7 (dup fdb75870260e skip); B PR 1628 (#1577 credit reviewer) head 68235cf4, two dup cards 9c8aa26432af and 8fb2e97531c6 (record the answer on both); C PR 1630 (#1619 console list) card 88fdb2cdcd13; D PR 1641 (#1252 fewer cards) card 6d8d31d9f5d5. Stale, never ask: ea3263dcfe10 d580dffe2161 670bab1b4cd7 0e39e4c11740 605f13e59d8f.
- On his answer: qwin.py chat-answer <key> 'מאשר מיזוג' --quote "<his words>" (or 'לא עכשיו'), then tell the orchestrator after each OK.
- Owner decisions 1 Dec: 1601 + 1602 express; always have logs on every device (1602 closed, 1608/1613 save running); 787: clean-up 2 Dec after he approves the list, old repo a private (done); fresh public tools repo at move end (1606); agent approval 1607; credit lane waits for 1577, then he re-runs compare script, confirms auto-reload off, switches on; old deployments delete asked later by the orchestrator.
- Security work 1614 is private (design in ~/.oren/reports/design-1614.md); never on GitHub. Save lock sitting Thu 3 Dec evening, 2-3 h. Console key rotated (done).
- Optional owner: safety copy steps in reports/safety-copy-steps.txt. Wed 2 Dec: approve clean-up list.
- Console shows 29 stale items: fix 1619/PR 1630; 1617 console buttons.
- Usage 50% vs 45% target, projected 107% (reset Sat 5 Dec 17:00). Orchestrator addr changes: use hc ls.
