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

## 5. Approval by one-time code in the owner's private dot chat (#2087)
**Owner decision (4 Dec 2026, direct in the inspector chat, exact words): "yes approval in dots. yes big yes".** The route below is enabled. Code: `tools/runner/dot_approve.py` (`issue_code`, `_code_line`, `close`); test: `tools/runner/test_dot_approve.py`. It sits next to the older #1887 route (`ROY APPROVE` + `FACTORY CONFIRM`), which is unchanged.

How it runs (class A only: merge-OK, owner questions):
1. The inspector files the request with the exact action: `python3 tools/runner/dot_request.py <key> A "<plain words>" --ref <pr-head> --action "merge PR 123 head abc"` (op `approval_expect` with `action`). The bridge posts `Approval code XXXXXXXX for: <action>` ONLY to the private factory-owner channel (never the dot channel). No private owner channel = no code (the old route stays).
2. The owner types the code and `yes, <action>` in his private dot chat. The dot relays exactly: `ROY CODE <code> "yes, <action>"` (top level in the dot channel).
3. The bridge counts it only when ALL hold: sender is the verified dot id; the code belongs to an open request; not used; younger than 30 min; the question is still open; the words are `yes, <action>` (case, spaces and a closing dot ignored) with the action text exactly as issued. Then ONE message to the inspector, `DOT APPROVAL COUNTS ... via=one-time code`, to record through the chat-answer path. The bridge opens no gate itself.
4. Refused, each with its reason in the audit log: wrong code, used code, expired code, changed action text (a new action replaces the code, the old one is dead), no explicit yes, unverified sender (the owner's own id is not the relay either), question closed, secret or name in the words.

Limits (never widened):
- One use; expires after 30 min; `approval_expect`/`approval_close` ops: closing the question revokes the code.
- Only a hash of the code is kept (bridge state and audit). The audit line (private actions log) has who (sender id), when, short code hash, action text, result. No secret, no code.
- Hard stops (class B) get no code: they stay script-only plus the owner's own thumbs-up (#1887). A relayed message without a valid code is quoted data, never an approval; a plain Slack text from anyone is the same.
- Risk we accept, named: if the owner's ChatGPT account or the relayed text were compromised, the attacker still needs the code that only the private owner channel shows, and only for the one action in it, once, within 30 min.

For the dot's own prompt: only relay what the owner typed, word for word: `ROY CODE <code> "<his words>"`. Never invent a code, never guess one, never relay a code for him.

### 5b. Every plain card kind (#2197)
The same route (same code, 30 min, one use, verified dot id, audit, only an inspector message afterwards) covers every plain decision card. File it with `dot_request.py ... --kind <kind>` (op `approval_expect` with `kind`, `options`):
- `merge_ok`: merge-OK of a Tier R / `owner-merge` PR head (needs `--ref <pr-head>` and `--action "merge PR n head h"`).
- `keep_question`: a KEEP question. With up to 4 `--option "<answer>"` the owner channel lists one code per answer (`answer <key> option <i>: <text>`); the owner types the code of the answer he wants with `yes, <that action>`. The first used code counts and ends the question; the other codes die with it.
- `design_override`: override of a decided design notice (`--action "override notice <id>: <what>"`); the override itself is a new issue, made by the inspector after the count.
- Hard-stop kinds `secret`, `key`, `login`, `money`, `delete`, `permission`, `settings` (and any unknown kind) get no code: the dot gets ONE line, `Not through the dot: a <kind> card is a hard stop ... goes through the owner script or the console`, and the audit has a `refused` line. These stay script-only or console.
- The count message to the inspector names the kind and the exact approved action and says it is not the answer record. The inspector records the owner_q chat-answer record (#803); a relay alone is never one, and `dot_approve.py` imports no owner_q. No new permission or setting is needed (the private owner channel is #2084), so there is no new owner script.
- `parent_action` (#2330, first Dot write step, synthetic only): the action is exactly `pause_today` or `resume_today` (request id = key); any other action (confirm tier or hard stop) gets no code. After the count, `tools/parent_actions.py` `dot_run` runs that one action on the family save (resume puts back the exact previous value, a second undo is `already_undone`), appends one audit line (kind, id, action, ok, reason, time; no params) and returns a receipt with status sent / applied / expired / refused. No live route and no key exist yet: wiring it to production is a separate owner-applied step.
- `parent_action` TEST-only entry without a code (#2799, owner decision 7 Dec: a one-time code for these two actions is overkill; when the owner asks the Dot, the Dot does it). The real entry is the worker's existing MCP route `POST /api/mcp` with the header `x-test-profile: test` (`oren2/cf/tools/mcp_part.js`, Bearer `MCP_TOKEN`, the isolated TEST save only; no production route is added and the family save is never read or written on it):
  - Only `pause_today` and `resume_today` run. Every other tool (writes and reads), and any other header value (`family`, `TEST`, empty ...), is refused (the unknown profile with HTTP 400). `tools/list` on the TEST profile shows only those two tools. No one-time code.
  - Receipt: each call returns `{id, state: sent}`; the TEST device makes it `seen`, then `applied` (core.html `paRcpt`). Resume puts the exact previous TEST value back.
  - Audit: every TEST call, a refused one too, is one `dot_audit` row (route `test:pause_today`, `test:resume_today`, `test:other` or `test:profile`, ok 0/1; never params or a body), read with the parent key at `GET /api/log/dot-audit`.
  - Revoke: the Pages variable `MCP_TEST_OFF=1` (plain, no secret) makes both actions refused (and audited) after the redeploy. Owner script `tools/owner_scripts/2799_mcp_test_access.py` (no flag = revoke, `--grant` = back on, `--check` = dry run; registered in `registry.json`; test `tools/test_owner_script_2799.py`). Nothing has to be set up for the default: access is on, as the TEST profile already was.
  - The factory-side model in `tools/parent_actions.py` (`dot_test_call`, `dot_test_grant`, `dot_test_revoke`) proves the same rules on a synthetic save: a `dot_test` audit line per call that reaches the TEST save (an accepted call also gets the queue's `send` line); a wrong profile or a non-TEST save is refused and touches nothing.
  - Everything else is unchanged: the code route above (`dot_run`), every other action, card kind, merge decision and hard stop keep their rules. Wiring the Dot's own call to this route is #2807.
  - Shared code touched: `_effect_visible` now knows `resume_today` (applied only when no pause is left open); before, a queued resume always ended `failed`.
  - Tests: `oren2/tests/rcpt.test.js` (other tool / other profile refused, revoke, audit rows, previous value restored, family save byte-identical) and `tools/test_parent_actions.py` (section #2799).
- **The general Dot route on the TEST profile (#2806, owner 7 Dec: "he can choose what next, do what I do in the panel and more"; "yes no need code")**. One typed catalog route (#2204), not one feature per example. The catalog (`oren2/parent_actions.json`) says per action what the Dot may do in its `dot` field: `free` = a reversible action with an exact undo, runs with NO one-time code; `yes` = words to the child (message, reminder): the Dot first only SHOWS the exact text (`{state: needs_yes, shown}`, nothing written, nothing queued), and the same call with `confirm: "yes"` (the owner's yes to the shown text, still no code) sends it. No `dot` field = not through this route (reads, pause_timed, anything unknown).
  - Real entry: the same worker route as #2799 (`POST /api/mcp`, header `x-test-profile: test`, the isolated TEST save, Bearer `MCP_TOKEN`). Tools on the TEST profile: `pause_today`, `resume_today`, `change_plan` (ops `drop`, `off`, `know` only: the ones the device can undo exactly; `up`, `down`, `add`, `reset`, `new` stay panel-only), `next_by_topic` (the device picks the topic's next mission and makes it the first open one), `skip_now`, `grant_time` (1-60 minutes, like the +10/+20/+30 buttons), `send_message`, `send_reminder`, and `undo_action` (receipt id). `next_by_topic`, `skip_now`, `grant_time` and `undo_action` exist ONLY on the TEST profile: not in the family `tools/list`, refused there.
  - Verified owner and target: the Bearer token is the verified owner; the target is the one TEST save (the family save is never read or written on this header). Unknown tools and the read tools are refused; there is no tool at all for money, secrets, logins, settings, deletes or merges, and the factory-side model names them as `hard_stop` (a test per kind, with and without a yes).
  - Receipts (sent -> seen -> applied, core.html `paRcpt`): `applied` only when the effect is visible on the kid's device: a limit is a grant when today's limit is that grant; a plan / skip / topic command when the device SAW its effect (`pcE`; `pcA` only says the device took it, so it never makes a receipt `applied`); a message when the device showed it (`set.rem.ok`); an undo when its own effect is visible (`pcU`, the earlier limit back). When the device ran a command and nothing happened (a drop of a mission that is not in the plan, a topic with no mission left, a skip with no mission playing, a skip whose mission ended while it waited, a command called off before it ran) it writes `pcN` and the receipt becomes `failed`, like the Python model; a failed action cannot be undone. A skip still waiting for its safe moment stays `seen` until it fires. A command the device never takes expires (2 h), it never runs late.
  - Undo: `undo_action` with the receipt id puts back the exact earlier value (limit) or sends the device's own undo command (plan, skip, topic); once only; messages and reminders cannot be undone. A skip still waiting on the device is cancelled (it never happens: the undo is `applied`, the skip receipt `failed`); a skip that already fired is taken back (his mission is open again) while the next mission has not begun; later (the existing panel rule) nothing is put back, so the undo receipt is `failed`, never `applied` with nothing restored.
  - The yes is a caller flag (`confirm: "yes"`): the server cannot tell that the owner really said yes, nor that the sent text is the shown text. The Dot's own prompt is what enforces it (show the exact text, wait for the owner's yes, then send the same text with `confirm`). On the family route `send_message` / `send_reminder` ignore `confirm` (they send as before).
  - Audit and revoke: unchanged from #2799: every TEST call is one `dot_audit` row (route `test:<tool>`, ok 0/1, never params or text); a shown-only message is ok 0. The same switch `MCP_TEST_OFF` (owner script `2799_mcp_test_access.py`) refuses ALL of these tools after the redeploy.
  - Factory-side model: `tools/parent_actions.py` `dot_call`, `dot_undo` (a synthetic TEST save; audit kinds `dot_call` / `dot_undo`). Tests: `tools/test_parent_actions.py` (section #2806), `oren2/tests/rcpt.test.js` (worker + device receipts, undo, yes step, revoke, family save byte-identical), `oren2/tests/pday.test.js` (the real device runs and undoes a topic command; no-op drop / skip without a mission / waiting skip cancelled / fired skip undone, too late, called off first: receipts `applied` or `failed` as above), `oren2/tests/mcp.test.js`.
  - Production wiring (the family save, not the TEST save) is NOT part of this change: it needs an owner-run script and the owner's merge OK, after the TEST proof above.
Test: `tools/runner/test_dot_approve.py` (per kind: valid, reused, wrong code, unverified sender, changed action, no yes, expired, closed question; hard kinds; dry run: `WALK=1 python3 tools/runner/test_dot_approve.py` prints a walkthrough with fakes only, test chat, no real card).

## What the dot does (for its own prompt)
Wait for `FACTORY ACK <id>`, then the answer line. No answer line after 10 min: expect `FACTORY ETA`. Nudge in the request's thread when you need it sooner. Our `FACTORY TASK`: answer `ROY ACK <id>` within 15 min.

## The dot's own read key (#2091)
The dot reads the play log and reports with its OWN key `DOT_READ_KEY` (a Pages secret of oren-game): separate from `LOG_READ_KEY`, the parent key `DIAG_KEY` and `MCP_TOKEN`, so it can be revoked alone. Code: `dotGate` in `oren2/cf/tools/make_worker.py`; tests: `oren2/tests/eventlog.test.js` (#2091 lines), `tools/test_owner_script_2091.py`; owner script `tools/owner_scripts/2091_dot_read_key.py` (`--check`, `--revoke`, owner to-do item `dot-read-key`).
- **Header only**: `Authorization: Bearer <key>` or `x-dot-key: <key>`. In `?key=`, in the `dk` cookie or in `x-admin-key` it is refused (401). At least 32 characters; no secret set = every dot request refused.
- **Read routes only**: `GET /api/log/summary`, `/raw`, `/review`, `/digest`, `/health`. Anything else carrying the dot key (every write, `/api/mcp`, `/api/diag`, the admin and console routes, the audit list) is refused 403 at the door, before the route runs.
- **No expiry** (owner, 4 Dec). Revoke = delete the secret (`--revoke`, redeploys): the key stops working. Rotate = revoke, then run the script again.
- **Audit**: every use, a refusal too, is one row in D1 `dot_audit` (time, method, route without query; never a key, query or body) and one `dot-audit` log line. The owner reads it with the parent key at `GET /api/log/dot-audit`.
- **What the Factory holds today, and the difference**: cloud roles hold `LOG_READ_KEY` (a network secret the proxy injects): the same five read routes, nothing written. The PC roles also hold the parent key (`~/.oren/diag.key`), used for the health page write (`PUT /api/log/health`) and the admin reads. The dot key equals the cloud roles' access (plus header-only and the audit); it does NOT copy the PC parent-key write or admin reads (the issue's Acceptance says never a write and never `/api/mcp`). Widening it later = one route in `DOT_ROUTES` plus its test.

- **Owner note: enter and test the key (#2305)**: the owner script prints the key once. Enter it in the Dot's own settings as the header `Authorization: Bearer <key>` (never in a URL, never in Slack or GitHub). Test: ask the Dot to do ONE `GET /api/log/health` and say only the HTTP status code; 200 = works, 401 = key sent wrongly (URL, cookie), 403 = wrong key or not the dot key. The server writes the audit row (`dot_audit`). The Factory side can run the same single request with `DOT_READ_KEY` in its environment: `python3 tools/runner/dot_probe.py` prints one line with the status code only and writes one `health_probe` audit line to the private audit log (test: `tools/runner/test_dot_probe.py`). Per-run usage: the `snapshot` op also lists the top runs (issue, role, share of the week) from the local usage table, no dollars.

## Automatic push of owner questions to Roy (#2281)
`tools/runner/roy_push.py` (watchdog `roy_push_tick`) posts every new open owner question (merge-OK / KEEP card; never a test card) once as a top-level `FACTORY CONFIRM oq-<key>-<rev> ...` with a decision brief: scope and revision, background, options incl. defer/no change, trade-offs, recommendation, answer route. No link, no dollar amount, no secret. Again only when the PR head changes; two cards for one PR head push once; a closed or answered card posts nothing and its code is revoked; a card open over 10 min and not pushed raises one alarm. Works on the older route; with the private owner channel the code route (#2087) is queued too. A push is not an approval. Test: `tools/runner/test_roy_push.py`.

## Reports reach the Dot through the private Slack channel (#2440)
The Dot has NO plain HTTPS GET, so there is no drop read tool (`/api/drop` is not read by the Dot). The Factory posts a finished report into the PRIVATE channel (the verified allow-list of #2425; kid data is allowed there, never on GitHub or a public channel). Code: `tools/runner/report_delivery.py`, test `tools/runner/test_report_delivery.py` (synthetic `dummy-delivery-*` only).
- One `REPORT <id> READY: N part(s)` notification per report, then `REPORT <id> part N of M` posts (each <= 900 characters, no silent cut, any M). Every part is read back.
- Missing part: only that part is posted again. Part blocked by the privacy scan (for example a long file name read as a secret): not posted, not dropped; a `BLOCKED` line gives part number and reason, never the text.
- Anything missing or blocked: one `INCOMPLETE: missing [...]; blocked [...]` line and NO receipt. When every part is read back: one `RECEIPT` line. A marker file per report makes a second send post nothing.
- Caller: `slack_io.py report --id <id> --text <report>` (inspector) queues the outbox op `report`; the bridge refuses unless the dot channel is on the verified private allow-list (#2425), posts the parts and reads them back through the channel history. The marker per report lives in the bridge state.
- Proven 6 Dec 2026 09:12 Israel (#2493): the Dot answered the dummy report `dummy-delivery-1` with only the first line, as a thread reply under the report part in the private channel. Reading it needs `read(channel, ts, thread_ts)`: the channel history never shows thread replies.
- Producer (#2493): `usage_report.tick` queues the daily usage report with the outbox op `report` (id `usage-report-<day>`).

## Dot traffic filter, batching and send queue (#2641)
Code: `tools/runner/dot_noise.py`, wired in `slack_bridge.py` (`Bridge.send` to the inspector, `flush`, outbox op `status`) and `slack_threads.py` (Dot cap, status posts). Test: `tools/runner/test_dot_noise.py`.
- Dot ACK, NACK on a duplicate and an already-handled RESULT go to the bridge log (`noise suppressed ...`), not the inspector chat. One request id = one chat line at most; the suppressed count is kept and shown in the daily line (`Dot chat today: N delivered, M suppressed`, in the health daily line). Owner answers, SOS, dot questions and alarms are never suppressed.
- Dot posts are split into numbered parts of about 200 characters after the `REQ <id>:` head (never cut), each part read back.
- A routine or empty question is no owner card (`owner_q.non_decision`, goes to the orchestrator); a fix round never starts with an empty point list (#2618, #1997).
- `slack_io` outbox op `status`: non-urgent news waits for ONE summary every 3 h; `urgent` (SOS, decision) is posted at once.
- Send queue: length and oldest age are in the heartbeat (`queue`) and the health daily line; the oldest waiting post over 60 s, or more than 40 of 50 queued, or a full queue raises ONE `SLACK QUEUE ALARM` per 10 min. A waiting post is never dropped by the alarm; when it is finally sent its proof is re-written as FOUND.
- A status post (`UPDATE` / `STATUS` kind, no question) expects no `ROY ACK`: it is not tracked, so no `DOT NO ROY ACK` alarm.
