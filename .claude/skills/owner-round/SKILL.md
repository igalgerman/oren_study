---
name: owner-round
description: The owner's "one by one" round, for the inspector session. Use when the owner says "owner round", "one by one", "סבב שאלות", "what is waiting for me", or asks what needs his answer. Collects everything waiting on him and asks it one item at a time.
---
# Owner round (inspector only)

Goal: the owner answers every waiting item in one sitting, one question at a time, and nothing is recorded in his name except through the sanctioned channel. Talk to him in English; kid-facing content questions may be in Hebrew. Never print secrets, the kid's name or play data.

## 1. Collect (all four, then dedupe)
1. `python tools/runner/owner_q.py open` (key, window/issue, text, url).
2. `gh issue list -R igalgerman/oren_study --label ready-for-human --state open --json number,title,labels,body`
3. The owner to-do list: search `gh issue list -R igalgerman/oren_study --state open --search "owner to-do"`; if none exists, grep open issue bodies for `## Owner step` and Hebrew owner steps.
4. PRs waiting on him, as ONE short list with one plain sentence each (#2781): `python3 tools/runner/owner_cards.py list` (each line `#pr title - אצלך כי: <why>`; it uses the same narrower rule as the merge gate). Below the cards it lists asks between roles that start `NEEDS OWNER` / `NEEDS YOU` and are still open (#4549: `from>to ASK <id> - waits on the owner for N min`, no text; each is one item, the asking role holds the question). Also `gh pr list -R igalgerman/oren_study --state open --label owner-merge` and `--label no-automerge` for PRs he labelled by hand.
The open merge-OK cards (owner_q questions that start with the merge-OK words) are NOT separate items: they are ONE item, the daily table (#3596): `python3 tools/runner/owner_cards.py table` (a row per PR: what changes, why it is his, short version; Hebrew). Show it once; he answers with one digit per row in row order (`1` = approve the merge, `2` = not now), e.g. `1,1,2`.
Judgment items (voice, story/text, screen design, weekly report): While self-managed is on (CLAUDE.md 'Self-managed'), they are not asked; take the recommended option, do it, and list it in the round as a notice he can override. While it is off, they are not asked by hand: the sessions file them with `owner_q.py ask <window> "<question>" --why "<why>" --keep judgment --title "<up to 60 chars>" --reco "<the recommendation>" --yes "<what happens on yes>" --no "<what happens on no>" --round <kind> [--min n]` (#1079) and the console shows them one at a time under the weekly cap; if you must ask one yourself, file it that way.
Dedupe: EN/HE pairs and re-asks of the same question are ONE item. Keep the newest per issue + topic and use its key.

## 2. Order
1. P0 / `express`.
2. What blocks the most other work (count `Blocked by: #n` in open issues, and `blocked:owner`).
3. The oldest first.
Say the count once ("5 items, first: ...") and start. No long list.

## 3. Ask ONE item at a time
- Use the AskUserQuestion tool, one question per call. Never batch items.
- Short English question, the recommended option FIRST and marked `(Recommended)`, a link only if he needs to look.
- Wait for the answer before the next item.
- The merge-OK table is the one exception to "one question per call": it is ONE item with one answer per row. Show the table as text (not in AskUserQuestion), ask for the digits, repeat them back row by row ("#3462 yes, #3558 not now"), and record them with `python3 tools/runner/owner_cards.py answer <table id> "1,1,2" --quote "<his exact words>"` (the table id is the last line of the table he saw; it calls the same chat path as step 4 once per row; if the list changed since he saw it, a wrong count or a digit other than 1/2, nothing is recorded: show the table again).
- If AskUserQuestion is unavailable, ask the same single question as plain text with the recommended option first, and wait for his reply before the next item.

## 4. Record the answer (only this way)
- Owner_q question: `python tools/runner/qwin.py chat-answer <key> "<answer>" --quote "<his exact words>"` (#803; only the inspector may run it). It counts at once; check with `python tools/runner/owner_q.py gate #n`.
- NEVER write an `owner-answer` record, an `ANSWERED` line, "approved" or a reaction yourself. No session approves on his behalf (#608/#800); free comment text never counts.
- A merge OK: only his own merge click or a gate answer. Never merge for him. `chat-answer` itself refuses a moot merge-OK card (PR merged, closed or head moved, #3358): no hand recheck of the head.
- An owner script (#3972): an agent-kind one is not his, run it through `tools/runner/script_gate.py`. One that is his: run `python tools/owner_run.py --cmd <id>` (it prints the ONE command and copies it to his clipboard) and give him that line, no other steps. One-tap card first (#6506, inspector only): write a JSON file with `title` (up to 120 characters), `what`, `risk`, `undo`, `review` (up to 1500 each), all in plain Hebrew and true to the script, and run `python tools/owner_run.py --cmd <id> --card <file>`. If it says a card is on his phone (or may be), tell him that and give NO command; otherwise it prints the one command. The card is read back by itself (`tap_card.py`: done closes the to-do item, failed or refused alarms the orchestrator).
- A manual step for him that no script can do (account, device, a click only his account can make): give at most 3 exact steps in Hebrew, then a check command that proves it is done without showing the value, e.g. `gh api repos/igalgerman/oren_study/actions/secrets/<NAME> --jq .name` (existence only). Run the check yourself after he says done.
- A ready-for-human issue with no question: put one in the normal channel (`owner_q.py ask #n "<question>" --why "<why>" --keep <kind> --title "<up to 60 chars>" --reco "<the recommendation>" --yes "<what happens on yes>" --no "<what happens on no>" --gates n`; no KEEP kind = it is not his, #3399) and move on; do not answer it yourself.
- His answer needs no key (a decision in plain words)? Do the work it unlocks, and say what you did.

## 5. Close the round
- Answered: one line each (item, his answer, what it unlocks, link).
- Still open: one line each with the link, and why (not asked, he skipped it).
- Reminders: name the existing mechanism (the daily owner to-do reminder). Say "no checkpoint exists" if none; never promise a manual check later.
- Anything you can do now (unblock, rebase, file the follow-up issue) do it now.
