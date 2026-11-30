# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 2026-11-30 after 09:09 Israel (read this first)
- OPEN QUESTION to owner (not answered): privacy clean-up (#787, #790). 1 prepare lists now, nothing changes until approval (recommended); 2 after the move; 3 no. Ask only this, do not re-ask the fix work.
- Repo move check done: C:/work/Oren_study/reports/executor-80.md. NO-GO today; switch Thu 3 Dec at earliest. Owner approved the pre-flight FIX work in the executor chat 09:09 (orchestrator verified, releasing). Not covered: clean-up lists, import, switch, settings, rename. #796 asked to be marked manual.
- Board: #1233 unpaused (owner choice 1), PR #1361. #1347 merged by owner. #1357 head changed after the owner's yes: needs a new OK.
- #1354: at the next phone prompt the owner sends a screenshot; no settings change.
- Orchestrator, inbox, executor restarted fresh: get addresses with hc ls before sending.

## 2026-11-30 ~09:00 Israel
- Owner answered: merge PR #1347 yes, PR #1357 yes (recorded; owner merges by hand, #1347 first); #1354: choose Auto mode (told how). No automatic merge check exists.
- Owner: no undo wait on chat answers (comment on #1299; orchestrator filed follow-up).
- Board: feedback on #1233 (fix round running); new #1362 (customize skill, topics, status watcher; repo list answered: all, no names in public), after #1233.
- #1035 title names other projects: owner chose leave as is.
- Owner: questions one at a time with NUMBERED choices; never a bare issue number or title (both added to global CLAUDE.md).

## 2026-11-30 07:49 Israel
- Owner got a phone approval prompt from the cloud tester of PR #1345 (jump world, #669). Filed express P1 #1354 (#778 not enough); orchestrator told. Cause unknown: runner already passes bypassPermissions; guard hook has no ask. Unverified guess: cloud sessions do not honor it; also unconfirmed that the runner started that session. Told owner: Allow once; more prompts may appear; may be a platform limit.
- File issues with `python3 tools/file.py issue` (CLAUDE.md #956); #1354 was filed with raw gh, no need to redo.

## Earlier, 30 Nov ~06:45 Israel
- ~07:00: filed #1353 (owner: per-role usage limits must be soft, not harm the factory). Told owner restart is automatic (#1087) at a quiet moment (log: waits while screen busy). HANDOFF NOW done.
- Saved after a usage alarm (inspector 10.7% of day, limit 10%): keep turns short, no screen-reading rounds unless the owner asks.
- Lane override removed (governor decides, 2 lanes at 06:31). #1333 and #1337 express. week_watch.py freezes at 37% (51% from Tue 05:30) until #1337 is built.
- PR #1235 (#815) merged manually by the owner 06:36; deploy + live tour OK; failing deploy not exercised; pregen job and test line pending (orchestrator's). Merge question closed.
- #1233 board: restyle to Calm rows (Opus); executor spec; after build side-by-side, then owner confirms. No automatic trigger for the comparison.
- TASK 79 done (reports/executor-79.md): monthly API credit; governor cannot read balance; only API-key background jobs can spend it. Owner yes: filed #1352. Claiming credit and key are owner steps; never a key in chat.
- Observer: owner's claude.ai task every 3 h UTC :06; if owner says "check", read comments on #528.
- Repo move estimate told: switch Tue 1 Dec at the earliest, done Wed 2 Dec; may slip.

## Owner style
- English, short, Israel time (UTC+2; from `date -u`), plan table with status, issue numbers in plain words.
- Prefers automatic over manual. No timers unless asked; none open.
