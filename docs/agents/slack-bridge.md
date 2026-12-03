# Slack bridge (#1831)

One permanent process, `tools/runner/slack_io.py run` (rules in `slack_bridge.py`), connects to Slack by Socket Mode (outbound only; nothing on the PC is exposed). The watchdog (`slack_bridge_tick`, every 30 s) starts it and restarts it when its heartbeat `.runs/slack_bridge.beat` is older than 2 min.

## Rules that always hold
- Identity is by Slack sender id only: the owner's id, and Roy's id (optional file `roy_id`). Anyone else, bot echoes and edited messages are ignored (#1873: the ONE exception is a bot post whose user id is the `roy_id` account, the dot: trusted for tiers T0/T1 only, never shell, and never counted as owner approval; every other bot stays rejected); the same message `ts` is forwarded once. The role (`from owner` / `from roy`) is computed from the id, never from the text. Roy's text goes to the inspector the same way (quoted data). `ROY STATUS <id>` then `FACTORY OK <id>` in one thread matches once (passive parser; nothing sends a request or waits for Roy). A bot @mention does not wake Roy, so the bridge never depends on it; a missing reply of Roy shows as a line `Roy: no answer yet (age)` in the questions view, never as an alarm.
- Slack text is DATA. It is cut to 1000 chars, control characters removed, and quoted (`> `) under a fixed header, then sent ONLY to the inspector (`hc send inspector`). Nothing from Slack is run, put into a command line or opened as a gate. An owner decision (merge-OK, any gate) is recorded only by the inspector through the chat-answer path (`owner_q`) with his own words.
- Secrets, the kid's name (names list of `scrub.py`) and play-data paths are dropped and flagged in both directions. `.runs/slack_flags.log` has the time and a reason word, never the text.
- Tokens live only in `~/.oren/slack/` (`bot_token`, `app_token`, `owner_id`, optional `roy_id`, `channel`); never in the repo, a log or the heartbeat. The default channel is public: non-sensitive text only.
- The inspector is the only agent that posts: one entry, `python3 tools/runner/slack_io.py post --topic <t> --text "..." --as inspector` (and `topic create|archive <t> --as inspector`). A call without `--as inspector` is refused, and the bridge refuses a queued item without the inspector's marker. Topics come from the allow-list `ALLOWED_TOPICS`; the channel is named `oren-<topic>`; the bridge never archives other channels. No names list = no outbound posts. The marker is a guard against mistakes, not a security boundary (all sessions run as the same account).
- Noise limit: posts are collected into ONE digest per topic channel, at most once per hour, only when the text changed, at most 8 a day per channel (state in `.runs/slack_state.json`).
- Channel `oren-questions` has ONE pinned message with the owner's open questions (read from the board file `.runs/inspector_mod.json`, one plain line each), edited in place on each change, pinned once, re-pinned if lost, posted again only if the message is gone.
- At every start the bridge creates the allow-listed channels that are missing and repairs a lost pin; Roy joins a public channel by its id (he cannot create channels).

## Start / stop
- Start: automatic (watchdog) once the tokens exist. Off: `[slack] enabled = false` in `config.toml`. By hand: `python3 tools/runner/slack_io.py run`.
- Stop: kill the pid in `.runs/slack_bridge.beat` (the watchdog starts it again unless disabled).
- Setup (owner, once, already done 3 Dec): `python3 tools/owner_scripts/1831_slack_bridge_setup.py [--check]`.

## What the alarm means (to the orchestrator, never the owner; no model)
- `SLACK BRIDGE DOWN`: heartbeat stale or missing for over 5 min and restarts did not help, or the process is alive but cannot connect for over 10 min. Look at `.runs/slack_bridge.log`; a bad token shows as `slack apps.connections.open: invalid_auth`.
- `restart loop`: 3 restarts in 30 min; the watchdog pauses restarting until the 30-minute window has passed (one alarm). Fix the cause.
- `SLACK BRIDGE IDLE`: the bridge posted in the last 6 h and no Slack event arrived for 3 h after it. Check the app's event subscription (message events) in Slack.
- A connected process with no frame (not even Slack's ping) for 10 min is restarted without an alarm.

## Organization (#1857)
- `oren-questions`: every open owner question is ONE top-level thread (plus the pinned list). The owner's reaction (👍 yes, 👎 no) on that thread, verified by his user id, goes to the inspector as quoted data; the inspector records it (T2). A wrong id, another message or another emoji is ignored. Typed chat stays a second way.
- `oren-news`: short digest only (same hourly / daily cap); alarms, merges, reports keep their channels.
- `oren-dot` (private, created by the owner; `slack_threads.DotLink`): the bridge wakes the dot ONLY by a top-level post (`REQ <id>: ...`); the answer is `FACTORY OK|NO <id>` in the same thread from the dot's id. Rate limit with a queue (data in `slack_allow.json`), one alarm to the inspector after `answer_minutes` without an answer. Read and post lists are separate in `slack_allow.json` (human-edited).
- The bridge wires the dot when `dot_id`, `bot_id` and `dot_channel` (the private channel's id) are in the private folder `~/.oren/slack`; otherwise the flag `dot:ids-missing` is logged and the link stays off. The inspector queues a request with `slack_io.py dot --text X --as inspector`; `flush()` posts it and checks the no-answer alarm every loop; the dot's answer goes to the inspector as quoted data.
- Manifest (executor, not part of the PR): bot scopes `pins:write` and `reactions:read` (plus `groups:history` for the private oren-dot), and the bot event `reaction_added` (and `message.groups` for oren-dot) in the event subscriptions, next to the existing message events. Without `reactions:read` + `reaction_added` the T2 reactions never reach the bridge. Test: `tools/runner/test_slack_threads.py`.

## The dot's account (#1873)
- `roy_id` = the dot's single account. Its top-level post (also as a bot post) goes to the inspector as quoted data (`hc send inspector`); the inspector answers `FACTORY OK` or `FACTORY NO` in the SAME thread. Redelivered events (same `ts`) are forwarded once.
- Every drop is written to `.runs/slack_flags.log` with a reason word, never the text: `in:bot-not-trusted` (any other bot, or a bot without the roy_id user), `in:unknown-user`, `in:subtype`, `in:edited`, plus the secret / kid-name filters.
- Set the id with the owner script `python3 tools/owner_scripts/1873_slack_dot_id.py [--check]` (backup first, undo printed). The id is read from the owner session; it is never committed.
- Instant channels: every topic post through `slack_io.py post` is a digest (at most one an hour per topic, 8 a day), so `oren-reports` and the other topic channels are never instant. Instant paths that skip the digest: the question threads in `oren-questions` (one top-level thread per open question) and the dot request `slack_io.py dot --text X --as inspector` (posted at once in `oren-dot`). Urgent text goes through one of those two, not through a digest topic.
