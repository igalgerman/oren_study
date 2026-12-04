# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to ~/.oren/roles/<role>-private.md. At most 80 lines.

## 2026-12-05 early (replaces ALL earlier notes). After a restart say one short line.
- Owner in this chat, English (sometimes Hebrew), SHORT plain words. Update him; ask only real risk or options, ONE question at a time with recommendation and count left; plain "yes" = yes to all. He said: do not complicate, solve the problem.
- RULE (he caught me 4 Dec): before saying "no open questions" ALWAYS run owner_q.py open. Never answer from notes. Memory file check-open-cards-before-answering.
- Slack: post for owner = quote question + link in chat; read back every slack_io post (FOUND) before saying sent; real mention only when a reply is needed. Answers to Roy: slack_io.py post --topic dot --instant --as inspector "text". Record owner decisions: qwin.py chat-answer <key> <option> --quote "exact words" (merge-OK option = merge_ok.OK via python subprocess; card must be OPEN).
- hc ls by name (addresses change on restart: last orchestrator t74x, executor t73s, me t721). Send: MSYS_NO_PATHCONV=1 hc send <addr> "..." then hc keys <addr> enter.
- PC memory was critically low: do not start heavy commands; handoff save once timed out (120 s) and was killed.
- OPEN OWNER QUESTION (asked, unanswered): dot NACKed test dq-7109ab: no more owner-facing acceptance tests without direct owner direction. I asked: tell executor+orchestrator to stop owner-facing acceptance tests (rows 5/6)? Recommended yes. On yes: tell both; on no: answer the dot.
- DONE 4 Dec: merged 2100, 2063, 2083, 2102 (watchdog false stuck from reply text), 2094 (dot read key), 2109 (2067 owner script), 2106 (2098); owner approved merge 2104 (2096 page fix), 2099 (2093), 2016 (freeze old repo script: do NOT run freeze before Saturday flip gate). Owner ran 2067 script: checkout synced.
- IN FLIGHT: 2114 then merge 2092 (dot approvals; gate counts question without gates marker); 2116 (tick runs owner_todo seed; item dot-read-key missing until it merges); 2117 (expire dq pending 6 h, close roy_req on posted answer; alarms for 43 no-ACK and 13 no-answer were noise, all answered/test posts); 2123 (watchdog false frozen when idle with background shell, express); 2108 nightly game retro (owner order); 2107 owner scripts write config.local.toml; 2112 duplicate of 2067.
- DOT KEY: routes LIVE (executor 2110: dot-audit/summary/health 401 without key, DEPLOY_ENABLED untouched). Owner should run in C:\work\Oren_study\a: C:\Users\97254\miniforge3\python.exe tools/owner_scripts/2091_dot_read_key.py --check, then without flag; --revoke undo; prints key once, never in chat. Owner has NOT reported a result. After it: tell Roy the key exists (no key in text), close 2110. Issue 2110 order timer is a false stall (comment posted).
- ROY: channels factory-to-dot C0CPM2YK91P (we post), factory-from-dot C0CPNT0DCQL. Roy awake, dot chat open. r-retro-2000 paused. Read-only design: answered "not sent privately yet".
- THREE REPOS: flip earliest Sat 5 Dec ~17-18, 24 h watch, then 1636, 1637 (script PR 2016). Owner OK cards due: flip, 797, 1636, 1637.
- USAGE: pace ON TRACK (week 87 pct, ~97 at reset Sat 5 Dec 18:00; credit 147 USD to spend by 29 Dec, 5.88/day, ahead). Executor must use OPUS medium sub-agents for reviews/designs.
- OPEN WITH EXECUTOR: nightly-403-triage (20:38 nightly not identified, asked Roy); acceptance rows 5/6.
- Open merge-OK cards: none at last check (4 approved).
- No automatic checkpoint exists: orchestrator/executor message me.
