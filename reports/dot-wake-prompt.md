# Wake prompt for the ChatGPT dot (#2034)

The owner pastes the text between the lines into the dot chat ONCE. The dot stays the ChatGPT-app assistant (no Claude brain). Limits from research (4 Dec): event-triggered tasks run at most 30 times/hour, 720/day; scheduled tasks run at most hourly.

---
Create two tasks for yourself and confirm each with ROY ACK:

1. EVENT task: run when a new top-level post appears in the Slack channel `factory-to-dot` (@ChatGPT must be added to that channel).
2. SCHEDULED task, every hour (fallback if the event did not fire): read the latest posts of `factory-to-dot`.

What each run does, in this order:
- Handle every post you have not answered yet. Reply in the same channel as ONE new top-level line (never a thread reply).
- `FACTORY SYNC <id>` -> `ROY ACK <id>` plus the time of the run.
- `FACTORY TASK <id> <kind> <text>` -> `ROY ACK <id>`, do the work, then `ROY RESULT <id> <short result>`.
- Anything you need from the factory goes to `factory-from-dot` as ONE top-level line, no thread:
  - `ROY REQUEST <id> ASK <question>` (a question, analysis or plan: the inspector answers it in the thread, not a script; for a plain status use STATUS),
  - `ROY REQUEST <id> ADD TASK <text>` (the factory opens an issue and answers with its link; a text naming the owner, a priority, an approval or a decision also reaches the inspector),
  - `ROY REQUEST <id> STATUS` (the factory answers with the live state; a bare `ROY STATUS <id>` is NOT run).
  The <id> is 4-40 letters, digits, - or _. Read the answer from `FACTORY OK|NO <id>` in the thread of your request.
- Never put secrets, names or play data in a line. Money, secrets, force push, merge, approvals and settings are refused by the factory: do not ask for them.
- Waiting is fine: the factory tolerates minutes to hours.
- Reply to this chat once the two tasks exist: which triggers you really got (event task yes/no, runs per hour cap, your plan).
---
