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
**Owner decision (4 Dec 2026, direct in the inspector chat, exact words): "yes approval in dots. yes big yes".** The route below is enabled. Code: `tools/runner/dot_approve.py` (`issue_code`, `_code_line`, `close`); test: `tools/runner/test_dot_approve.py`. It sits next to the `ROY APPROVE` route; since #2865 a class A `ROY APPROVE` counts at once (section 5a), and the old `FACTORY CONFIRM` step is kept only for class B (with the owner's thumbs-up).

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
- **The general Dot route on the TEST profile (#2806, owner 7 Dec: "he can choose what next, do what I do in the panel and more"; "yes no need code")**. One typed catalog route (#2204), not one feature per example. The catalog (`oren2/parent_actions.json`) says per action what the Dot may do in its `dot` field: `free` = a reversible action with an exact undo, runs with NO one-time code; `yes` = words to the child (message, reminder): the Dot first only SHOWS the exact text (`{state: needs_yes, shown}`, nothing written, nothing queued), and the same call with `confirm: "yes"` (the owner's yes to the shown text, still no code) sends it. No `dot` field = not through this route (reads, anything unknown). #2840: `pause_timed` is `free` too.
  - Real entry: the same worker route as #2799 (`POST /api/mcp`, header `x-test-profile: test`, the isolated TEST save, Bearer `MCP_TOKEN`). Tools on the TEST profile: `pause_today`, `resume_today`, `change_plan` (ops `drop`, `off`, `know` only: the ones the device can undo exactly; `up`, `down`, `add`, `reset`, `new` stay panel-only), `next_by_topic` (the device picks the topic's next mission and makes it the first open one), `skip_now`, `grant_time` (1-60 minutes, like the +10/+20/+30 buttons), `pause_timed` (1-240 minutes, #2840: like `pause_today` plus `set.lim.resume_at`; the kid's device puts the earlier limit back at that time BY ITSELF, with no parent device open, `core.html paResume` run from the game's 2 s tick; it bumps `setT` and uploads, so a stale copy that still says paused cannot undo it; a later grant stays; `undo_action` before that puts back the exact earlier limit and drops the timer; its receipt is `applied` only while the pause and its resume time are visible; `pause_today`, `resume_today` and the undo clear the timer), `send_message`, `send_reminder`, and `undo_action` (receipt id). `next_by_topic`, `skip_now`, `grant_time`, `pause_timed` and `undo_action` exist ONLY on the TEST profile: not in the family `tools/list`, refused there.
  - Verified owner and target: the Bearer token is the verified owner; the target is the one TEST save (the family save is never read or written on this header). Unknown tools and the read tools are refused; there is no tool at all for money, secrets, logins, settings, deletes or merges, and the factory-side model names them as `hard_stop` (a test per kind, with and without a yes).
  - Receipts (sent -> seen -> applied, core.html `paRcpt`): `applied` only when the effect is visible on the kid's device: a limit is a grant when today's limit is that grant; a plan / skip / topic command when the device SAW its effect (`pcE`; `pcA` only says the device took it, so it never makes a receipt `applied`); a message when the device showed it (`set.rem.ok`); an undo when its own effect is visible (`pcU`, the earlier limit back). When the device ran a command and nothing happened (a drop of a mission that is not in the plan, a topic with no mission left, a skip with no mission playing, a skip whose mission ended while it waited, a command called off before it ran) it writes `pcN` and the receipt becomes `failed`, like the Python model; a failed action cannot be undone. A skip still waiting for its safe moment stays `seen` until it fires. A command the device never takes expires (2 h), it never runs late.
  - Undo: `undo_action` with the receipt id puts back the exact earlier value (limit) or sends the device's own undo command (plan, skip, topic); once only; messages and reminders cannot be undone. A skip still waiting on the device is cancelled (it never happens: the undo is `applied`, the skip receipt `failed`); a skip that already fired is taken back (his mission is open again) while the next mission has not begun; later (the existing panel rule) nothing is put back, so the undo receipt is `failed`, never `applied` with nothing restored.
  - The yes is a caller flag (`confirm: "yes"`): the server cannot tell that the owner really said yes, nor that the sent text is the shown text. The Dot's own prompt is what enforces it (show the exact text, wait for the owner's yes, then send the same text with `confirm`). On the family route `send_message` / `send_reminder` ignore `confirm` (they send as before).
  - Audit and revoke: unchanged from #2799: every TEST call is one `dot_audit` row (route `test:<tool>`, ok 0/1, never params or text); a shown-only message is ok 0. The same switch `MCP_TEST_OFF` (owner script `2799_mcp_test_access.py`) refuses ALL of these tools after the redeploy.
  - Factory-side model: `tools/parent_actions.py` `dot_call`, `dot_undo` (a synthetic TEST save; audit kinds `dot_call` / `dot_undo`). Tests: `tools/test_parent_actions.py` (section #2806), `oren2/tests/rcpt.test.js` (worker + device receipts, undo, yes step, revoke, family save byte-identical), `oren2/tests/pday.test.js` (the real device runs and undoes a topic command; no-op drop / skip without a mission / waiting skip cancelled / fired skip undone, too late, called off first: receipts `applied` or `failed` as above), `oren2/tests/mcp.test.js`.
  - Production wiring (the family save, not the TEST save) is NOT part of this change: it needs an owner-run script and the owner's merge OK, after the TEST proof above.
- `parent_action` production entry without a code (#2807, the production half of #2799; owner decision 7 Dec: when the owner asks the Dot, the Dot does it). Route `POST /api/dot/act` with the body `{"action":"pause_today"}` or `{"action":"resume_today"}`, header `Authorization: Bearer <the Dot's own key DOT_READ_KEY>` (no new secret). Code: `dotAct` in `oren2/cf/tools/mcp_part.js` + the one exception in `dotGate` (`make_worker.py`); test `oren2/tests/dotact.test.js`:
  - Only these two actions, on the FAMILY save, no one-time code. Anything else (other actions, other body, bad JSON) = 400 and one audit row; every other route still refuses the Dot key (403). The `x-test-profile` header is ignored here. The answer is `{ok, id, state: "sent"}` only (the device makes the receipt `seen`, then `applied`); never a save field, password or child data. Resume puts the exact previous value back; a resume with nothing to resume = 409.
  - Nothing is wired by the merge: the route exists only while the plain Pages variable `DOT_ACT_ON` is set. The owner script `tools/owner_scripts/2807_dot_act_route.py` sets it (`--check` dry run, backup of the variable names, redeploy; needs `DOT_READ_KEY` to exist; prints no secret); `--undo` deletes it and the live route is gone (403 at the door). Deleting `DOT_READ_KEY` revokes it too. Registered in `registry.json`; test `tools/test_owner_script_2807.py`. Agents never run it.
  - Audit: one `dot_audit` row per call (route `dot:pause_today`, `dot:resume_today`, `dot:other`, ok 0/1; a refused call at the gate is one row with route `/api/dot/act`, ok 0), read with the parent key at `GET /api/log/dot-audit`.
  - Live proof after the owner runs the script: the Dot makes ONE `pause_today` and ONE `resume_today` call and says only the two HTTP statuses and the receipt states (no child or play data); the inspector checks the two `dot:` audit rows. The factory side never calls this route itself.
  - Every other action, card kind, merge decision and hard stop keep their rules; the code route (`dot_run`) is unchanged.
Test: `tools/runner/test_dot_approve.py` (per kind: valid, reused, wrong code, unverified sender, changed action, no yes, expired, closed question; hard kinds; dry run: `WALK=1 python3 tools/runner/test_dot_approve.py` prints a walkthrough with fakes only, test chat, no real card).

### 5c. Can the Dot chat send the authenticated `POST /api/dot/act`? (#2877, checked 8 Dec 2026 against OpenAI's public docs; no live call was made)
**Verdict: not from the existing Dot chat; yes from a separate custom GPT with one Action.** The supported route today is the one-time code (below).
- Blocker for the existing chat: the Dot is a normal ChatGPT chat with the Slack connector and scheduled tasks. It has no plain HTTPS client (#2440: it cannot even do a GET), and a chat has no slot to add an Action. The two things that could carry a call do not fit: (1) an MCP connector (developer mode) offers only OAuth, No authentication or Mixed, no Bearer header, and `/api/dot/act` checks a Bearer key, so the connector cannot send it; `/api/mcp` is the same (and is a different key, `MCP_TOKEN`). (2) Custom Actions exist only inside a custom GPT (the GPT builder), not in an existing chat or project.
- What can: a custom GPT. Its Action takes an OpenAPI schema and the auth type API key with Bearer; the key is saved in the builder, not in the schema, and the builder shows it only as set. A POST asks the user to confirm each call by default (`x-openai-isConsequential` true), which is the owner's yes per call. The key is the existing `DOT_READ_KEY` (no new secret); `DOT_ACT_ON` must be on first (owner script `2807_dot_act_route.py`). Not verified: that a custom GPT may also use the Slack connector, so the GPT is a separate small chat for these two actions only, the Slack Dot is unchanged. OpenAI has announced it will retire custom GPTs in favour of plugins (later in 2026 and 2027, dates by workspace type); build it only if the owner wants this route.
- The schema (no key in it; paste it in the GPT's Action box):
```
openapi: 3.1.0
info: {title: Parent actions, version: "1"}
servers: [{url: "https://oren-game.pages.dev"}]
paths:
  /api/dot/act:
    post:
      operationId: parentAction
      x-openai-isConsequential: true
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [action]
              properties: {action: {type: string, enum: [pause_today, resume_today]}}
      responses: {"200": {description: "ok, id, state"}}
```
- If the owner wants it: one owner to-do (project `oren_study`, key `dot-act-gpt`, at most three short steps, done check = the GPT's one `pause_today` call answers 200 and one `dot:pause_today` row is in `GET /api/log/dot-audit`; not filed by this issue, no card without his yes):
  1. ChatGPT, Explore GPTs, Create: new GPT, Configure, Create new action, paste the schema.
  2. Authentication, API key, auth type Bearer, paste the Dot key there (only there); save, private link only.
  3. Run `python3 tools/owner_run.py` once (its pending list holds `2807_dot_act_route`, which sets `DOT_ACT_ON`; skip if already run), then say "pause today" to the GPT.
- Supported route now, no setup: the Dot's existing Slack relay and the `parent_action` card with the one-time code (sections 5 and 5b: the factory runs `dot_run`, same two actions, receipt sent, seen, applied); or the TEST-profile entry of #2799/#2806 for the isolated test save. A ready Dot with no way to send the POST keeps using the one-time code.

## 5a. General rule: the owner's OK in any owner place counts, no second step (#2865)
**Owner order (7 Dec 2026): "if Dot is doing something on my behalf it needs my OK here or in ChatGPT, but if I approve in any place it is OK".**
- When something the Dot does for the owner, or a factory decision, needs the owner's OK, the OK given in ANY owner place (inspector chat, his ChatGPT Dot chat, console) is enough. Never ask again in another place; add no extra confirmation step.
- Scope: ordinary approvals only (class A: merge-OK of a Tier R / `owner-merge` PR after its Opus review, KEEP questions, design overrides, the two parent actions). The Opus review is unchanged.
- Hard stops stay as they are, because the order does not name them: secrets, keys, logins, money, irreversible deletes, permission and settings edits (class B and the hard kinds). They still go through the owner script or the console (class B also needs his own thumbs-up). Widening them needs his explicit words.
- Code (`dot_approve.py`): `ROY APPROVE <key> "<his words>"` from the verified dot id, for an open class A question, counts at once only when the WHOLE answer is a yes word (yes, ok, okay, approve, approved, go, merge) plus at most the filler words `it, please, now, go, ahead, this, approved`, or an exact Hebrew yes phrase (`כן`, `מאשר`, `מאשר מיזוג`, `כן מאשר`, `כן מאשר מיזוג`, `אישור`); this is an allow list, any other word, any `?` or any other letters means no count: ONE `DOT APPROVAL COUNTS ... via=dot chat` message to the inspector, who records the chat-answer record (the relay is still not the record). Refused with a reason in the audit: sender not the verified dot id (the owner's own id is not the relay either), unknown or closed question, no explicit yes, secret or name in the words, hard-stop kind (no record exists). The one-time-code route (section 5) stays as an option.
- Extra steps a Dot-relayed OK needed before, and why merge confirms were refused: (1) `ROY APPROVE`, then (2) the factory posted `FACTORY CONFIRM <key>: is this approval from the owner?`, then (3) the Dot had to answer `ROY CONFIRM <key> yes "..."` within 10 min, or (alternative) (1) a one-time code shown only in the private owner channel, (2) typed by the owner with `yes, <exact action>` within 30 min. The Dot cannot attest who typed a message in its chat, so in practice it refused the confirm step; the approval then timed out ("no answer in 10 min") and the owner was asked a second time.
- What this change does, and what it does not: the factory side no longer asks a second time. It does NOT change the Dot's own instructions, and nothing here depends on that (no paste text, no owner to-do item). The Dot may still refuse to relay a protected approval; then the owner answers in the inspector chat or the console, and that answer counts (never asked a third time).
- A relayed answer with a condition or a negation after the yes word (`ok but not yet`, `merge later`, `ok do not merge`, `yes, if ...`) does not count (an allow list: `yes when the tests pass`, `ok tonight`, `ok cancel it`, `ok?`, `merge #2891 instead`, `ok אבל לא עכשיו` are all refused). The bridge sends the inspector one `DOT APPROVAL DOES NOT COUNT ... The owner is asked again.` line, and the inspector asks the owner.
- How 5a fits the console-only merge card (#2869, `flow-owner-questions.md`): the card itself is answered only on the console and nothing is relayed through the Dot for it; 5a covers only a plain yes the owner typed in the Dot chat, which the inspector then records through the chat-answer path (`merge_ok` accepts it as the exact option `מאשר מיזוג`). The relay is never the record.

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
