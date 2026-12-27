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

All four are in `oren2/cf/tools/make_worker.py`, on the game site, and answer 503 when `GEMINI_KEY` is not set.

| Route | What goes to Gemini | Used by |
|---|---|---|
| `GET /api/tts/gm` | nothing (lists the models) | no caller in the repo |
| `POST /api/tts/verify` | a recorded game sentence (audio), and its text unless the listen is blind | `voicecheck.js` |
| `POST /api/tts/nikud` | up to 25 game sentences | `voicecheck.js` |
| `POST /api/tts/respell` | a word, its sentence and the parent's note | `voicecheck.js` |

**Who can reach them:** anyone who knows the address. The code on main checks no key on these four routes (`/api/tts/ver` next to them does). The only caller in the repo is `oren2/cf/tools/voicecheck.js`, run by the `voicecheck` job of `deploy.yml` after a deploy, or by hand. No game screen calls them, so the kid's play never sends anything to Gemini. The parent's page `/api/tts/listen` does not call Gemini itself: it stores picks and notes that `voicecheck.js` sends later.

`oren2/cf/tools/blindtest.js` also calls Gemini (text to speech), directly from the machine that runs it and only when `GEMINI_API_KEY` is set there. It is not a site route.

## Decision: replace the vendor

**Final (2026-12-26):** replace Gemini with the local checker, then delete the old routes.

- **Why not keep:** the routes are part of a child's game site, and the rule speaks of the site, not of who presses the button. The text makes no exception for parent-only tools.
- **Why not move them off the site:** the checked sentences and fixes still end up in the child's game, so whether a move is enough is unclear. It would also be new work on a tool that is being replaced.
- **Replacement:** the local open-model checker (#5761), which sends nothing to an outside service. It is built but stays off until its accuracy measurement passes (#6016). The old Gemini routes are deleted in #5769.

## Open point: the game voice

The game voice (Chirp3-HD) comes from Google Cloud Text-to-Speech, not from Gemini. https://cloud.google.com/terms/services (last modified December 20, 2026) lists Text-to-Speech outside the "Generative AI Services" group, but adds: "Generative AI Services also includes any generative AI features or functionality of a Service." The page does not say whether Chirp3-HD counts as such a feature.
