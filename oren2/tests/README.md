# בדיקות — המסע של נועם

בדיקות אוטומטיות שמריצות את המשחק בדפדפן אמיתי (Playwright) ובודקות שהכל עובד: חשבון, כל הפעילויות, לוח ההורים, הארקייד, סנכרון בין מכשירים והשרת של Cloudflare.
כל החבילות רצות במקביל, בערך דקה וחצי.

## Run

```bash
oren2/tests/run.sh            # build + all suites in parallel (~90s), non-zero exit on failure
FULL=1 oren2/tests/run.sh     # also the slow full play-through of every world (desktop + phone)
SHOTS=1 oren2/tests/run.sh    # also save screenshots to tests/.tmp/shots/
JOBS=4 oren2/tests/run.sh     # limit parallel browsers (default 6)
node oren2/tests/arcade.test.js phone   # one suite; desktop|phone variant where supported
```

Logs: `tests/.tmp/logs/<suite>.log`. Every suite prints `PASS …` / `FAIL …` lines and a final `RESULT <name> <pass> <fail>`.

Time budget (#187): run.sh times every suite into `tests/.tmp/times.tsv` and FAILS a suite slower than its line in `tests/budget.txt`
(default 60 s; a bigger budget needs a `# why`); hard timeout 120 s per suite; CI fails a shard over 8 min (`RUN_BUDGET=480`, the rerun-alone time not counted) and shows the
times in the step summary. New test? Add it to an existing suite unless a new one is clearly needed, and give a new suite a budget line.
Shards (#846): `tests/shards.txt` (suite, shard, seconds) decides which of the 6 CI shards runs a suite; regenerate from the latest `times-*` artifacts with `python3 tests/shards.py regen 6 times-*/times.tsv`. A suite missing there goes to the shortest shard.
The test gardener (`python3 tools/test_garden.py`, weekly from the watchdog) proposes trims in ONE issue 'Test trim proposal (week N)'; it never deletes a test.
Needs Node and the `playwright` package with Chromium (no npm install inside the repo).

## Suites

| file | covers |
|---|---|
| math-logic | every generated math question (many samples per level): answers, step lines, hints, options, clocks, column math |
| edge-cases | real-speed level transitions, blocked localStorage, old-save migration, cloud merge rules, key spam, timers, reduced motion, save size |
| regressions | kingdom → badges button, avatar default look + one-time migration, cap hat rendering |
| activities | opens and finishes all ~47 Talents City activities through test hooks; all 15 code-robot levels solvable |
| parent (desktop/phone) | users + parent password, permissions, parts on/off, gradual unlock, skip/reset, messages, badges, daily plan, home, full reset |
| time-missions | today's missions control, daily template, screen-time limit, 5-minute warning, lock screen, bedtime |
| sandbox-voice (desktop/phone) | parent "play as parent" sandbox with its own save + skip bar, voice check |
| unlock (desktop/tablet) | #403 the first tap unlocks audio (desktop Chrome, Android tablet profile); a small muted mark on the speaker button (no popup) when the browser blocks sound, gone once sound plays |
| entry | start screen the kid / parent buttons, parent choice (panel, play, or time together) |
| day-path (desktop/phone) | #677 home level map (story chapters, one big play, an old save keeps its progress), the day's path from enabled parts, something else, together time (parent "I have time now" and kid-led), real-world missions, no tickets / prize / badge toasts, first-time tour, family merge of the new keys |
| fuzz | #3601 random-tap fuzz runner (`fuzz.js`, how to replay: `FUZZ.md`): same seed = same run; green on a clean build, fails with the seed on an injected error / console error / frozen screen / crash |
| arcade (desktop/phone) | all arcade cabinets, records, real clicks (no tickets or prize shop) |
| family-sync | website mode: fresh devices share one fixed family save (no codes or links), old per-device id merged once, settings/progress sync through a fake `/api/save` |
| health | body breaks (water, toilet, movement, eyes) at the end of an activity, meal pauses by the clock, the once-a-day topic suggestion, parent settings and log, family merge |
| timelimit | what is left in the top bar, spoken reminders, finish-the-current-activity grace, count-based limits, the parent's "⏱️ היום" block, a grant from the parent's phone unlocking the kid's device |
| helpbtn (desktop/phone) | #54 one help button on every question of every pack and the math levels: tap 1 = clue, tap 2 = answer + explanation, offered by itself after 2 wrong; texts with nikud and in pregen |
| worker | the website as Cloudflare serves it: the static upload folder `cf/dist/site` (page, icons, manifest, sounds, headers, 404; #6242, `ci/pages_site.js`) and the `_worker.js` bundle: save API (GET/PUT/400/404/405/413), Google voice cache and `/api/tts/pregen` (fake Google) |
| instructions | every activity (and the code-robot level, piano song and typing lesson behind a menu) speaks a short instruction when it opens (#55) |
| eventlog | #348 game event log: `track()` batches to `/api/log` (one D1 row per batch), session cap, capped offline buffer, no retry loop, `/api/log/summary` (daily summary, raw events), 30-day prune; #675 every GET under `/api/log` is 401 without the parent key or the `LOG_READ_KEY` read token; plays two questions through the real worker |
| shots | #462 session screenshots: the six moments linked to their events, the privacy rule (never the parent panel, PIN, typed text or parent play), size and count caps (30/session, 100/day, 14 days), skipped when busy/offline, one write per batch, the key-protected review page (desktop + phone, 401 without key) after playing 3 questions with 2 wrong in a row, the 'where the kid got stuck' digest |
| network | #434 the real website on a slow network (throttled) and with no network: the game opens, the recorded voice plays from the device for lines heard before (service worker), a save made offline waits and is sent when the network returns; CI / cloud only like every suite |
| blindtest | #5759 the blind listening test of the voices, end to end: `cf/tools/blindtest.js` (40 sentences, cost first, no call without `--go`, hard cap, private map, saved marks, result page and objection) against the real worker and the real listening page, with fake vendors |
| blindrating | #6447 model qualification, quota resume, decision rule, a judge that keeps failing on a clip or is gone, private results, and the re-record gate with fake listeners and storage. |
| voice-audit (1/2) | #406 plays every screen (home, every world and level start, every activity, arcade) in a fake audio player: every clip belongs to the line being spoken, has a recording in pregen's lists (keyed `tts:sha256(voice\|rate\|text)` like the site) or is made on first use by a named rule, and the recording matches its text hash; report in the job summary. GitHub Actions / cloud only (refuses even with ALLOW_LOCAL_TESTS=1) |
| kidtext | #422 all kid text (every Hebrew string with nikud in the sources) + every level generator (30 seeds) + every Talents City activity screen (12 runs): no bare word in kid text, no "1" + plural, no וְ before shva, no feminine verb to the kid; false positives in `ALLOW` (with reasons), real ones in `KNOWN` (fixed in the findings issue) |
| bubblewalk (1-6) | #6754 every screen with a help button + the chess light/dark question, every help step, at every window size of the `SIZES` table: the help bubble covers no question line, answer, help, skip or answer box and stays in the window; #6769 every help step shows its bubble with its whole text readable; the friend's short lines after a wrong or right answer cover no keypad key, help, skip or question (and no square or choice of the sudoku) and move nothing, also in the parent's try-out |
| playthrough (FULL=1) | plays every world level by level on a viewport, extras, layout overflow |

**A bubble fault at a new window size is added as a row** to `SIZES` in `bubblewalk.test.js`, not as a new one-size check.
Faults already on main are listed in `bubblewalk-known.json` (screen: "help steps what is covered": sizes). The list is empty since #6769 (a help clue has its own room, friend.css): a fault that really cannot be fixed gets a line there and its reason here. A fault not in the list fails, and so does a listed one that no longer happens: after a layout fix run `BUBBLEWALK_UPDATE=1 node tests/bubblewalk.test.js <n>` for n = 1..6, one at a time (after `tests/run.sh` or a build), and commit the shorter list. A run with a broken screen writes nothing. Screens with no help button are not measured; each part's log names them.

## Voice in advance

`node oren2/cf/tools/pregen.js` (after each deploy that changes kid text) plays the built game headless, collects every sentence the game would send to the Google voice (plus worlds, quests, words, sentences and stories), and creates the missing ones on the site through `POST /api/tts/pregen`. Paced to 15 a minute, stops at 700 new sentences a day (KV free tier); run it again the next day to continue. State: `~/.cache/oren-pregen/`.

## No-repeat rule (#1594)
- A finished or quit mission (path done mark, `daily.q`) is not offered again the same day, on any synced device: sync joins both copies' finished missions.
- A finite bank item is not shown again until its bank is used up (`LEARN.pickItem`). Wrong items come back on schedule (1, 2, 4, 8 days): that is the only intended repeat, plus the math drill (`math`), which repeats by design as spaced practice.
- Tests: `norepeat.test.js` (sync join + a sweep over every home activity).

## Wait rules under load (#1736)
- Never assert after a fixed `sleep` for something the page or the fake server does later (a send, a save, a timeout, a screen after a login). Poll for the condition (`for (k < 50 && !cond) await sleep(100)`, or `waitForSelector`) with a few seconds of room, then assert.
- A test of "nothing more happens" (no retry loop) first waits for the thing that must happen once (the first failing send), then takes its baseline. A page timer that sends by itself (the 60 s tick) is held back with `window.__logGap = 60000` during that check.
- The parent login goes through `L.parentLogin(page, open, nextSelector)` (lib.js): it waits for the next screen, retries once and prints the page state when it still fails.
- A suite that is slow under load is made cheaper; its budget line in `budget.txt` is not raised to hide a flake.
