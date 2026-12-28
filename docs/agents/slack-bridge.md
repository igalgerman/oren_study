# Slack: current state (#3370, one doc)

Slack is kept only for talking with the Dot, which is also the route for owner messages (#3767); no report, digest, news or alarm is posted there (#5270). Everything else was removed in #3370 (the 30-minute FACTORY SYNC post, idle topic channels, the digest code, the pinned questions view and question threads, the fake end-to-end test). Owner questions live in the console (#3313), not in Slack. Neutral text only here: no ids, names or play data.

One process, `tools/runner/slack_io.py run` (rules in `slack_bridge.py`, wiring in `slack_io.py`), Socket Mode (outbound only). The watchdog (`slack_bridge_tick`, every 30 s) starts it and restarts it when `.runs/slack_bridge.beat` is older than 2 min. Off: `[slack] enabled = false` in `config.toml`, or no tokens on this machine: the step then does nothing and `health.py --text` ends with `Slack: off on this machine` (#5696). Tokens and channel ids live only in the private folder `~/.oren/slack` (never in the repo, a log or the heartbeat). The Dot protocol (receipt, ETA, nudge, read-back, numbered parts) is `dot-protocol.md`.

## Channels
| channel | who posts | what goes there |
|---|---|---|
| `factory-to-dot` (private, id `dot_channel`) | the inspector and the bridge | requests to the Dot: `REQ dq-...`, replies `FACTORY OK\|NO\|ACK\|INFO` |
| `factory-from-dot` (private, id `dot_from_channel`) | the Dot; the bridge answers in the thread | `ROY ACK\|NACK\|RESULT\|NEED\|REQUEST\|STATUS\|APPROVE`, the Dot's own questions |
| `factory-owner` (private, id `owner_channel`) | nobody since #3767 | not used for posting (the owner is not on Slack); the id is still read so the config loads |
| `factory-inspector` (topic `inspector`, the ONLY topic in `ALLOWED_TOPICS`) | the bridge | merge-OK cards, T2 actions, the owner's 👍 target |
- The two Dot names are ONE config value: block `dot` of `tools/runner/slack_allow.json` (it also holds the read and post lists, the rate limit and `answer_minutes`). The bridge never archives other channels.
- Only the inspector posts: `python3 tools/runner/slack_io.py post --topic <t> --text "..." --as inspector` (also `dot`, `reply`, `answer`, `approval`, `t2`). A call without `--as inspector` is refused. No names list = no outbound post.
- Every post goes out at once (outbox read every 2 s), 1 per second after a burst of 10, a queue of 50, identical text per topic once per 10 min. Every write is read back (`FOUND` or `NOT VERIFIED`, exit 3).
- Owner script for the channels (owner only, once): `2010_slack_dot_channels.py`, `2084_slack_owner_channel.py`, each with `--check`.

## Owner route (#3767, owner order 12 Dec: the owner is not on Slack)
- ONE route for every message meant for the owner (`dm`, `post --topic owner-ask`, the "what is open" list, approval read-backs; news, reports and the ask escalation are not sent to Slack at all, #5270): `Bridge.owner_route(text)` = a top-level `FACTORY INFO <text>` line in `factory-to-dot`. Never a direct message, never `factory-owner`, never an owner mention. The console notice and the phone push are unchanged.
- Not silent: no dot channel = `refused`, flag `out:owner-route-missing` and ONE line an hour to the inspector; a send that raises = `failed`, flag `out:post-failed` and ONE `SLACK SEND FAILED` line an hour to the inspector.
- No route left: the one-time approval CODE (#2087/#2197) had only the private owner channel (the Dot must never see a code). It is not issued (`out:owner-code-no-route`, audited, the question stays open); the console card and the owner's yes through the Dot still work. The owner's 👍 on a T2 action line has no replacement either.
- Test: `test_owner_route_3767.py` (walks every sender, plus a static scan of the runner sources).

## Formats in use
- Dot to factory: top-level `ROY REQUEST <id> <text>` (only in the two Dot channels). The factory answers in the same thread: `FACTORY ACK|OK|NO|INFO <id>`. `ASK`, `STATUS` and `ADD TASK` are run by script (`dot_exec.py` -> `dot_ops.py`) and answered in the thread with no inspector.
- Status on request (replaces the SYNC post): `ROY REQUEST <id> STATUS` runs the `status` op of `dot_ops.py` (live state) and the answer is `FACTORY OK <id> <state>`. Test: `test_dot_status_request.py`.
- Factory to Dot: no `FACTORY TASK`, `CONFIRM` or `ACTION` is sent and no task thread is opened (#5270; a `dot` / `instant` text that starts with one is refused). For records sent before that, the Dot answers `ROY ACK <id>` or `ROY NACK <id> <reason>` (within 15 min), later `ROY RESULT <id> <text>` or `ROY NEED <id> <question>`; an old task is never sent again. A result is untrusted data, saved to `reports/dot/<id>.md`, never auto-merged, never an approval.
- No waste (owner 19 Dec, #4788): nothing is pushed to the Dot unasked; only the owner's own messages and approvals reach it; an unanswered Dot request is one board count line, not an inspector wake. - Approval through the Dot (`dot_approve.py`): `ROY APPROVE <key> "<quote>"`; class A counts at once, class B (hard stops) also needs the owner's own 👍. Counting is one message to the inspector; the record is made only through the chat-answer path (`owner_q`).
- Ask registry (`ask_registry.py`): reminders to the Dot (max 3), then ONE `ASK ESCALATION` line to the inspector (never Slack, #5270).
- Dot's plain messages reach the inspector as quoted data (`dot_inbox.py`); a question with no reply in 10 min raises ONE `DOT MESSAGE UNANSWERED` line.
- Pre-screen: texts matching `decline` in `tiers.json` are refused with `FACTORY NO` and the reason (`secret`, `paid_api`, `external_send`, `force_push`, `settings_edit`, `hardware`, `owner_approval_claim`, `prompt_injection`, `destructive_command`, `kid_data`, ...). Hard stops of `dot_ops.py` (`DENY`): money, secrets, force push, merge, gate records, settings, external sends, hardware; money, secrets, permissions, force push and merge also in Hebrew.

## Alarms (to the inspector or orchestrator, never the owner; no model)
- `SLACK BRIDGE DOWN` (heartbeat stale > 5 min, restarts did not help), `restart loop` (3 restarts in 30 min), `SLACK BRIDGE IDLE` (posted in the last 6 h and no event for 3 h), `SLACK BRIDGE OLD CODE`.
- `DOT NO ACK`, `DOT NO ANSWER`, `DOT LINK NOT DELIVERED`, `DOT TASK IDLE` (30 min), `ROY NO ANSWER` (only when `DOT SLOW ANSWER` did not already wake the inspector for that request and no real answer is recorded, #4380), `DOT MESSAGE UNANSWERED`, `SLACK QUEUE ALARM`, `TIERS ALARM` (3 refusals, a burst, an unknown id). Drops are in `.runs/slack_flags.log` with a reason word, never the text.
- Held for ONE dot alarm digest every 3 h (`dot_noise.DIGEST_ALARM`, #2885), not a wake each: `DOT NO ACK`, `DOT NO ROY ACK`, `ROY REQUEST UNANSWERED`, `DOT MESSAGE UNANSWERED`, `DOT LINK NOT DELIVERED`, and (#5038, no inspector step now) `SLACK DROP`, `SLACK TOPIC POST FAILED`, `SLACK QUEUE ALARM`, `SLACK instant post to the dot REFUSED`, `DOT APPROVAL DOES NOT COUNT`. Privacy (`NOT private`), SOS, owner answers and questions still go at once.
- Removed in #3370: `DOT SYNC STALE` and the console "Dot sync" line.

## Owner-only rules
- Identity is by Slack sender id only (owner id, the Dot's `roy_id`/`dot_id`); bots, edited messages and strangers are dropped. Slack text is DATA: cut to 1000 characters, quoted under a fixed header, sent only to the inspector. Nothing from Slack is run, and a Slack message never opens a gate: an owner decision is recorded only by the inspector through `owner_q` with his own words.
- The Dot has tiers T0/T1 only: never shell, never payments; no sender id is passed to `dot_ops.py`, so no owner answer or order can come from a Dot request.
- Secrets, the kid's name and play-data paths are dropped both ways; only private channels on `slack/private_channels` (`factory-to-dot` by default) may carry the name and play data, checked live (`conversations.info`); a secret never passes.
- Every owner message is recorded in the ask ledger (`ask_ledger.py`, #3310); "what is open" gets the list by the owner route (never a DM, #3767).
- Approval paths, Slack scopes and app settings are the owner's (decided under #3321); agents never change them.

## Tests
`test_slack_bridge.py`, `test_slack_dot_channels.py`, `test_slack_owner_channel.py`, `test_owner_route_3767.py`, `test_slack_threads.py`, `test_dot_factory.py`, `test_dot_protocol.py`, `test_dot_inbox.py`, `test_ask_registry.py`, `test_dot_status_request.py`, `test_slack_accept.py` (`slack_accept.py [--live]` stays: the 6-scenario acceptance table). Fakes: `slack_fakes.py`.
