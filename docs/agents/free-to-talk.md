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
- The main session never blocks on a long command: start it in the background, say so in one line, keep answering; the result arrives as a notification.
- Sub-agents follow the model rules of each role (Sonnet unless the task names Opus).
- Measured (NOT LIVE YET): `tools/runner/role_answer.py` holds the pure logic (first answer within 2 min, alarm at 5 min without an answer) and has no caller yet. Wiring it to the real hc messages, a log line and `alerts.raise_alarm` (Slack + Dot) is a follow-up issue.
- Check: `python3 tools/runner/startup.py free` (also in `startup.py check`) fails when a role file or a real start-up prompt (inbox, orchestrator, inspector, governor TALK/PROMPT/hourly) lacks the words `FREE TO TALK`; CI runs `tools/runner/test_free_to_talk.py`.
- Roll-out one role at a time: orchestrator first, then executor, governor, inspector, inbox. No change to the runner design or the merge gates.
