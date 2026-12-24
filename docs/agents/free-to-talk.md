# FREE TO TALK: every role stays free to talk (#3205, owner 9 Dec, standing rule)

Every control role (orchestrator, executor, governor, inspector, inbox) answers any message within 2 minutes, even while work runs.
A busy and silent role is a bug.

| Role | Itself (short, no waiting) | Background sub-agent (`run_in_background`) |
|---|---|---|
| orchestrator | answer, decide, one `merge.py`, label, comment | PR/lane/blocked scans, reviews and fixes via runner, log reading, anything over ~1 minute |
| executor | plan, check the result, report | every task (already the rule) |
| governor | read the numbers, apply a decision | forecasts, scans of lanes and budget |
| inspector | talk, file issues, 1-2 look-ups | all other checks, reports, retro reading |
| inbox | talk, triage one issue | batches, duplicate sweeps |

Rules
- Inspector, by mechanism (#5345, the PreToolUse guard `.claude/hooks/guard.py`): filing (`file.py issue|pr|question`, `gh issue|pr create`) and Agent/Task calls run only with `run_in_background: true`; any other foreground command needs `timeout` of 15000 ms or less. Also (#5398) at most 2 foreground `gh` / `owner_q.py` look-ups per message to it (any new message starts the count again); the next one is held for a background sub-agent. Never held: `msg.py send`, `slack_io.py reply`, `gh issue|pr comment` (also a comment posted over `gh api`), `owner_q.py` with `ask`, `replace` or `answered`, `inspector_queue.py`. Sub-agents themselves are not held. Test: `tools/runner/test_inspector_background.py`.
- `msg.py send` runs in the foreground with `timeout: 15000` (#5674): it is queued and returns at once. Started in the background, its end notification wakes the session a second time for nothing. Filing still goes to the background for the inspector (the guard rule above).
- The main session never blocks on a long command: start it in the background, say so in one line, keep answering; the result arrives as a notification.
- Sub-agents follow the model rules of each role (Sonnet unless the task names Opus).
- Messages between roles (#3344, replaces the first-line check of #3205): send with `python3 tools/runner/msg.py send <to> <ASK|ANSWER|TASK|RESULT|ALARM> "<text>" [--re <id>] [--from <role>]` (not a raw `hc send`). While the watchdog runs, a send to a control role (orchestrator, inbox, inspector, executor) is queued (#5283): `queued <id> [header]` is printed and the watchdog delivers it within seconds; `--wait` sends at once. A job not delivered after two tries (or cut by a restart) is one ALARM to the orchestrator (`python3 tools/runner/jobq.py list|retry|drop`). The text starts with `[from>to KIND id]` (a reply: `... re=<id>]`), so the receiver tells an agent from the owner and the owner-ask recorder (#3310) skips it. The journal keeps from, to, kind, id and the return code, never the text. A reply without `--re` closes the one open ask of that pair (two open: none closed, the ids are printed; #4679). An ASK or TASK with no ANSWER or RESULT carrying `--re <id>` after 30 min -> ONE alarm line to its sender (watchdog step `msg_tick`; state `.runs/msg_open.json`: ids, roles and times only). Under OREN_TEST nothing is sent. A receiver on another machine (#5322; `[machines]` in `tools/runner/config.toml`, one machine = off): the same command prints `waiting: stored for machine <name>`; the message is delivered once that machine has stored it (`jobq.py list` shows what waits), nothing is lost while it is off, and only the sender's machine alarms an unanswered ask. `role_answer.py` is no longer wired (`TRACKED = ()`).
- Check: `python3 tools/runner/startup.py free` (also in `startup.py check`) fails when a role file or a real start-up prompt (inbox, orchestrator, inspector, governor TALK/PROMPT/hourly) lacks the words `FREE TO TALK`; CI runs `tools/runner/test_free_to_talk.py`.
- Roll-out one role at a time: orchestrator first, then executor, governor, inspector, inbox. No change to the runner design or the merge gates.
