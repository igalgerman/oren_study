# Seen in play (#3390)

Kid-facing game changes that still need a check in real play. Every line is a neutral question about the game ("does X work as intended?"). Nothing here is play data: no number, no answer, no word of the kid, no minutes (CI: `tools/test_no_playdata_to_github.py`, `tools/test_seen_in_play.py`).

A question that describes how the kid plays stays in the private play-review folder (`<HOME>/play-review/`), never here and never on GitHub.

## How it is used
- Add a line when a kid-facing game issue closes: `| #n | Does X work as intended? | waiting | YYYY-MM-DD |` (the date is the day it closed).
- Status is one of: `waiting`, `seen fine`, `follow-up filed #n`.
- The play review (`.claude/skills/play-review`) answers every `waiting` line in its private report, sets the status here, and files each "not fine" as an issue that states only a conclusion about the game.
- When real play is back after two or more WHOLE days without it (decided on the real days, so a PC that was off all that time still notes; one empty day never does), the presence check (`tools/game_health_presence.py`, run by the game-health tick) sends the orchestrator ONE note per episode: run the play review with this list.
- Lines waiting more than 7 days with no real play add one line to the weekly owner round ("N changes still unseen in play").

## List
| Issue | Check | Status | Since |
|---|---|---|---|
| #2840 | Does the timed pause start and resume by itself on the kid's device as intended? | waiting | 2026-12-08 |
| #3128 | Does the small step before the chess rook mate work as intended? | waiting | 2026-12-09 |
| #3127 | Does a day-path step left right away count as "not now" as intended? | seen fine | 2026-12-10 |
| #3179 | Do the few suggested topics per subject show in the ordinary flow as intended? | follow-up filed #4061 | 2026-12-10 |
| #3180 | Do Back, Not now and help leave the topic ranking unchanged as intended? | waiting | 2026-12-10 |
| #3181 | Does continue or change topic keep progress after a refresh and the next day as intended? | waiting | 2026-12-10 |
| #3183 | Does the hands-on add and subtract quest work as intended? | waiting | 2026-12-09 |
| #3184 | Do the multiply and divide quests (arrays and sharing) work as intended? | waiting | 2026-12-10 |
| #3185 | Do the fraction quests (circles, bars, number line, equivalence) work as intended? | waiting | 2026-12-10 |
| #3186 | Does the Hebrew reading ladder work as intended? | waiting | 2026-12-09 |
| #3189 | Are the two uses of the quest reward shown, with undo, as intended? | waiting | 2026-12-09 |
| #3190 | Does the reward feed the next adventure or hub progress as intended? | waiting | 2026-12-10 |
| #3191 | Does the story map with remembered introductions work as intended? | waiting | 2026-12-09 |
| #3192 | Does fresh material rotate, with replay only by choice and a clear ending, as intended? | waiting | 2026-12-09 |
| #3194 | Does the fraction bridge unlock its area as intended? | waiting | 2026-12-10 |
| #3195 | Does the short chess rescue with optional hints work as intended? | waiting | 2026-12-10 |
| #3196 | Does the rhythm instrument play the created rhythm as intended? | waiting | 2026-12-09 |
| #3197 | Does the reading detective solve sentence clues as intended? | waiting | 2026-12-10 |
| #425 | Does tapping the English speaker again read the word slowly as intended? | waiting | 2026-11-26 |
| #622 | Does the spoken help on a picture choice name the picture as intended? | waiting | 2026-11-27 |
| #1011 | Does the riddle of the day speak and reveal its solution in the evening as intended? | waiting | 2026-12-04 |
| #1012 | Does the friend's mood follow the time of day and finished missions as intended? | waiting | 2026-12-04 |
| #1013 | Does the friend offer to try together after repeated misses as intended? | follow-up filed #4062 | 2026-12-04 |
| #1014 | Do buttons and shapes react to a touch as intended? | waiting | 2026-12-04 |
| #1015 | Do short transitions between screens look right as intended? | waiting | 2026-12-04 |
| #1017 | Does the small new dot show only on something not yet tried as intended? | waiting | 2026-12-04 |
| #407 | Does the friend remember the earlier days at the start and at the end as intended? | waiting | 2026-12-04 |
| #680 | Does the small daily surprise on the home screen work as intended? | follow-up filed #3915 | 2026-12-04 |
| #685 | Does the Ask Dad or Mom mission away from the screen work as intended? | waiting | 2026-12-04 |
| #1023 | Does the weekly goal with a small path work as intended? | waiting | 2026-12-04 |
| #1024 | Does the living sticker album give one original sticker at the end of a day as intended? | waiting | 2026-12-04 |
| #1004 | Does the kingdom screen show one clear choice at a time as intended? | waiting | 2026-12-05 |
| #1005 | Does the parent button stay off the child's home screen as intended? | seen fine | 2026-12-05 |
| #1018 | Does the big carry-on button on home lead back to where play stopped as intended? | waiting | 2026-12-05 |
| #1019 | Does the friend's daily question with two choices work as intended? | seen fine | 2026-12-05 |
| #678 | Do the two next missions with big spoken pictures work as intended? | waiting | 2026-12-05 |
| #1077 | Is choosing an activity clearer from the home start as intended? | waiting | 2026-12-05 |
| #1078 | Is the ear training task clear and easy enough as intended? | waiting | 2026-12-05 |
| #2214 | Are fresh challenges offered instead of finished or easy ones as intended? | waiting | 2026-12-05 |
| #2215 | Does the mixer story advance without repeating its intro as intended? | waiting | 2026-12-05 |
| #2170 | Does the talents screen show one obvious way back as intended? | seen fine | 2026-12-05 |
| #2172 | Is a spoken sentence kept whole across a tap or a screen change as intended? | waiting | 2026-12-05 |
| #2243 | Do the draw and compose screens show their show button as intended? | waiting | 2026-12-05 |
| #2239 | Does a wrong choice give a new hint and then stay quiet as intended? | follow-up filed #4062 | 2026-12-05 |
| #2256 | Does the daily path offer two real choices and advance one step as intended? | waiting | 2026-12-05 |
| #2262 | Does the story intro match the chosen mission as intended? | seen fine | 2026-12-05 |
| #2352 | Do replay, read-aloud and reading stay available without duplicate feedback as intended? | waiting | 2026-12-05 |
| #2171 | Is a goal easy to reach in the first air hockey level as intended? | waiting | 2026-12-05 |
| #2263 | Does the optional visual bridge into three-digit place value work as intended? | waiting | 2026-12-05 |
| #2350 | Does tracing feedback for missing coverage and strokes outside the line work as intended? | waiting | 2026-12-05 |
| #2351 | Do the note-duration and ear-training routes play the sound before the choice as intended? | waiting | 2026-12-05 |
| #2372 | Does the rewards screen show a clear entry to the build and an undoable first block as intended? | waiting | 2026-12-05 |
| #2381 | Does the is-my-piece-safe chess loop work as intended? | waiting | 2026-12-05 |
| #2387 | Do exact resume, the short choice, the one-tap return and the end card work as intended? | waiting | 2026-12-05 |
| #2388 | Do the transfer exercise, the near-hundred number line and the multi-method puzzle work as intended? | waiting | 2026-12-05 |
| #2389 | Do the mixed-nikud review and the story why-question with a jump back work as intended? | waiting | 2026-12-05 |
| #2392 | Does the guided checkers capture tutorial lead to a small board as intended? | waiting | 2026-12-05 |
| #2382 | Do the small chess practice positions and the resume of a game in progress work as intended? | waiting | 2026-12-06 |
| #2390 | Do the compare-boards and replay-a-position activities and the guided tutorials work as intended? | waiting | 2026-12-06 |
| #2391 | Does arcade practice with listen-and-repeat music work as intended? | waiting | 2026-12-06 |
| #2462 | Does the short step before the queen mate and the stalemate lesson work as intended? | waiting | 2026-12-06 |
| #2463 | Does the chess map move on after a few honest tries as intended? | waiting | 2026-12-06 |
| #2464 | Does chess help teach before it solves as intended? | waiting | 2026-12-06 |
| #2465 | Does the discovered-attack lesson start with a visible arrow as intended? | waiting | 2026-12-06 |
| #2466 | Is the start of a chess game against the friend clear as intended? | waiting | 2026-12-06 |
| #2384 | Do the friend's cues on arcade, building and story screens work as intended? | waiting | 2026-12-07 |
| #2393 | Does the guided backgammon move allocation lead to a short play as intended? | waiting | 2026-12-07 |
| #2686 | Is chess play easier or shorter as intended? | waiting | 2026-12-07 |
| #3391 | Does every screen fit a short desktop window, with full screen from the start tap, as intended? | waiting | 2026-12-11 |
| #3392 | Do the existing puzzles open from the thinking games hub and lead back to it as intended? | waiting | 2026-12-12 |
| #3393 | Does trying a math world boss early open the next world on a pass as intended? | waiting | 2026-12-11 |
| #3394 | Do the reading and number drills move up in level as intended? | waiting | 2026-12-12 |
| #3395 | Does the four in a row game work against the friend and for two players as intended? | waiting | 2026-12-12 |
| #3396 | Does a story step on the day path open the story shelf with unread stories first as intended? | waiting | 2026-12-13 |
