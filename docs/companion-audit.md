# Companion audit (#2239)

Companion = FRIEND (`oren2/friend.js`), help = HELP (`oren2/help.js`). From source (grep of FRIEND / HELP calls per file), not a live walk.
Moments: start / stuck (repeated wrong) / return after a break / help on demand.

| Screen or activity type | start | stuck | return | help | File that decides it |
|---|---|---|---|---|---|
| Question activities (`quiz()`, math) | present | present: 1st miss short, 2nd miss a different hint, then silent (#2239) | present: "welcome back" after 30 min, before a question only | present, tap | `talents.js` quiz, `core.html` math, `friend.js` |
| Chess | missing (coach lines only) | coach lines | missing | present | `chess.js` |
| think, music2, explore2, english2 | via shared quiz path (not confirmed per screen) | via quiz path | via quiz path | present | `think.js`, `music2.js`, `explore2.js`, `english2.js` |
| Arcade games: arcade, airhockey, chase, jump, pinball, runner | left out (countdown and game sounds start it) | left out (free play) | present: welcome-back once after a 30 min break (#2384) | left out (no wrong answers) | `friend.js` FR.cue, `wire.js` |
| Stories (`story-*`) and building blocks (`blk-*`) | start: the story's own opening line (#386); blocks left out | left out | present (#2384) | left out | `friend.js` FR.cue, `wire.js` |
| pizza, shop, reading | via the question path (they use question rows) | via quiz path | via the question row (#408) | present | `pizza.js`, `shop.js`, `reading.js` |
| garden, ship, invent | left out: they open no mission event, free creative play | left out | left out | left out | the same-named files |
| Home / map | missing | n/a | missing | n/a | `core.html` |

## Decision (Simplicity first)
Only the stuck moment on question activities is built in #2239. The gaps above for arcade, building and story screens
are not filled: a cue there would be a new feature on screens where the kid plays freely; filing them as follow-ups needs an owner-visible choice.

## #2384 decision
One cue only: the existing welcome-back line, once, on the first arcade, story or building-block screen opened after a 30 min break. It waits until the narrator is quiet (up to 9 s), shares the break clock with question rows (never twice), and is in the pregen list. Start, stuck and help cues stay out: those screens are free play. Test: `oren2/tests/cue.test.js` (walks every such screen with `walk.js`).

## Follow-up
Cues for the arcade, building and story screens: #2384. Tests for the moments that exist on question activities: `oren2/tests/friend.test.js` (#2239).
