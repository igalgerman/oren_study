# Dot protocol, Factory side (#2076)

One page for how the factory and the dot (Roy) talk in Slack. Code: `tools/runner/dot_protocol.py` (rules), wired in `slack_bridge.py` and `slack_io.py`. Test: `tools/runner/test_dot_protocol.py`. Channels and line formats: `slack-map.md`; bridge rules: `slack-bridge.md`; the repo move: `.claude/skills/three-repos/SKILL.md`. Neutral text only.

## 1. Roy asks, the factory answers (`ROY REQUEST <id> <text>`, top level in a dot channel)
Every request gets, in this order, in the request's thread:
1. `FACTORY ACK <id>` at once (receipt: seen, in work). Posted by the bridge, no human.
2. ONE substantive answer, any of:
   - `FACTORY OK <id> <answer text>` or `FACTORY NO <id> <reason>`: the text is IN the line;
   - `FACTORY ETA <id> <reason, time>`: not answered yet (the time is when it was asked; the inspector has it and answers with text);
   - `FACTORY BLOCKED <id> <blocker>`.

**A receipt alone never closes a request.** `FACTORY OK <id>` with no text counts as a receipt: the request stays open (state `received`).

State per request (kept in the bridge state): `received` -> `answered` | `eta-given` | `blocked`.

| Event | What the bridge does |
|---|---|
| request arrives | posts `FACTORY ACK <id>`, state `received` |
| status-type request: the WHOLE request is `status`, `what is running`, `how is it going` (also with please); a request that only mentions status, like `change the status of issue 5`, goes to the inspector | answers by itself from `startup.py state` (the `status` op): active PRs, lanes, blockers. No live state: it goes to the inspector as before, never an invented answer |
| 10 min, still only a receipt | posts `FACTORY ETA <id> <reason, time>` itself (state `eta-given`) and raises ONE alarm to the inspector per hour, with the count of open requests |
| Roy nudges (`nudge`, `follow-up`, `cannot find`, `still waiting`, `any update`... in the request's thread, Roy's id only) | reopens the request; the next tick answers: status-type = a fresh status; answered before = the answer again, text visible; never answered = `FACTORY ETA` at once and the inspector is told |
| inspector answers | `python3 tools/runner/slack_io.py answer <id> ok --text '<answer>' --as inspector` (also `no --reason`, `eta --reason`, `blocked --reason`) |

Examples of 4 Dec evening:
- `r-live-1853` ("what is running"): our side sent only a receipt (`FACTORY OK`, no text); the status never reached Roy and he had to nudge. Now: ACK, then the status text in the same thread within one tick; if no live state, an ETA after 10 min and an alarm.
- A 1900-character status lost its Credit/Usage part: the dot-channel post was cut at about 1000 characters (`[cut]`). Now see section 4.

## 2. The factory asks the dot (`FACTORY TASK <id> ...`, `REQ dq-...`)
Same tracking in the other direction: the dot answers `ROY ACK <id>` (or `ROY NACK <id> <reason>`) within **15 min**, then `ROY RESULT <id>` within the stated window. No ACK/NACK in 15 min = ONE alarm to the inspector (`DOT NO ROY ACK`, ids, at most once per hour). The quiet reposts of #2032 stay. A NACK is answered by a changed request or by its recorded reason: the reason is kept on the record (`acks[<id>]["reason"]`). Syncs (`sy-`) and handshakes (`dq-new`) are info: no ACK expected.

## 3. Read after write
Every reply and post is read back (`conversations.history`, or `conversations.replies` for a thread reply) and the result is kept on the request (`verified`) and in `slack_bridge.log`:
- `FOUND k of n`: every posted part is there with exactly the text posted;
- `NOT VERIFIED (<reason>)`: message not found, text differs, or the read failed (reason text, for example `missing_scope`). A failed read never reposts (the post happened); the flag `out:not-verified` shows.
The bot needs the history scopes of the channels it posts in (`channels:history`, `groups:history`); without them the line says `NOT VERIFIED (read failed: missing_scope)`. A DM to the owner cannot be read back (see 2074).

## 4. Long messages: numbered parts, never cut
Slack posts are capped at `POST_CAP` = 900 characters. A longer text (an answer, an instant post, a reply) goes out as numbered parts, each under the cap, each read back:
```
FACTORY OK <id> (1/3) <first part of the text>
FACTORY OK <id> (2/3) <second part>
FACTORY OK <id> (3/3) <last part>
```
A top-level post without a verb is `(1/3) <text>`, `(2/3) ...`. A short text stays one post, no numbers. At most 6 parts (`MAX_PARTS`, about 5000 characters): above that the last part ends with `...[cut, N chars more]`, so a cut is never silent. Inbound text from Slack is still cut at 1000 characters (`slack_bridge.MAXLEN`) before it is forwarded.

## What the dot does (for its own prompt)
Wait for `FACTORY ACK <id>`, then the answer line. No answer line after 10 min: expect `FACTORY ETA`. Nudge in the request's thread when you need it sooner. Our `FACTORY TASK`: answer `ROY ACK <id>` within 15 min.
