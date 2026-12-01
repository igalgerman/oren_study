# #1121 Board answer buttons: design note (Tier R, review first, nothing built)

**#896 (Telegram removed): the Telegram confirmation in §2 no longer exists. Before this design is built it needs a new proof of the owner (for example the console card), decided in its own issue; the design below is history.**

Status: DESIGN ONLY. The code is built after the independent Opus security review and the owner's merge OK (Tier R, `owner-merge`). This PR changes no code.

## 1. What is asked
The factory board (#1119, read-only herdr mod in `tools/herdr/factory-board/`; today it only renders `.runs/board.json`) may later show a button on an owner question (for example "yes" / "no" / a recommended option). A press records the owner's answer. This is a fourth answer channel next to the question page, Telegram and the inspector chat (#803). It is the first one a program on the owner's PC draws and clicks for him, so it must be at least as hard to forge as the others.

## 2. How the answer is proven to be the owner's
Rule from #608/#800: only an App-bot record `<!-- owner-answer:KEY ... -->` (written by `qwin.py` through the App) opens a gate. A button must therefore never write a record itself. It only produces a signal that `qwin.py` verifies.

1. Press in the herdr board pane (mouse or key). The mod writes ONE request file `~/.oren/board_answers/<KEY>.req` (private folder, outside the repo): key, chosen option index, a random nonce, the time. The mod has no GitHub access and no App key (#1119: zero GitHub calls stays true).
2. A Telegram confirmation is the proof, not the click. The watchdog (same tick as #803) sees the request and sends the owner, in his own Telegram chat, the question text and the chosen option with two inline buttons (`אשר` / `בטל`). Each press is tied to its own confirmation message: the button's callback data carries the request's nonce and is checked against the owner's chat id (or the answer must be a reply to that exact message). #803's bare-`אשר` fallback ('the one pending') is NOT used: with it, a request planted by another session could take an `אשר` the owner meant for something else.
3. Only the owner's `אשר` makes `qwin.py board-answer KEY <option> --nonce N` write, through the App bot and in one go, the record `OWNER ANSWER (board button, owner-q:KEY): <option>` + `<!-- owner-answer:KEY via=board -->` AND the `<!-- owner-answer-final:KEY -->` marker. No `אשר` within 10 minutes: the request expires, nothing is written, the question stays open, one alarm to the inspector.
4. `owner_q.gate` counts a `via=board` record only from the App bot (`trust.bots`), with its bot `owner-answer-final:KEY` marker. Reuse `chat_states` with `via in {inspector-chat, board}`; the plain `ANSWER_RE` still does not match it. Unlike #803, a board answer never goes through `qwin.chat_tick`'s finalize-after-silence path (see §4).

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
| An `אשר` meant for another confirmation | Refused: the press carries the nonce of its own message (or is a reply to it); no 'the one pending' fallback. |
| KEEP items (money, secrets, kid's privacy, irreversible deletes) | A board answer is never accepted for them. Fail closed: `owner_q.py ask` gets a NEW explicit marker for board-answerable questions (today it only knows `--gates`; there is no `--keep`); `qwin.py board-answer` refuses any question without that marker, and KEEP questions are never marked. |
| Remaining risk (exists today, not added here) | Any process running as the same PC user can read the App key and the Telegram bot token, so it can write bot records directly. It cannot forge the owner's own Telegram messages. |

## 4. Undo (one state machine)
- Request written, confirmation sent: `בטל`, or no reply within 10 minutes, drops the request. Nothing is written to GitHub; the question stays open.
- `אשר`: the record and the `owner-answer-final:KEY` marker are written together, so the answer is in force at once.
- After that there is no undo. An override is a new owner question, never an edit of the record.
- Board answers do not use `qwin.chat_tick`'s finalize-after-silence path: silence never makes a board answer final.

## 5. Out of scope
Any button that is not an owner answer (merge, deploy, start/stop lane); any write to GitHub from the mod; the Tier R merge OK itself (still only the owner's page/Telegram answer).

## 6. Build plan (after the review only)
0. Check first: a herdr hooks mod can take a key or mouse event at all (`tools/herdr/factory-board/board.js`, `main.js`), and real owner questions exist that a board button could answer (see §7.2). Either missing = nothing is built.
1. `tools/herdr/factory-board/`: key handler writes the `.req` file (no network).
2. `tools/runner/watchdog` tick: request to Telegram confirm (nonce-bound inline buttons); expiry + alarm; rate limit.
3. `qwin.py board-answer` (writes record + final marker together) + `owner_q` `via=board` in `chat_states`/`gate` + the new board-answerable marker on `owner_q.py ask`.
4. Tests (fake gh, fake Telegram): a request without `אשר` records nothing; a forged record, marker or `.req` from another login/session opens no gate; an `אשר` on another confirmation message does not answer this request; replay, expiry, out-of-range option, a question without the board marker refused; `בטל` before `אשר` writes nothing; the existing gate suites stay green.

The build is its own issue: #1146 (Tier R, `no-automerge` / `owner-merge`); its Acceptance list is this plan plus the review notes.

## 7. Security review answers (PR #1143)
1. The Telegram `אשר` is enough; a file-owner check adds nothing under the same OS user. Condition: each `אשר` is tied to its own confirmation message (nonce in the callback data checked against the owner's chat id, or a reply to that exact message), never the bare-`אשר` fallback.
2. CLAUDE.md 'Owner load' sends the owner only KEEP items and the Tier R merge OK, and this design excludes both, so few questions may be left for a board button. Under Simplicity first, #1146 first checks that real questions exist (or allows only non-gate info questions) before building.
