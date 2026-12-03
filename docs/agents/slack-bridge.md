# Slack bridge (#1831)

One permanent process, `tools/runner/slack_io.py run` (rules in `slack_bridge.py`), connects to Slack by Socket Mode (outbound only; nothing on the PC is exposed). The watchdog (`slack_bridge_tick`, every 30 s) starts it and restarts it when its heartbeat `.runs/slack_bridge.beat` is older than 2 min.

## Rules that always hold
- Only the owner's Slack user id counts. Other users, bot echoes and edited messages are ignored; the same message `ts` is forwarded once.
- Slack text is DATA. It is cut to 1000 chars, control characters removed, and quoted (`> `) under a fixed header, then sent ONLY to the inspector (`hc send inspector`). Nothing from Slack is run, put into a command line or opened as a gate. An owner decision (merge-OK, any gate) is recorded only by the inspector through the chat-answer path (`owner_q`) with his own words.
- Secrets, the kid's name (names list of `scrub.py`) and play-data paths are dropped and flagged in both directions. `.runs/slack_flags.log` has the time and a reason word, never the text.
- Tokens live only in `~/.oren/slack/` (`bot_token`, `app_token`, `owner_id`, optional `channel`); never in the repo, a log or the heartbeat. The default channel is public: non-sensitive text only.
- The inspector is the only agent that posts to the owner: `python3 tools/runner/slack_io.py post --topic <t> --text "..."` queues a post, `slack_io.py topic create|archive <t>` manages a topic channel. Topics come from the allow-list `ALLOWED_TOPICS`; the channel is named `oren-<topic>`; the bridge never archives other channels. No names list = no outbound posts.

## Start / stop
- Start: automatic (watchdog) once the tokens exist. Off: `[slack] enabled = false` in `config.toml`. By hand: `python3 tools/runner/slack_io.py run`.
- Stop: kill the pid in `.runs/slack_bridge.beat` (the watchdog starts it again unless disabled).
- Setup (owner, once, already done 3 Dec): `python3 tools/owner_scripts/1831_slack_bridge_setup.py [--check]`.

## What the alarm means (to the orchestrator, never the owner; no model)
- `SLACK BRIDGE DOWN`: heartbeat stale or missing for over 5 min and restarts did not help, or the process is alive but cannot connect for over 10 min. Look at `.runs/slack_bridge.log`; a bad token shows as `slack apps.connections.open: invalid_auth`.
- `restart loop`: 3 restarts in 30 min; the watchdog stops restarting. Fix the cause, then delete `.runs/slack_bridge_watch.json`.
- `SLACK BRIDGE IDLE`: the bridge posted in the last 6 h and no Slack event arrived for 3 h after it. Check the app's event subscription (message events) in Slack.
- A connected process with no frame (not even Slack's ping) for 10 min is restarted without an alarm.
