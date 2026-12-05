# #2291 Decision note: is a webhook endpoint worth it after the GraphQL cuts?

**Decision: no, not now. Revisit only if the new alarm fires.**

## Numbers (from the #2271 research, 5 Dec, and the fix PRs; calls per hour, not points)
| Reader | Before | After | Source |
|---|---|---|---|
| issue view | 484/h | REST + ETag (304 is free) | #2290 (test mix: 7 of 8 calls moved, 87%) |
| issue list | 284/h | REST + ETag, except `--search` lists | #2290 |
| watchdog list reads, one tick | 4 GraphQL | 1 GraphQL | #2271 (`test_restread.py`) |
| PR list | snapshot, reads from the cache | #2289 | `ghcache.py prlist` |

The live total after the cuts is NOT measured here (a cloud session has no live runner). The new logging makes it measurable:
- `python3 tools/runner/ghcache.py graphql 60` now ends with "points by caller" (the `cost` lines carry `caller=`).
- `gql_alarm` (called with the 5-minute rate-log line) fires one console + push alarm per hour when GraphQL calls in the last hour exceed 1500, naming the top caller.

## Why no webhook now
- A webhook needs a public endpoint and a secret for the signature: money/secret/login items only the owner can set up (KEEP list), plus a new always-on thing to keep running.
- The remaining GraphQL calls are the ones that must stay (`pr merge --auto`, reaction users, review threads, PR checks list) and are not what a webhook would replace without a rewrite of the cache.
- With the ETag cuts the hourly calls are expected far below the 1500/h alarm line; the 5000 points/h budget is shared, so the alarm gives early warning before it matters.

## When to reopen
The alarm fires repeatedly with the same top caller after that caller was already moved to REST/ETag. Then file an issue for a webhook-fed cache (events: issues, pull_request, check_suite) and add it to the owner to-do list.
