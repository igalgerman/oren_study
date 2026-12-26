# Owner questions to almost zero (#4594)
Code: `tools/runner/owner_auto.py`; test: `tools/runner/test_owner_auto.py`. Nothing here is on until the owner approves THIS class list (`owner_q.py gate '#4594' --yes` OPEN, then `owner_auto.py approve`, or his script of #5487, see `owner-asks.md`); a changed list needs his word again (digest).

## Class list (the owner approves it)
A card whose recommendation goes ahead WITHOUT a question, when it is in one class AND has a recommendation AND the review is PASS by an Opus approver AND CI is green AND the head is unchanged since the review:
- `design`: a reversible kid-facing design choice with a recommended option (CLAUDE.md "Owner load").
- `tuning`: lanes, `max_core`, governor numbers inside the config bounds.
- `groom`: groomer close / merge / re-prioritise proposals (closing an issue is reversible).

## Always asked (exclusion list)
The code's list today. By CLAUDE.md 'Self-managed' only money, logins / keys / secrets, privacy, irreversible deletes and settings / permissions are asked; the other entries are the agents', and the code follows in #5487.
settings and permissions, CLAUDE.md / FLOW.md / HOWTO.md, secrets / keys / logins, money or paid limits, irreversible deletes, force pushes, stable release, hardware, external sends, the kid's privacy, merge OK of a merge-system PR. Checked on the card text, its keep kind and its file paths; a match always wins over a class.

## Digest and metric
Every applied item is one line in the ONE daily digest: what, why, how to undo (`owner_auto.py digest`). The same digest shows `questions asked today` (target: under 3; `OVER TARGET` when 3 or more). The digest is not sent anywhere (#5270: no report to Slack); read it with that command.


## One round a day (wired, #4597)
`release`, `open_round`, `mark_forwarded`, `already_forwarded` and the round CLI in `owner_auto.py` are wired into `owner_q`: while the class list is approved, `post()` keeps a new card in `pending` (marked `held_until_round` + `held_at`, returns the falsy `Held`) and `flush_pending` releases all held cards of all console repos once a day from the round hour (one `open_round` call). A held card is never dropped by the 50-entry cap; WAITS-NO-CARD counts a held card as a card until its round hour has passed (`round_held`, #5953); still not posted then = the alarm; if the approval is withdrawn the marks are cleared and the cards post as before. `owner_auto.mark_forwarded` runs only after the post worked.
Wired (#4598): `owner_q.post(..., auto={cls, evidence, paths, apply, undo})` calls `decide()`; on apply it runs the recommended answer, calls `log_applied()` (the card is not posted) and the item shows in the daily digest. No `auto` or list not approved = asked as today.

## The caller (#4601)
`owner_auto.process(cards, apply)` is the caller: per card `{key, title, text, keep, cls, reco, paths, pr, head, undo}` it gathers the evidence (`gather_evidence`: review PASS by an Opus run in the review log, strict, PASS-NOTES is not PASS; CI green; the live head still the reviewed head on an OPEN PR; a reader that fails = incomplete), calls `decide()`, and only on `apply=True` AND an `undo` text on the card calls `apply(card)` and then `log_applied(what, why, undo)`, so the item shows in the digest. Anything else (incomplete evidence, a KEEP class or excluded card, no undo, a failed apply, list not approved) is returned as `asked` and stays a question for the round. A card already applied is skipped. The `apply` step (answering the card with its recommendation) is a callback of the caller.
State is private (`<data folder>/owner_auto/`), never GitHub.
