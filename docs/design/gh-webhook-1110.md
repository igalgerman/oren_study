# GitHub webhooks through the Cloudflare receiver (#1110, epic #1103)

## Free-tier check (done first; result: covered, no paid plan)
Cloudflare free plan limits (Workers/Pages Functions: 100,000 requests/day; D1: 5M rows read/day, 100,000 rows written/day, 5 GB; both published on developers.cloudflare.com, check the pricing pages again if the plan changes):
- Webhook calls: one repo, busy day ~ a few thousand deliveries -> a few thousand requests, each 2 D1 writes (insert + trim) -> well under 100k writes.
- PC reads: one `GET /api/gh-events` a minute = 1,440 requests/day, a few D1 reads each.
- The site already runs on the free plan (D1 `oren-game`, KV). Nothing here needs a paid feature.
If a day ever gets near a limit the receiver answers 503, GitHub redelivers later, and the PC falls back to polling: nothing breaks.

## How it works
- `POST /api/gh-webhook` (`tools/console/ghhook_part.js`): checks `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with the Pages secret `GH_WEBHOOK_SECRET`, constant-time compare); no secret configured -> 503, bad/missing signature -> 401, nothing stored. Stores ONE small row per delivery in D1 `gh_events` (event, repo, action, number, time; never the payload), a redelivery (same delivery id) is stored once, the table keeps the newest ~1000 rows.
- `GET /api/gh-events?since=<id>`: the console read key (`x-console-key`, same as the owner console) returns newer rows.
- PC (`tools/runner/ghwebhook.py`, called inside `watchdog.ghcache_tick`): pulls new rows from our own site (not GitHub). The feed is "live" only while the last pull worked and an event came within 24 h. Live: the GitHub cache refresh runs when an event arrived, else at most every 120 s (the cache is unusable after 180 s). Not live: the old once-a-minute poll. So polling stays the fallback and a broken webhook costs nothing.

## Owner steps (once; one item in the owner to-do list)
1. Pages secret `GH_WEBHOOK_SECRET` (a long random string) in project `sw-factory` (the console's own site, #3730).
2. Repo webhook on igalgerman/oren_study: URL `https://sw-factory.pages.dev/api/gh-webhook`, content type `application/json`, the same secret, events: issues, pull requests, issue comments, check suites, pushes.
Until both are done the receiver answers 503 / no events arrive and nothing changes.
