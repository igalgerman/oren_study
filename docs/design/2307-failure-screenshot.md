# #2307 Optional failure screenshot (design only)

Status: DESIGN ONLY. No live capture, no setting change, no code in this issue. Nothing here is on until the owner answers the questions below.
Goal: when something fails, the owner can see what the child saw, without keeping a picture of the child's play.

## Rules (what is captured, what is not)
- Only the game area: the visible kid screen (the `#screens` area), as `shots.js` already does. Never the whole page chrome, the desktop, other windows or tabs.
- Only at a failure: a save/sync failure after all retries (#129 point), a screen error (`err`/`cerr` events), a failed load. Never on a timer, never "just in case".
- No audio, no video, no microphone, no camera.
- No user text: nothing typed, no parent's own words (`[data-own]`), no input, textarea, select or editable content. If any is visible the shot is skipped, not blanked.
- Never the parent panel, PIN/login or settings (same `allowed()` rule as #462).
- Redact BEFORE storage, on the device, in the cloned copy (never in the live page): remove inputs and text fields as in `svgOf()`; replace the kid's name (the three name tokens' rendered text) and any text node of the free-text parts with a block; blank every image of the avatar/photo. Redaction runs before the canvas is drawn, so the unredacted picture never exists as bytes or leaves the page.
- Small: 480 px wide JPEG, at most about 40 KB, one shot per failure, at most 3 per day, one stored per failure kind.
- Stored owner-only: its own D1 row (or KV key) read only with the owner's key (`DIAG_KEY`); not the `LOG_READ_KEY`, not the Dot key, never linked from the game, `no-store`. Never in GitHub, an issue, a PR or a comment (#786): GitHub gets only the conclusion ("screen X failed to save"), never the picture.
- Short retention: 7 days (shorter than the 14 days of #462), cap 20 rows, oldest dropped, plus an owner "delete all" call.
- Never slows play and never retries: same idle/busy/slow/offline skips as `shots.js`; a failed capture is dropped and counted.

## What can be reused from #129 and #462, and what must change
| From | Reuse | Must change |
|---|---|---|
| #129 `diagLog` / `diagSend` / `/api/diag` | The failure trigger (`diagSend` after retries fail), the one-send-per-failure flag, the family-id hash (6 chars), D1-then-KV fallback, DIAG_KEY read, the 20 KB body limit and the cap/expiry sweep. | The `snap` there is a DOM snapshot of the screen text (`diagSnap()`): it must NOT carry the redacted picture; use a separate field/table (`diagshot`), so the DOM text path and the picture path can be switched off independently. Retention 30 days -> 7 days for pictures. |
| #462 `shots.js` | `allowed()` privacy rule, `svgOf()` clone-and-strip, `grab()` canvas to JPEG, busy/slow/offline skips, size cap, DIAG_KEY-style read. | Trigger: a failure, not six key moments. No `/api/log` batch: it does not ride the event log (a sync failure means that channel may be down); a single POST to the diag route. Add the name/photo redaction (not in #462). Add the opt-in / per-use gate below. Remove the per-day 100 cap (use 3). |
| #462 review page | The key check and the "never linked" rule. | No timeline: one list of at most 20 failures, newest first, owner-only. |
| `dot` key / `LOG_READ_KEY` | none | Pictures are never readable with the automated keys. |

## Two ways to gate it (the owner picks)
- A. Opt-in, off by default: a single switch in the parent area (a new setting, so it needs the owner's OK). On = every failure may store one redacted shot. Simple, no per-use clicks, but it is a standing capture.
- B. Owner-approved per use: nothing is captured on its own; the owner (or the inspector, through an owner question) turns capture on for ONE failure kind for 24 h, then it switches itself off. Safer for privacy, more owner load.
- Recommendation: B, with an automatic 24 h expiry. It keeps the child's privacy (KEEP item) and is rarely needed, since the DOM snapshot of #129 usually explains the failure. If the owner prefers less effort, A with the 7-day retention.

## Owner decisions needed (KEEP: the kid's privacy; one question each, Hebrew with English folded)
1. Do we want failure screenshots at all? (Recommended: not now; the text diagnostics of #129 are enough until a failure is not reproducible.) If no: stop here, nothing is built.
2. Gate: opt-in switch (A) or per-use approval with 24 h expiry (B, recommended)?
3. Retention: 7 days (recommended) or shorter?
4. Redaction rule: skip a shot if any text is visible (recommended) or block out the text and keep the layout?
5. Who may read: only the owner's `DIAG_KEY` (recommended), or also the inspector through a separate read key?
Anything that touches a setting or the build is its own issue after these answers (this note is not an approval).

## Synthetic test plan (no live capture, no real screenshots)
All in `oren2/tests/` (game suite in `run.sh`), fake screens only, the dummy name the build fills in (#791), never a real child's data.
1. Redaction: a fake screen with the dummy name, a fake typed input, a `[data-own]` question and an avatar image. The captured picture (decoded in the test) has none of them: pixel check that the name's area and the avatar area are the block colour; the SVG source has no input value and no name string.
2. Privacy gate: parent panel, PIN screen, text input visible, parent play: capture is refused (as `allowed()` tests in #462); a test walks every screen (`walk.js`, rule #745) and lists the screens where capture would be allowed or refused wrongly.
3. Trigger: a forced save failure after all retries yields exactly one stored picture row; a second failure the same day of the same kind yields none; a 4th failure of the day yields none (cap 3).
4. Gate off: with the gate off (default) a forced failure stores NO picture and sends no request (spy on `fetch`).
5. Skips: busy frame, slow device, offline: no capture, one counter up, no retry.
6. Server (fake D1, as `drop.test.js`): no key = 401; `LOG_READ_KEY` and the Dot key = 403; body over the cap = 413; not a `data:image/jpeg` = 400; rows older than 7 days or beyond 20 are removed; "delete all" empties the table; responses are `no-store`; no picture bytes or names appear in logs.
7. Page: the owner list renders the fake pictures, and has no link from the game (grep the built game for the route).
8. Privacy-to-GitHub: `tools/test_no_playdata_to_github.py` still passes; the doc and tests contain no real name.

## Out of scope
Live capture, any setting, the build, the review page for sessions (#462), video/replay, a new owner script (comes with the build issue if decision 1 is yes).

## Proof of this note
This file. No code, so no new test; the checks that apply are `tools/test_no_playdata_to_github.py` and `tools/test_projects.py`.
