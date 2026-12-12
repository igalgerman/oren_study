# Sign in with Google on the console (#3732)

Only the owner's Google account signs in; no key lives in the browser any more.

| What | Where |
|---|---|
| Flow (start, callback, token check, sessions, sign-out, rate limit) | `tools/console/console_part.js`, section "#3732 sign in with Google" (`conLogin`, `conGVerify`, `conAuthS`) |
| Tables | `tools/console/migrations/0014_console_login.sql` (`con_sessions` = hash of the cookie only, `con_login` = tries for the rate limit) |
| Page | `tools/console/console_page.html`: one button "כניסה עם Google" (a link to `/api/console/auth/start`), a small "יציאה"; no input, no key in `localStorage` |
| Setup (owner script, privacy: never auto-run) | `tools/owner_scripts/3732_console_login.py` (`--check`, `--undo`), registry entry `3732` (needs `3730`) |
| To-do card + done check | seed `console-login-3732`, check `console-login` in `tools/runner/owner_todo.py` |
| Tests | `tools/console/tests/login.test.js` (fake Google keys and token endpoint, locally signed tokens), `tools/console/tests/console.test.js` (page), `tools/test_owner_script_3732.py`, `tools/runner/test_owner_todo.py` |

- Pages secrets: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `OWNER_EMAIL`. Missing one = login answers a Hebrew 503 ("not set up yet"), never open to anyone.
- `/api/console/auth/start` -> Google (state + PKCE + nonce in the short `con_oa` cookie: HttpOnly, Secure, SameSite=Lax, 10 min) -> `/api/console/auth/callback`. A wrong or missing state is refused (400). The worker asks Google for the ID token itself and checks: RS256 signature against Google's published keys (cached 1 h; an unknown key id refetches at most once a minute), `aud` = client id, issuer, expiry, nonce, `email_verified`, email = `OWNER_EMAIL` (case-insensitive). Another account: 403 with a Hebrew page.
- The session is the `con_sess` cookie (HttpOnly, Secure, SameSite=Strict, 30 days), stored only as a SHA-256 hash in D1. Sign-out (`POST /api/console/auth/logout`) deletes the row. Every POST made with a session must carry our own `Origin`.
- A session opens only the page's own doors (the read and answer routes, notifications, commands). It never opens a push door (`CONSOLE_PUSH_KEY` routes), the journal add door, the mcp/OAuth doors or the import. The machine keys (header `x-console-key`) still work for scripts, as before; a request that sends a key is judged by the key alone.
- Login is rate-limited per caller (a hash of the address Cloudflare saw, never the address): 20 starts/callbacks in 10 minutes, then 429; a stranger cannot lock the owner out.
- Not tested live yet: the Firebase CLI route of the setup script (it needs the owner's Google login). If a step fails the script stops, names the next fallback (plan: `console-v2-login.md`, reports folder, local) and never asks the owner to make a client by hand without his OK.
