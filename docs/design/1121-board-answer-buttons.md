# #1121 Board answer buttons: design note (Tier R, review first, nothing built)

Status: DESIGN ONLY. The code is built after the independent Opus security review and the owner's merge OK (Tier R, `owner-merge`). This PR changes no code.

## 1. What is asked
The sw-factory board (#1119, read-only herdr mod) may later show a button on an owner question (for example "yes" / "no" / a recommended option). A press records the owner's answer. This is a fourth answer channel next to the question page, Telegram and the inspector chat (#803). It is the first one a program on the owner's PC draws and clicks for him, so it must be at least as hard to forge as the others.

## 2. How the answer is proven to be the owner's
Rule from #608/#800: only an App-bot record `<!-- owner-answer:KEY ... -->` (written by `qwin.py` through the App) opens a gate. A button must therefore never write a record itself. It only produces a signal that `qwin.py` verifies.

1. Press in the herdr board pane (mouse or key). The mod writes ONE request file `~/.oren/board_answers/<KEY>.req` (private folder, outside the repo): key, chosen option index, a random nonce, the time. The mod has no GitHub access and no App key (#1119: zero GitHub calls stays true).
2. A Telegram confirmation is the proof, not the click. The watchdog (same tick as #803) sees the request and sends the owner, in his own Telegram chat, the question text and the chosen option with two buttons (`אשר` / `בטל`). Only the owner can press those in his own chat, as for #803 (Telegram chat id + bot token are the existing secrets).
3. Only the owner's `אשר` makes `qwin.py board-answer KEY <option> --nonce N` write the record through the App bot: `OWNER ANSWER (board button, owner-q:KEY): <option>` + `<!-- owner-answer:KEY via=board -->`. No `אשר` within 10 minutes: the request expires, nothing is written, the question stays open, one alarm to the inspector.
4. `owner_q.gate` counts a `via=board` record only from the App bot (`trust.answer_ok`), with a bot `owner-answer-final:KEY` marker and no bot undo record: exactly the #803 state machine, a second `via` value. Reuse `chat_states` with `via in {inspector-chat, board}`; the plain `ANSWER_RE` still does not match it.

So a button press alone never opens a gate. The owner's Telegram confirmation does, and Telegram already is a trusted owner channel.

## 3. What can forge it, and why it fails
| Attack | Result |
|---|---|
| Another local session writes a `.req` file (same Windows user) | Harmless: a request only triggers a Telegram prompt to the owner. Nothing is recorded without his `אשר`. Rate limit: at most 1 pending request per key, 3 per hour; more = one alarm. |
| A session writes a fake `owner-answer` record / marker comment | Ignored: not from the App bot (#800 `trust`). Tests exist for this path; they are extended for `via=board`. |
| A cloud session or a PR author fakes a request | Cloud has no access to the PC folder and no App key (#800). |
| Replay of an old confirmation | Nonce is single use and bound to key + option; it expires after 10 minutes; an answered key rejects new requests (first answer wins, as for the page). |
| Wrong option shown vs recorded | Telegram text shows the option text taken from the question comment, not from the `.req` file. `qwin.py` re-reads the question and refuses an index out of range. |
| A pane that is not the real board (spoofed UI) | Same as the others: the real proof is the Telegram `אשר` of the owner. |
| Telegram off | No confirmation = no answer. The question page and Telegram stay the channels. Never a fallback to "button alone". |
| KEEP items (money, secrets, kid's privacy, irreversible deletes) | A board answer is never accepted for them: `qwin.py board-answer` refuses a key whose question is marked `--keep`. They need the page or Telegram. |

## 4. Undo
- Until the record is final: Telegram `בטל` on the confirmation message (bot undo record `<!-- owner-answer-undo:KEY -->`), as #803. The gate stays CLOSED during the undo window for a board answer that was confirmed with the normal 10-minute clock; `אשר` (the owner's own press) is the confirmation, so a board answer is in force right after `אשר` (no extra wait, the confirmation IS the owner act). `בטל` stays possible until the next merge or resume reads the gate, with the message `מאוחר מדי` after that, as #803.
- After it is in force: an override is a new owner question, never an edit of the record.

## 5. Out of scope
Any button that is not an owner answer (merge, deploy, start/stop lane); any write to GitHub from the mod; the Tier R merge OK itself (still only the owner's page/Telegram answer).

## 6. Build plan (after the review only)
1. `tools/herdr/sw-factory-board/`: key handler writes the `.req` file (no network).
2. `tools/runner/watchdog` tick: request to Telegram confirm; expiry + alarm; rate limit.
3. `qwin.py board-answer` + `owner_q` `via=board` in `chat_states`/`gate` (tiny extension of #803).
4. Tests (fake gh, fake Telegram): a request without `אשר` records nothing; a forged record, marker or `.req` from another login/session opens no gate; replay, expiry, out-of-range option, KEEP question refused; undo; the existing gate suites stay green.

## 7. Questions for the security reviewer
1. Is the Telegram `אשר` enough, or should the request also require the `.req` file to be owned by the herdr process (no, same OS user)?
2. Should board answers be limited to non-gate (info) questions, and gate questions need page/Telegram? Recommended: allow gates except KEEP items.
