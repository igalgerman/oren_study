# Voice map: every way the game speaks (#396, voice audit 1/11)

Line numbers are from `main` on 27 Nov 2026 (commit 7bd6c2c) and drift as the code changes; the function names stay.
`index.html` lines are in the core (outside the injected `<!--TALENTS-->` part).
The check: `oren2/tests/voice-stats.test.js` (#396 lines, scanner `oren2/tests/voicescan.js`) fails when any code starts the
browser's own speech outside `browserSay`, and when a file that speaks is missing from this map.

## 1. One entry point: `say(text, lang, slow)`

Every spoken sentence goes through `say()`. Since #397 (audit 2/11) `say()` only puts the sentence in ONE speech queue
(`SQ`, `sayNext`, `sayOne` next to `say` in `index.html`): one sentence at a time, the next starts when the one before ends
(never two voices together, never cut in the middle). `hush()` empties the queue and stops the voice. The same sentence twice
in a row is said once; at most 3 wait. A voice that never reports its end is let go after about twice its length (`sayGuard`).
Since #399 (audit 4/11) each queued line carries its screen id (`SQ.scr`, +1 on every `setScreen`): a line with an old id is
dropped (4 places: when it would start, after the voice check, when its slow Google audio arrives late, or when the Google voice fails in `fall` or its retry fetch ends), so it is never spoken on a newer screen.
Since #1444 a line said LATER (a choice read by itself, the word that plays by itself, a coach hint, a story line on the result card) is asked with
`O.later(ms, fn, kind)` (`later` next to `say`): `fn` runs only while the screen it was asked on is still up. A hidden screen stays in the page
(`isConnected` stays true), so a timer that only checks `isConnected` would say the old task's line on the next screen. A flow that goes on later
(the quiz's next question, the rhythm beats in `music2.js`) checks `O.sameScr()`. `voice-stop` (#1444 lines) fails with the file:line of any bare
`setTimeout` that speaks. The audio log (`au` and `voice` events) says the line's kind (`lk`: lead, q, word, choice, coach, help, now; `O.sayAs(kind, fn)`)
and the mission that asked for it (`am`; `m` is the mission on screen), and a line that is not spoken is an event too: `drop` (why old / full / hush / left) or `cut`.
Only the queue (`sayOne`) starts a voice; `voice-stats` (#397 lines, `voicescan.js` `bypass`) fails on any other call.
For each sentence the queue picks ONE voice, in this order:

| order | voice | when | where |
|---|---|---|---|
| 1 | Google voice (he-IL-Chirp3-HD-Kore 0.9; English en-US-Chirp3-HD-Despina 0.85, slow 0.7) | on the family website, after `/api/tts/status` answered ok | `index.html:1688` `googleSay` |
| 2 | Claude artifact voice (`window.claude.use('tts')`) | inside the Claude artifact | `index.html:1748` (in `say`), setup `index.html:1573-1578` (`TTS`, `useClaude`) |
| 3 | browser voice (`speechSynthesis`) | the one fallback (owner, answer 3: only when the whole session is offline; on the family site, online, Google is tried even when the status check failed, #404) | `index.html:1640` `browserSay` |

- `sayNext()` — waits for the status check (`GV.pending`); `sayOne()` rechecks the status in the background, then picks the voice.
- `index.html:2609-2610` — `say`, `hush` and `sayNow` are given to every pack file as `O.say` / `O.hush` / `O.sayNow`.

### Google voice details (`googleSay`, `index.html:1688`)
- `new Audio('/api/tts?t=…&v=…&r=…&k=<ver>')` (`index.html:1698`), one part at a time: texts over 400 chars are cut by
  `ttsParts` (`index.html:1668`, #401); the next part starts on `onended`.
- On a failure (`timeout` after `GV.ms` = 8 s, `audio-error`, `no-audio`): one retry (`blocked` = autoplay refused: no retry).
  Then (#404, audit 9/11): offline (`navigator.onLine === false`) -> `browserSay`; online -> `vmMark`: the text on the screen
  lights up (`.vmiss`) with a 🔊 (`.vmissb`) that tries again; text on a button or not on the screen -> the top-bar 🔊
  (`#btnSay`) lights up and retries that line. `hush()` turns the lights off (`vmClear`). Test: `voice-stats` (#404 lines).
- `/api/tts/status` check: `index.html:1656` (`GV.check`, 3 tries at start, again after 20 s when it failed).

### Claude voice (artifact)
- `TTS.ns.speak(...)` in `say` (`index.html:1748`); on an error other than not-granted / unavailable / stopped it falls back to `browserSay`.

### Browser voice (`browserSay`, `index.html:1640`) — the ONLY place allowed to start `speechSynthesis`
- `new SpeechSynthesisUtterance` + `speechSynthesis.speak(u)`; every use is counted with its reason (`voiceLog`, #36).
- Voice choice for it: `pickVoice` (`index.html:1570`, reads `speechSynthesis.getVoices()`), started at `index.html:1571`.
- Guard: `index.html:1753` wraps `speechSynthesis.speak` and logs any call that did not come from `browserSay` as `direct-call`.

## 2. What triggers speech

- Auto-read: `index.html:1764-1769` — when a screen sets `sayNow`, it is read once after 300 ms (`hush()` then `say(sayNow)`).
- The 🔊 button: `index.html:1859` (`#btnSay`), the bubble `index.html:2328`, story panels `index.html:1896` (`#dSay`).
- Core screens set `sayNow`: `index.html:1566, 1896, 1902, 1939, 1984, 2130, 2141, 2209, 2229, 2233, 2329, 2352, 2546, 2578, 2596, 2605`.
- Pack files call `O.say(...)` / `say(...)` or set `O.sayNow` (lines that speak, set `sayNow` or check the voice):

| file | lines |
|---|---|
| `again.js` | 23 |
| `arcade.js` | 22, 31 |
| `bag.js` | 30 (the bag: item name and effect line, #664; all through `say` via `O.say`) |
| `moments.js` | 66, 81, 84-88 (the daily surprise line, the riddle and its answer, #680 / #1011; all through `say` via `O.say`) |
| `bridge.js` | 43, 44, 49, 56 (the broken bridges, #998) |
| `backgammon.js` | 82 (`say`: sets `O.sayNow` for each tutorial / game / feedback sentence, #2393, #6135), called at 131, 136, 137, 152, 158, 162 |
| `build.js` | 10, 83, 95, 100, 102, 107, 113, 130 (building world #64: block and area names, cards, hints; all through `say` via `O.say`) |
| `checkers.js` | 64 (`say`: sets `O.sayNow` for each tutorial / game sentence, #2392), called at 71 |
| `chess.js` | 95, 111, 115, 181, 258 |
| `english2.js` | 339, 340 (reads `speechSynthesis.speaking` / `__gv.audio`, never speaks), 416, 428, 457 |
| `explore2.js` | 185, 189, 206, 209, 220, 438, 487 |
| `four.js` | 84 (`say`: sets `O.sayNow` for each tutorial / game sentence, #3395) |
| `friend.js` | 48, 59, 65, 67, 68, 71, 86, 138 |
| `gaps.js` | 46, 86, 90, 92, 114, 149, 255, 261 |
| `trio.js` | 64 (`say`: every trio line, `O.say(T.spk(t),'he',0,voice)` in the speaker's own voice, #1558; silent while a lock, the tour or a question is on top), called at 80, 84, 98, 99, 101 |
| `garden.js` | 46 (tap an item in the ship's garden: its name, #1009; through `SHIP.talk` or `O.say`) |
| `health.js` | 106, 124, 132, 142 (parent message spoken from `/api/tts` on demand, #353), 151, 154, 159, 184 |
| `help.js` | 43, 414, 433, 457, 458, 469, 474, 477, 510 |
| `jump.js` | the rule line and fall / gold lines (#669) |
| `invent.js` | the rule line, the one-more-part line and each part's silly word (#1020) |
| `trip.js` | each weekly place's intro line, its 3 facts, and its 3 game questions with their answers (#1021) |
| `learn.js` | 472, 541 |
| `lessoncard.js` | 29, 33 |
| `music2.js` | 109, 120, 138, 156 |
| `pday.js` | 100 |
| `pizza.js` | 55, 56, 61, 69 (the pizza party, #999) |
| `arrays.js` | 65, 70 (rows and groups: the sum read aloud, the feedback line, #3184) |
| `fractions.js` | 60, 62 (the fraction read aloud, the feedback line, #3185) |
| `place.js` | 65, 70 (tens and ones blocks: the sum read aloud, the feedback line, #3183) |
| `read-bank2.js` | 904, 946, 957, 960, 964, 988-990, 1016-1023, 1035-1037 |
| `reading.js` | 36 (watches `speechSynthesis.speak` for word boundaries, never speaks), 40, 60, 66 |
| `ship.js` | 72 |
| `shop.js` | 47, 48, 52, 60 (the harbor shop, #682) |
| `talents.js` | 103, 141, 144, 155, 222, 226, 233, 320-338, 366, 373, 377, 412, 433, 438, 468, 478, 489, 497, 527, 554, 573, 600, 631, 655, 663, 666, 676, 690, 714, 719, 758, 774, 793, 824, 832, 853, 900, 929, 932, 947, 982, 996, 1163, 1172, 1188, 1198, 1199, 1208, 1219, 1394, 1403, 1437, 1442, 1477, 1495, 1512 |
| `think.js` | 295, 337, 340, 360 |
| `topic.js` | 8, 38, 52, 55, 56 |

## 3. Stopping the voice

- `hush()`: empties the speech queue, `speechSynthesis.cancel()`, pause the Google `Audio`, `TTS.ns.stop()`.
- Called on every screen change (`setScreen` `index.html:1850`), back (`index.html:1862`, `1870`), pause (`index.html:1334`),
  overlay buttons (`index.html:1877`, `1879`), next story panel (`index.html:1897`), level/lesson start (`index.html:2296, 2299, 2306`).

## 4. Audio files and fetches around the voice

- `cf/public/sw.js` (website service worker): `/api/tts/status` network first (`cf/public/sw.js:58`), `/api/tts?…` audio
  from the saved copy first (`cf/public/sw.js:59`), prefetch of the sentence list `/api/tts/list` (`cf/public/sw.js:74`),
  status saved at install (`cf/public/sw.js:15`). This is how the Google voice keeps working offline.
- Voice stats: `voiceLog` / `voiceFlush` `index.html:1628-1631` send counts to `/api/tts/stats` (no audio).
- Server (Cloudflare worker, built by `cf/tools/make_worker.py`): `tts()` `cf/tools/make_worker.py:284`, Google synth
  `cf/tools/make_worker.py:467`; the parent listen page plays `/api/tts?…` and `/api/tts/try` (`cf/tools/make_worker.py:32-33`).
- Build-time tools (not in the game): `cf/tools/pregen.js` (records every sentence in advance), `cf/tools/blindtest.js` (the blind listening test that chooses the voice, #5759),
  `cf/tools/voicecheck.js`
  (pronunciation check; `--local`, #5761, once a day in `voice-local.yml`: a local open model hears every clip and `cf/tools/voicelocal.js` compares it with the
  author's nikud; it acts only after it passed against the parent's marks (#6016: its limit is chosen on one half of the marks and checked on the other);
  not caught: an extra word of one sound, and an extra short word that melts into its neighbour), `cf/tools/voicemissing.js` (missing-recording report).

## 5. Not speech

- Sound effects and music: Web Audio (`AudioContext`) `index.html:1494` (`audio()`), `index.html:1559` (`renderAudio`); Six feedback sounds (`sfx.ok`, `no`, `pop`, `yes`, `star`, `win`) are files in `cf/public/sfx/` on the website, with the tones as the fallback (#5766). Music and background: three loops and seven background sounds in the same folder; the parent can pick the quieter generated music instead, which is also the fallback (#5767).
  `duck()` `index.html:1558` lowers the music while a voice speaks.
