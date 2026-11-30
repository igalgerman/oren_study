# inspector state (rolling handoff, #923)
Neutral public text only: issue and PR numbers, short decisions, no copies of issue text, no play data, no names. Private notes go to `~/.oren/roles/<role>-private.md`. At most 80 lines.

## 30 Nov ~06:25 Israel (read this first)
- Runner NOT frozen (unfrozen 06:04). Lanes override 1 until weekly reset (Sat 5 Dec 17:00). week_watch.py still freezes at 37% (51% from Tue 05:30) until #1337 is built.
- #1337 owner yes: pace target, no automatic hard freeze (comment + body done).
- Inbox freeze lifted, intake running. #1300 closed.
- #1233 factory board: owner rejected the look (30 Nov 06:21). Express restyle to Calm rows (Opus); executor TASK 78 writes spec + before-screenshot differences; after build: side-by-side, then owner confirms. No automatic trigger for that comparison. #1327 folded in. Owner may say "remove" (sh tools/herdr/factory-board/install.sh remove) or "page" (private side-by-side page).
- ASKED OWNER, awaiting answer: merge OK for PR #1235 (#815, review PASS-NOTES 06:19; Tier R). No owner question was open in #205 at 06:23; if yes, have the orchestrator open the gate, then chat-answer with exact words.
- Observer: owner's claude.ai task every 3 h UTC :06; if owner says "check", read comments on #528.
- Repo move estimate told: switch Tue 1 Dec at the earliest, done Wed 2 Dec; may slip.

## Owner style
- English, short, Israel time (UTC+2; from `date -u`), plan table with status, issue numbers in plain words.
- Prefers automatic over manual. No timers unless asked; none open now.
