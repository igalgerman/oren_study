# Seen in play (#3390)

Kid-facing game changes that still need a check in real play. Every line is a neutral question about the game ("does X work as intended?"). Nothing here is play data: no number, no answer, no word of the kid, no minutes (CI: `tools/test_no_playdata_to_github.py`, `tools/test_seen_in_play.py`).

A question that describes how the kid plays stays in the private play-review folder (`<HOME>/play-review/`), never here and never on GitHub.

## How it is used
- Add a line when a kid-facing game issue closes: `| #n | Does X work as intended? | waiting | YYYY-MM-DD |` (the date is the day it closed).
- Status is one of: `waiting`, `seen fine`, `follow-up filed #n`.
- The play review (`.claude/skills/play-review`) answers every `waiting` line in its private report, sets the status here, and files each "not fine" as an issue that states only a conclusion about the game.
- When real play is back after two or more days without it, the presence check (`tools/game_health_presence.py`, run by the game-health tick) sends the orchestrator ONE note per episode: run the play review with this list.
- Lines waiting more than 7 days with no real play add one line to the weekly owner round ("N changes still unseen in play").

## List
| Issue | Check | Status | Since |
|---|---|---|---|
| #2840 | Does the timed pause start and resume by itself on the kid's device as intended? | waiting | 2026-12-08 |
| #3128 | Does the small step before the chess rook mate work as intended? | waiting | 2026-12-09 |
| #3127 | Does a day-path step left right away count as "not now" as intended? | waiting | 2026-12-10 |
| #3179 | Do the few suggested topics per subject show in the ordinary flow as intended? | waiting | 2026-12-10 |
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
