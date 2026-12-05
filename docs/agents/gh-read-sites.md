# gh read sites: git or REST instead of GraphQL (#2271)

`gh pr list|view` and `gh issue list|view` are GraphQL. The runner's shared cache (`ghcache`, one GraphQL refresh a minute) already answers most of them
with no call. The reads below reach GitHub only when the cache cannot answer. Helper: `tools/runner/restread.py` (REST/git, gh-shaped answers).

| Read site | What it reads | Replace by |
|---|---|---|
| `startup.py` state: open PRs, open issues | number, title, isDraft, labels | REST `pulls` / `issues` (done: `startup._gh` -> `restread.try_gh`) |
| `startup.py` closed_checker, `three_repos.read_issue` | one issue state + labels | REST `issues/<n>` (done, same `_gh`) |
| `remote.find_pr_repo(state=merged)`, `runner` merged check (merged_since) | was lane/N merged | `git log --first-parent origin/main` subjects `(#n)` (`restread.merged_pr_numbers`, helper ready, not yet wired) |
| `remote.lane_branches`, `runner` ls-remote | pushed lane/N heads | already git (`ls-remote`); `restread.lane_heads` is the shared form |
| `watchdog` issue/pr list with number,labels,title,body,updatedAt | open issue list | cache; REST `issues` covers the list when the cache is stale (body/updatedAt need a REST field map, not yet wired) |
| `owner_q.py` question issue comments | comments + reactions | stays gh (reaction users are GraphQL-only) |
| `watchdog` PR lists with statusCheckRollup, mergeable, comments, files | merge/CI state | stays gh/cache (checks are not in REST `pulls`) |
| merge, label, comment, edit | writes | untouched |

Wired (#2271 fix round): the watchdog's open issue/PR list reads without checks go by REST (`watchdog._gh_read` -> `restread.try_gh`; REST failure or a field REST lacks
falls back to `R.gh`), and `remote.find_pr_repo(state=merged, fields=number)` skips `gh pr view` when `restread.merged_pr_known` (git log) shows the PR merged.
Counted (test_restread.py, one tick's four list reads): GraphQL calls before 4, after 1 (the statusCheckRollup list stays gh).
