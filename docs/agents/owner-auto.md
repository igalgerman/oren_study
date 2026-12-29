# Owner questions to almost zero (#4594)
Code: `tools/runner/owner_auto.py`; test: `tools/runner/test_owner_auto.py`. Nothing here is on until the owner approves THIS class list (`owner_q.py gate '#4594' --yes` OPEN, then `owner_auto.py approve`, or his script of #5487, see `owner-asks.md`); a changed list needs his word again (digest).

## Class list (the owner approves it)
A card whose recommendation goes ahead WITHOUT a question, when it is in one class AND has a recommendation AND the review is PASS by an Opus approver AND CI is green AND the head is unchanged since the review:
- `design`: a reversible kid-facing design choice with a recommended option (CLAUDE.md "Owner load").
- `tuning`: lanes, `max_core`, governor numbers inside the config bounds.
- `groom`: groomer close / merge / re-prioritise proposals (closing an issue is reversible).

## Always asked (exclusion list)
The code's list today. By CLAUDE.md 'Self-managed' only money, logins / keys / secrets, privacy, irreversible deletes and settings / permissions are asked; the other entries are the agents', and the code follows in #5487. Merges are settled (#5299): only the fixed list of `owner-only-areas.md` makes a merge card.
settings and permissions, CLAUDE.md / FLOW.md / HOWTO.md, secrets / keys / logins, money or paid limits, irreversible deletes, force pushes, stable release, hardware, external sends, the kid's privacy, merge OK of a merge-system PR. Checked on the card text, its keep kind and its file paths; a match always wins over a class.

## Digest and metric
Every applied item is one line in the ONE daily digest: what, why, how to undo (`owner_auto.py digest`). The same digest shows `questions asked today` (target: under 3; `OVER TARGET` when 3 or more). The digest is not sent anywhere (#5270: no report to Slack); read it with that command.


## No daily round (owner, 27 Dec; replaces #4597)
A card is posted at once and his phone rings once (`conPushNew` in `tools/console/console_part.js`); a new step he can act on rings through `owner_todo.tick`. Nothing is held for an hour of the day. A card the older code still holds leaves in the next `flush_pending`. The queue keeps 500 entries, so a burst never drops a card. `owner_auto.mark_forwarded` runs only after the post worked. 09:00 is only the reminder of what is still open.
Wired (#4598): `owner_q.post(..., auto={cls, evidence, paths, apply, undo})` calls `decide()`; on apply it runs the recommended answer, calls `log_applied()` (the card is not posted) and the item shows in the daily digest. No `auto` or list not approved = asked as today.

## The caller (#4601)
`owner_auto.process(cards, apply)` is the caller: per card `{key, title, text, keep, cls, reco, paths, pr, head, undo}` it gathers the evidence (`gather_evidence`: review PASS by an Opus run in the review log, strict, PASS-NOTES is not PASS; CI green; the live head still the reviewed head on an OPEN PR; a reader that fails = incomplete), calls `decide()`, and only on `apply=True` AND an `undo` text on the card calls `apply(card)` and then `log_applied(what, why, undo)`, so the item shows in the digest. Anything else (incomplete evidence, a KEEP class or excluded card, no undo, a failed apply, list not approved) is returned as `asked` and stays a question. A card already applied is skipped. The `apply` step (answering the card with its recommendation) is a callback of the caller.
State is private (`<data folder>/owner_auto/`), never GitHub.
