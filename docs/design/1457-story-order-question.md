# Reading stories: the "what happened first" question (#1457)

## What the kid sees
After a story, 2-3 questions. One of them (`seq`, in 40 of 40 stories) shows a question line and three text choices: the
event that happened first plus two later events. No picture on the choices; the "to the story" button is there like on
every question; the line is spoken like the other questions.

## Review
- **Data (answers and order): fine.** In all 40 stories the right choice is the earliest of the three events in the
  story, and the two others come later. Nothing to change in the choices.
- **Wording: not clear enough.** The question was worded three ways (by story number, #1075):
  1. "מה קרה קודם?" - before what? There is no anchor.
  2. "מה היה הדבר הראשון בסיפור?" (the first thing in the story) - wrong for 11 of its 13 stories: the right choice is
     not the story's first line (e.g. the story opens "A small fish lives in the sea" and the answer is "the fish opened
     its mouth"). A careful reader who finds no such choice is told he is wrong.
  3. "מה קרה לפני כולם?" (before everyone) - sounds like it is about people.
- **Hints: enough.** A wrong answer opens the read help of the reading-help setting; the "to the story" button is on
  every question. No new hint is needed.
- **Pictures: leave out.** Pictures for three short events would need new art per story and a new layout for one
  question type; the choices are one short sentence each. Simplicity first: not added.

## Change (reversible, no new button or option)
All three wordings now say what is compared: the three choices on the screen. The variety of #1075 stays (3 wordings):
1. אֵיזֶה מֵאֵלֶּה קָרָה קֹדֶם? (which of these happened first?)
2. מָה מִכָּל אֵלֶּה קָרָה רִאשׁוֹן? (what of all these happened first?)
3. מִבֵּין שְׁלוֹשֶׁת אֵלֶּה, מָה קָרָה קֹדֶם? (of these three, what happened first?)

Same voice as the other questions (`T.spk`, in the voice list `speakList`); after deploy run
`node oren2/cf/tools/pregen.js` and `voicecheck.js` so the 3 new sentences exist as audio.

## Tests
`oren2/tests/reading.test.js` (#1457): every wording points at "these" and none says first-in-the-story or
before-everyone; each is in the voice list; plain twins stay aligned (#1075 check).
