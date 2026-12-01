# Path: no finished mission before a new one (#1601)

Rules (engine `oren2/learn.js` pick/plan, random fill `stepsOfRnd` and `choose` in `talents.js`):

1. While never-played missions remain in a group, a finished one is not offered ahead of them: engine and random fill, also on a later day. Stories count one by one (an unread story before a read one). The journey step `math` is exempt (it always plays the next level).
2. A mission that was opened is in today's not-again list (`daily.q`), left early or late. A path step stays in the path, so continuing it still works.
3. "Again" on the result card is offered only where a new round draws other questions. A fixed set (a story's questions) gets no "again".
4. Intended review repeats: at most one per path (the main group's engine plan; surprise picks and the variety swap never review; the "rested yesterday" review is skipped when the engine already gave one). A review is a due mission, so it comes back with other questions where the bank has them (pooled quizzes use the item-level no-repeat).
5. Test: `tests/norepeat.test.js` (#1601 lines) walks every group's missions with a next-day state through the real planner and fails with the list of finished missions offered while unplayed ones remain.
