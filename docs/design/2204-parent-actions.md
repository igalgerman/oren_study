# #2204 Parent actions and play management: inventory, design, study

Status: design note + first safe slice. Local and synthetic only: no production permission, no write key, no real play data, no live change.
Slice 2 (#2399): pause_timed, next_by_topic, preview in the same module.
Code of the slice: `tools/parent_actions.py` (catalog + validator), test `tools/test_parent_actions.py`. Neutral text: "the kid", "the parent", "the Dot".

## 1. Inventory: the parent commands that exist today

All of them already work for a human in the parent panel; the MCP server (#674) exposes a subset to Claude / ChatGPT with the same code path ("only what the panel can already do").

| # | Command | Where it lives | Stored as (family save) | Reached from | Undo today |
|---|---|---|---|---|---|
| 1 | Message the friend says aloud (max 120 chars) | `health.js` (#353), `mcp_part.js` `send_message` | `set.rem {k:'msg',x,at,t,to,by}` | panel, MCP | no (a seen message stays seen) |
| 2 | Reminder: water / toilet / eat, now or in up to 60 min | `health.js` (#46), `mcp_part.js` `send_reminder` | `set.rem {k,at,t}` | panel, MCP | no |
| 3 | Ready one-tap reply to what the kid showed (6 fixed lines) | `health.js` `H.reply` (#413, #679) | `set.rem` | panel only | no |
| 4 | Plan change: drop / add / up / down a mission, topic off today, "he knows this level", back to regular plan, new path | `pday.js` (#359, #648), `mcp_part.js` `change_plan` | `set.pc [{i,k,a,d,t}]`, applied once on the kid's device (`pcA`) | panel, MCP | yes: `k:'undo'` (a = command id, `pcU`) |
| 5 | Skip what he plays now | `pday.js` (#614) | `set.pc k:'now'` | panel only (not in MCP) | yes, `undo` |
| 6 | New day (put open missions aside) | `pday.js` (#648) | `set.pc k:'new'` | panel, MCP (`change_plan new`) | via `reset` |
| 7 | Daily limit, bedtime, today's grant ("+15"), stop now, no limit today | `talents.js` `LIM`, `grant`, `stopNow` (#132, #361) | `set.lim {daily,bed,nofin,today}` | panel; MCP only `pause_today` / `resume_today` | `resume_today` / set again |
| 8 | Kid-skip allowance (off / 3 a day / all) | `pday.js` (#616, #634) | `set.skip` | panel only | set again |
| 9 | Break length, topic suggestion threshold, meal times, which health prompts are on | `health.js` `set.hl` (#1725) | `set.hl` | panel only | set again |
| 10 | Answer to the game's "lock / don't lock / nudge" question | `health.js` `H.lqAnswer` (#1727), `parentpush_part.js` | `set.lq.q[].a` | phone notification, panel | one-shot (the answer is final) |
| 11 | Parent notifications on/off | `parentpush_part.js` | KV `pp:<hash>` (the waiting request: D1 meta `ppreq:<hash>`) | panel | unsub |
| 12 | Read tools: day summary, play log, progress | `mcp_part.js`, `/api/log/*`, Dot read key (#2091) | read only | MCP, Dot (read routes) | n/a |

Transport facts every new action inherits (do not rebuild): settings are newer-wins by `setT`; the lock requests (`lq.q`, #6153) and `pc` are lists joined by id (a command is never lost, an `undo` calls it off); the kid's play device alone applies commands (#617, `O.kidDev`); MCP writes are rate-limited (60/h per token), appended to `set.mcpLog` (newest 30) and shown in the parent panel; MCP has no delete tool.

## 2. Design: one allow-listed action interface

One typed catalog, three kinds of caller (the parent panel, MCP, the Dot / the Factory) going through the same check. Only the catalog entry decides what may run; a caller never names a function or a field.

### 2.1 Catalog schema (per action)
`{ id, tier, enabled, reversible, undo, params{name: {type: str|enum|int|id, bounds}}, maps_to }` (see `tools/parent_actions.py`; the same shape is what MCP `tools/list` already publishes as `inputSchema`).
- `maps_to` names the existing command of section 1; the catalog adds no new capability, it names and bounds the existing ones.
- Every param is typed and bounded (length, enum, integer range, id regex). An extra param, an extra request field, a wrong type = refused.
- `enabled` is a separate switch from "exists in the catalog": the design lists the whole set, the first slice enables one entry. A catalog entry that is not enabled is refused with `not_enabled`.
- Not in the catalog at all (never reachable through the Dot): anything touching money, secrets, logins, the kid's privacy, deletes, settings of the system itself. These stay script-only or console (as in `dot-protocol.md` 5b hard stops).

### 2.2 Verified owner and target
A request is `{id, action, params, owner, target}`.
- **Owner**: the sender is checked, not the words. In production the Dot route already has a verified-sender rule (verified Dot id, `dot_approve.py` / #2087: the one-time code issued only to the private owner channel). The validator takes the owner id as input and refuses anything but the one allow-listed owner id (`owner_not_verified`). A relayed text is quoted data, never an authority.
- **Target**: one allow-listed child profile id. A request for any other target is refused (`target_not_verified`). The family id (the save secret) is never in a request or in a receipt.
- **Replay**: a request id that already ran is refused (`replay`): a repeated chat message cannot run twice.

### 2.3 Receipt
Every request, run or refused, returns `{id, action, ok, reason, undo}`: success says what the undo is, failure says one machine reason (`unknown_action`, `bad_request`, `bad_params`, `owner_not_verified`, `target_not_verified`, `not_enabled`, `confirm_required`, `replay`). The Dot turns it into one plain line. Receipts carry no params and no text of the kid. "Sent" is not "done": the second receipt is the kid-device acknowledgement (section 3).

### 2.4 Audit
One append-only line per request, run or refused, in the family save next to the existing `set.mcpLog`: `{kind: run|undo, id, action, ok, reason, t}`. No params (a message text or a mission id is private). Kept for 30 days / newest N, shown in the parent panel. Refusals are logged too: an attempt at an unknown action is exactly what the parent wants to see.

### 2.5 Undo
Only where the catalog says `reversible` with an exact inverse: `pause_today` -> `resume_today` (puts back the value that was there before, not a guess), plan commands -> `pc undo`, limits -> previous value. Messages and reminders are not reversible; they get a confirm tier instead. An undo is itself audited, can run once (`already_undone`), and needs the original receipt id (`no_such_receipt`).

### 2.6 Confirmation tiers
| Tier | Rule | Examples |
|---|---|---|
| safe | reversible with an exact undo, no new words to the kid, no data loss: runs on the allow-list alone | pause_today / resume_today |
| confirm | kid-facing words, plan changes, grants of time: the owner confirms the exact action with the existing one-time code (30 min, one use, #2087) before it runs | send_message, send_reminder, change_plan, skip_now, grant_time |
| not through the Dot | money, secrets, logins, privacy, deletes | stays script-only |

The first slice runs only `safe`; the executor refuses any other tier (`confirm_required`) even if an entry were enabled by mistake.

### 2.7 What the first slice proves (and does not)
Proves: unknown/unsupported/malformed requests execute nothing (state unchanged, refusal audited), an unverified owner or target runs nothing, one reversible command (`pause_today`) runs and undoes on a synthetic save with a receipt and audit. Does not: any Dot write path, any live route, any real save, any key.

## 3. Study: play management

### 3.1 Capability matrix (existing vs missing)
Kind: **R** = a recommendation (the game or the assistant suggests, the kid or parent may ignore); **C** = an explicit, verified parent command (it changes what the kid sees).

| Need | Exists | Kind | Parent panel | MCP | Missing |
|---|---|---|---|---|---|
| Break, then resume | `pause_today` / `resume_today`; kid break prompts (`set.hl.brk`, day-log `b`) | C (pause), R (break prompts) | yes | pause/resume today only | a timed break with auto resume ("back at 17:30"); a pause that says why to the kid; a break that keeps the current activity open |
| Next activity / topic | plan commands add/up/down/drop/off/new; topic suggestion after N minutes (#1725); "he knows this level" | C (plan), R (suggestion) | yes | `change_plan` | choosing by topic or skill name instead of a step id; "play X next" as one verb; preview of what the plan will look like |
| Time | daily limit, bedtime, grant, stop now, none today (#132, #361) | C | yes | pause/resume only | grant time and "no limit today" from MCP; a grant with an automatic end |
| Skip | skip current mission (#614), undo; kid skip with allowance (#616) | C (parent), kid choice | yes | no | `skip_now` in MCP; skipped-count visible per topic in one place |
| Choice | the game asks lock / don't lock / nudge (#1727); gentle suggestion instead of locks (#1725); the kid's own skip; 6 ready replies | R + kid choice | yes | no | a way for the kid to say "later" to a parent command (today a command is applied, not offered) |
| Messages | message, reminder, ready reply | C | yes | message, reminder | the "sent -> heard" receipt exists only in the panel; MCP and any assistant caller get "ok" with no kid-side acknowledgement |
| One common interface | MCP is the only allow-listed one; the panel calls code directly | - | direct | yes | the single catalog of section 2 shared by panel, MCP, Dot, Factory |

Conclusion: the control surface is mostly there. The gaps are (a) the missing verbs: timed break, topic-level "next", grant and skip from the assistant interface; (b) one shared catalog instead of two lists; (c) receipts with a kid-side acknowledgement; (d) a confirm tier for everything the kid hears.

### 3.2 Read-only stats map
All sources already exist and are read-only; nothing here needs a new write. (No numbers appear in this note; thresholds below are proposals, not measured values.)

| Question | Source | Field |
|---|---|---|
| Attempts | skill model `save.lrn.k[skill].n`; day log line `[min,id,stars,ok,n,helped,o]` (n = questions); play log answers | `n`, `n` |
| Accuracy | `k.h` = last 12 first-try answers, decay-weighted (`LEARN.acc`); `ok/n` per day-log line | `h`, `ok/n` |
| Hints | day-log `helped`; `x.ra` read-aloud taps; play-log help events (`help` counts in `evSummary`) | `helped`, `ra`, `help{}` |
| Repeats | the same id on several lines or days in the day log; `k.d` / `k.u` review step `i` | `id`, `i` |
| Recency | `k.d` (last day), day-log date, `save.now.t` (playing now) | `d`, `t` |
| Left in the middle / skipped | day-log `o` = `q` (left), `s` (not reached), `p` (parent skip), `k` (kid skip, `x.sk`) | `o`, `sk` |
| Coverage by skill | `LEARN.summary` zones (new / learning / mastered / hard / due); the universe map (#1069 C1: reached / always-open items) | zone, `universe.json` |
| Time | `save.time[day]` seconds; `x.sc` seconds in one activity | `time`, `sc` |

How to tell the three states (proposed rule, to be tuned by a reviewer on real data in the private data folder, never on GitHub):
- **Observed strength**: enough evidence AND consistent: at least 6 answers on at least 2 different days, weighted accuracy high (the model's `mastered` zone is 0.88 with n >= 5), few hints, not left in the middle. Report as "seems strong in X", with the evidence count.
- **Friction**: enough evidence AND the signal is negative, any of: weighted accuracy low (the model's `hard` zone is < 0.6), hints on most items, left in the middle or skipped repeatedly across days (kid skip or parent skip), long time with no progress. Report as "friction in X: <which signal>", a suggestion for a recommendation (R), never an automatic command.
- **Insufficient evidence**: fewer than 3 answers (the model's own `new` zone), or only one day, or the signals disagree. Say so, do not guess. A skill never played is "not covered", not "weak".
- A kid-chosen skip is not evidence of weakness by itself (it is a choice); count it only as friction when it repeats on the same item on different days.
The output of the map is a conclusion line per topic ("topic X: strength / friction / not enough yet"), which is the only form that may reach GitHub (#786). The numbers stay private.

### 3.3 Comparison: how an action should behave
| Question | What exists | Recommended rule |
|---|---|---|
| Two-device routing | commands go through the family save; only the kid's play device (latest play heartbeat, `O.kidDev`) shows and applies them (#617, #1433, suite #746) | keep: a catalog action is written once to the family save; the receipt is "sent" until the kid's device pulls, then "applied" |
| Acknowledgement | panel shows "sent…" then "heard ✓" for message, reminder and skip (#617) | one receipt shape for every action: `sent` -> `applied` / `expired`; the Dot relays both lines |
| Offline | settings are newer-wins by `setT`; the kid's device pulls every ~12 s while playing; an old unread command goes stale (reminder `REM_OLD` 2 h) | every action has a validity window; at expiry the receipt says `expired`, it never runs late. A kid device offline keeps the command until the window ends |
| Undo | `pc undo` / `pcU`, `resume_today`; none for messages | undo only where an exact inverse exists (section 2.5); the receipt names it; the rest is the confirm tier |
| Child choice | game asks the parent (lock / no / nudge), kid skip, suggestions instead of locks (#1725) | prefer R over C: a plan or topic change is offered as a suggestion the kid can accept ("later" is a valid answer); C is for time and pause, where the parent decides |

## 4. Priority roadmap

Already done (reuse code and tests): #359 parent panel / day view, #614 skip current mission, #617 commands on the right device, #648 new day, #674 MCP server, #1433 two devices uploading at once, #746 two-device suite, #1725 gentle suggestion, #1727 lock question by notification, #2087 / #2197 approval by one-time code, #2091 Dot read key.

Proposed next steps, in order (proposals only; none is filed as an issue by this PR):
1. **Catalog as the one source** (this slice's `parent_actions.py` shape): make MCP `tools/list` and the panel read it; a CI check that every MCP tool is a catalog entry and the reverse. Small, no new capability.
2. **Receipt + audit in the family save** for MCP writes (extends `set.mcpLog` with the `sent / applied / expired` state); test with `tests/kidcmd.test.js` two-device setup (#617, #746).
3. **Read-only stats conclusions** (section 3.2) as one function over the existing sources, with a synthetic test; output = conclusion lines only.
4. **Missing verbs, one reviewed issue each**: timed break with auto resume; `skip_now` and `grant_time` in MCP; topic-level "next" (by topic name).
5. **Dot write path** (first synthetic step built in #2330: `dot_run`, kind `parent_action`): only after 1 to 3, as a separately reviewed owner-only allow-list with the confirm tier (#2087 code route) and the audit; starts with `pause_today` / `resume_today`; never any hard-stop kind.
6. **Child choice**: turn plan changes into a "suggest to the kid" mode (kid may say later), measured by the stats map.

## 5. Safeguards of this change
No file under `oren2/` is read or changed; no network, key or secret; the test builds its own synthetic save; the validator is not imported by any production code. Any future Dot write is a separate owner-only allow-list issue with its own review.
