# orchestrator state (rolling handoff, #923)

## Now (2026-11-29 ~10:00, context over 150k: fresh session takes over from here)
- FROZEN since 08:27 (owner). Stays frozen until the owner says "resume". Start nothing outside the hand chain. Keep turns minimal.
- Hand chain (owner order, reports/executor-56.md): merged #1265, #1260, #1262, #1268, #1269. Left:
  - #1261 PR 1276 (draft): fix running since ~09:53 (review FIX: canary lost express lane), then re-review (opus), merge.
  - #1264 PR 1270 (draft, auto-merge off): fix running since ~09:50 (test_recover.py old wording), then check CI green, merge (review was PASS before the test fix; re-review only if more than the test changed).
- ~10:2x: #1276 and #1270 re-review PASS (T0), NOT merged: the permission classifier denied the merge+sync command. Do not work around; waits for the owner (approve, or run merge himself). After merges: sync, then the 3 h measurement.
- Then: 3 h frozen measurement, report, wait for "resume". AFTER resume only: #1263, #1227 (owner-merge), #896 (remove Telegram completely, owner-merge), #815 (blocked label; #791 is merged), #1255.
- Monitors die with the session: check #1261 and #1264 comments for RESULT yourself.

## How to run a hand step (while frozen; runner.py CLI refuses)
- python -c: sys.path tools/runner; import runner,remote; remote.start(n, runner.remote_worker_prompt(n,'pack',False) | remote_review_prompt(n,pr) | remote_fix_prompt(n,text,branch), r'C:\work\Oren_study\a', model=..., name='review-n' for reviews). Tester: tester.prompt(n,pr,'T1',tester.preview_url(pr)), only if review says T1+.
- Keep PRs DRAFT until merge; merge: gh pr ready <pr>, then tools/runner/merge.py <pr>, then CONFIRM state MERGED (it often only arms auto-merge).
- After EACH merge sync the checkout: git update-index --no-skip-worktree tools/runner/config.toml; git checkout HEAD -- it; git pull --ff-only; sed ai_observer_minutes back to 0; skip-worktree again; touch tools/runner/runner.py. Never stash pop.
- One line to the inspector per merge or blocker (hc send t40h).

## At resume (owner's word only)
- runner.py --unfreeze. Undo observer override: git update-index --no-skip-worktree tools/runner/config.toml; git checkout HEAD -- it (check what ai_observer period #1265 set); touch runner.py.
- Restart control sessions once. #791 closed (merged 09:24, LIVE line posted).
- Real-run checks still open: start limit (.runs/<n>/model_starts.json, #1259), freeze starts nothing (#1268), refresh while frozen (#1262).

## Decisions
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- no-automerge / owner-merge: merge.py checks the owner merge-OK; do not remove labels.
- Do not edit .runs/owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text.
