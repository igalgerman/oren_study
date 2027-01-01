# Gemini API age terms and the parent pronunciation tools (#6181)

Checked 2026-12-26. This is a reading of the terms by an agent, not legal advice.

## The terms

**Gemini API Additional Terms of Service**, https://ai.google.dev/gemini-api/terms (redirects to https://aistudio.google.com/docs/terms). Effective March 23, 2026. Read from the server on 2026-12-26; the text is copied from the orchestrator note on issue #6181:

> ## Age Requirements
> You must be 18 years of age or older to use the APIs. You also will not use the Services as part of a website, application, or other service (collectively, "API Clients") that is directed towards or is likely to be accessed by individuals under the age of 18.

**Google Cloud Service Specific Terms**, section 20(d), https://cloud.google.com/terms/service-terms (last modified December 20, 2026):

> Age Restrictions. Customer will not, and will not allow End Users to, use a Generative AI Service as part of a website, Customer Application, or other online service that is directed towards or is likely to be accessed by individuals under the age of 18.

So moving the same Gemini calls to Google Cloud does not avoid the rule.

## The routes that call Gemini

All four are on the game site (`oren2/cf/tools/make_worker.py`). Since #6806 they answer 503 `gemini paused` and send nothing, also when `GEMINI_KEY` is set. The table says what each one sent, and would send again if the refusal line were removed.

| Route | What goes to Gemini | Used by |
|---|---|---|
| `GET /api/tts/gm` | nothing (lists the models) | no caller in the repo |
| `POST /api/tts/verify` | a recorded game sentence (audio), and its text unless the listen is blind | `voicecheck.js` |
| `POST /api/tts/verify` with `blindClip` | the numbered test clip's audio and a fixed IPA transcription and naturalness prompt | `blindtest.js --rate` with the parent key |
| `POST /api/tts/nikud` | up to 25 game sentences | `voicecheck.js` |
| `POST /api/tts/respell` | a word, its sentence and the parent's note | `voicecheck.js` |

**Who can reach them:** the worker checks authorization on these routes. The blind clip verification path requires the parent key. No game screen calls them. The listening page stores picks, marks and notes for the tools to retrieve.

`oren2/cf/tools/blindtest.js` also calls Gemini (text to speech), directly from the machine that runs it and only when `GEMINI_API_KEY` is set there. It is not a site route.

## Decision: replace the vendor

**Final (2026-12-26):** replace Gemini with the local checker, then delete the old routes.

- **Why not keep:** the routes are part of a child's game site, and the rule speaks of the site, not of who presses the button. The text makes no exception for parent-only tools.
- **Why not move them off the site:** the checked sentences and fixes still end up in the child's game, so whether a move is enough is unclear. It would also be new work on a tool that is being replaced.
- **Replacement:** the local open-model checker (#5761), which sends nothing to an outside service. It is built but stays off until its accuracy measurement passes (#6016). The planned deletion of the old Gemini routes (#5769) was closed as not planned on 29 Dec 2026; no open task deletes them.

**Paused (2026-12-31, #6806):** all Gemini calls from the game site are stopped now, without waiting for the local checker. The worker refuses the four routes and `voicecheck.js` asks for none of them. The route and checker code stays, so the pause can be undone.

- **Accepted cost:** until the local checker passes its measurement (#6016), no automatic check listens for wrongly read Hebrew in new sentences.
- **New sentences recorded in advance:** nothing publishes them by itself now; they stay waiting for review. So that the game voice is not lost, a sentence with no live clip plays its waiting recording, unchecked. A replacement of a live clip still waits for the parent.
- **Still works:** the parent's listening page, a chosen reading (recorded, then approved on that page; for a sentence with no live clip it plays at once), new variants after a note (made without Gemini), and the review page. The `voicecheck` job of `deploy.yml` still runs for these, and its summary says the Gemini check is paused.
- **Also refused:** `blindtest.js --rate`, which listens through `/api/tts/verify`.
- **Not covered:** `blindtest.js --go` calls Gemini text to speech directly from a machine, not through the game site (manual and paid).

## Open point: the game voice

The game voice (Chirp3-HD) comes from Google Cloud Text-to-Speech, not from Gemini. https://cloud.google.com/terms/services (last modified December 20, 2026) lists Text-to-Speech outside the "Generative AI Services" group, but adds: "Generative AI Services also includes any generative AI features or functionality of a Service." The page does not say whether Chirp3-HD counts as such a feature.
