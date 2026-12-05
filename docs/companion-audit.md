# Companion audit (#2239)

Companion = FRIEND (`oren2/friend.js`), help = HELP (`oren2/help.js`). From source (grep of FRIEND / HELP calls per file), not a live walk.
Moments: start / stuck (repeated wrong) / return after a break / help on demand.

| Screen or activity type | start | stuck | return | help | File that decides it |
|---|---|---|---|---|---|
| Question activities (`quiz()`, math) | present | present: 1st miss short, 2nd miss a different hint, then silent (#2239) | present: "welcome back" after 30 min, before a question only | present, tap | `talents.js` quiz, `core.html` math, `friend.js` |
| Chess | missing (coach lines only) | coach lines | missing | present | `chess.js` |
| think, music2, explore2, english2 | via shared quiz path (not confirmed per screen) | via quiz path | via quiz path | present | `think.js`, `music2.js`, `explore2.js`, `english2.js` |
| Arcade games: arcade, airhockey, chase, jump, pinball, pizza, runner | missing | missing | missing | missing | `arcade.js` and the game files |
| Building / creative / story: garden, ship, shop, build, invent, story, reading | missing | missing | missing | missing | the same-named files |
| Home / map | missing | n/a | missing | n/a | `core.html` |

## Decision (Simplicity first)
Only the stuck moment on question activities is built in #2239. The gaps above for arcade, building and story screens
are not filled: a cue there would be a new feature on screens where the kid plays freely; filing them as follow-ups needs an owner-visible choice.

## Follow-up
Cues for the arcade, building and story screens: #2384. Tests for the moments that exist on question activities: `oren2/tests/friend.test.js` (#2239).
