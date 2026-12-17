# Owner questions to almost zero (#4594)
Code: `tools/runner/owner_auto.py`; test: `tools/runner/test_owner_auto.py`. Nothing here is on until the owner approves THIS class list (`owner_q.py gate #4594` OPEN, then `owner_auto.py approve`); a changed list needs his word again (digest).

## Class list (the owner approves it)
A card whose recommendation goes ahead WITHOUT a question, when it is in one class AND has a recommendation AND the review is PASS by an Opus approver AND CI is green AND the head is unchanged since the review:
- `design`: a reversible kid-facing design choice with a recommended option (CLAUDE.md "Owner load").
- `tuning`: lanes, `max_core`, governor numbers inside the config bounds.
- `groom`: groomer close / merge / re-prioritise proposals (closing an issue is reversible).

## Always asked (exclusion list)
settings and permissions, CLAUDE.md / FLOW.md / HOWTO.md, secrets / keys / logins, money or paid limits, irreversible deletes, force pushes, stable release, hardware, external sends, the kid's privacy, merge OK of a merge-system PR. Checked on the card text, its keep kind and its file paths; a match always wins over a class.

## Digest and metric
Every applied item is one line in the ONE daily digest: what, why, how to undo (`owner_auto.py digest`). The same digest shows `questions asked today` (target: under 3; `OVER TARGET` when 3 or more).

## One round a day
Questions that remain go out in ONE round at 09:00 Israel time. `owner_q.flush_pending` opens the round (`owner_auto.open_round` -> `release`) with every held card of all projects; only those keys may leave that day. `owner_q.post` HOLDS a card the guard refuses (before 09:00, or new after the round): it stays in `pending`, never dropped. A card is marked forwarded (`mark_forwarded`) only after its post worked, so a failed post retries in the same round; a forwarded card is never forwarded again.
Not wired yet: `decide()` and `log_applied()` (the auto-apply itself, so the digest is empty for now): follow-up issue #4601.
State is private (`<data folder>/owner_auto/`), never GitHub.
