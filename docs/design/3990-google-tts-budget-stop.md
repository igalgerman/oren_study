# #3990: a second monthly voice block on Google's side (design, planning only)

Status: **design only**. Nothing is created or changed in Google. The owner script is written, tested against a fake `gcloud`, and **held** (registry status `blocked`, owner-only, reason `money`). It is never run by an agent. Owner decision of 15 Dec 2026: plan it, do not activate it.

## What we are adding

Our own hard block stays the first line: the voice worker counts every Google text-to-speech character and refuses to send above `TTS_STOP` = min(`TTS_CAP`, free tier minus a safety margin) (#3870, #3915, `oren2/cf/tools/make_worker.py`). **We keep it, unchanged.**

The new block is a backstop that lives in Google. If our counter ever fails (a bug, a second key user, a wrong month), real spend appears on the bill. A budget of **1 USD per month** on the project then switches off the Text-to-Speech API, so spending cannot go on.

```
Google billing budget (1 USD / month, this project only, alert at 100 %)
   -> Pub/Sub topic tts-budget-stop
   -> Cloud Function tts-budget-stop  (service account with ONE small role)
   -> serviceusage: disable texttospeech.googleapis.com   (nothing else)
```

Free-tier use costs 0 USD, so the budget never fires while our own cap holds.

## 1. Budget scope (verified by the script's `--check`, read-only)

- The budget is filtered to this one project (`--filter-projects=projects/<number>`), not the whole billing account, so other projects on the account cannot trip it.
- `--check` reads, from the owner's own `gcloud` login: the active project, its project number, its billing account and that the account's currency is USD (a budget of "1 USD" in another currency would be wrong, so any other currency is refused before anything is created), that the TTS API is enabled in it, and that no budget or function of ours exists yet. Any surprise (no login, no project, no billing, TTS already off, half installed) prints why and **changes nothing** (exit 1).
- The budget counts the whole project's spend. If something else billable ever runs in the same project, it counts toward the 1 USD. Today the project holds the TTS API only; `--check` prints what it found.
- A real limit, stated honestly: budget data lags by hours. The block can overshoot by a few cents to a few dollars before it trips. It is a backstop, not a hard zero. Google has no native monthly character quota for TTS (its quotas are per minute).

## 2. The action is restricted to the TTS API only

- The function's code names `texttospeech.googleapis.com` as a constant. The service name never comes from the message, so a strange message cannot make it switch off anything else (a test sends a message that names another service and checks the call still goes to TTS only).
- It acts only when the message says `costAmount >= budgetAmount` (and the budget is above 0); otherwise it logs and does nothing. It is safe to repeat.
- Its service account has one custom role, `ttsBudgetStop`, with three permissions, all in Service Usage: `serviceusage.services.disable`, `serviceusage.services.get`, `serviceusage.operations.get`. No billing, no storage, no other service. Honest limit: Google cannot scope that permission to one service, so the narrowing is in the code, not in the role.
- It never passes `disableDependentServices`, so it cannot cascade.

## 3. What the shutdown looks like (the kid sees nothing broken)

When Google answers 403 (API disabled):

- **The game voice:** sentences already stored on our site (the whole pregenerated set) keep playing, because they come from our own cache and never call Google. A sentence with no stored audio falls back to the browser voice, as it does today when Google fails (the `status-failed` reason in the voice stats). No error screen, no new button.
- **Our counter:** a 4xx gives the reserved characters back (`ttsAdd(..., -len)` in `synth`), so a disabled API does not eat our monthly count.
- **The owner:** the budget's own alert email (billing admins get it at the 100 % threshold), plus a line in the function log (`tts-budget-stop: ... disabled texttospeech.googleapis.com -> HTTP 200`).
- **The pregen job** (`oren2/cf/tools/pregen.js`) sees `google 403` per sentence and sleeps and loops; it does not stop or raise its monthly alarm (that is only for `cap` and `counter`). **Follow-up, not part of this planning issue:** make pregen treat `google 403` like `cap` (stop, one alarm per month). Filed as a separate issue (#4295) so this one stays one thing.

## 4. Recovery (when the block has tripped)

1. Look first: is it real spend? Console > Billing > Reports for the project. If our own counter and the bill disagree, that is a bug to fix before anything else.
2. The budget resets on the 1st (calendar month). The function acts on **every** budget update that still shows cost at or above the budget, so enabling the API again in the same month while the cost is still above 1 USD makes it switch off again within hours. That is on purpose.
3. To switch the API back on: `gcloud services enable texttospeech.googleapis.com --project <project>` (or Console > APIs and Services > Cloud Text-to-Speech API > Enable). Do it after the month turns, or after the owner decides to raise the budget (a money decision, his).
4. To remove the whole block: `python3 <repo>/tools/owner_scripts/3990_tts_budget_stop.py --undo`. It deletes only the things it made (budget, function, topic, service account, role) and enables the API again.
5. Role ID reuse: Google keeps a deleted custom role for 7 days (it can be undeleted), and during that time its ID cannot be used again. So after `--undo`, running the install again within 7 days fails at the role step (`ttsBudgetStop` still reserved) and stops with exit 2 and the undo. Wait the 7 days, or undelete the role (`gcloud iam roles undelete ttsBudgetStop --project <project>`) and give it its permissions again by hand.

## 5. The owner script

`tools/owner_scripts/3990_tts_budget_stop.py`, copied from `TEMPLATE.py`, registered in `tools/owner_scripts/registry.json` in the same PR (id `3990`, `blocked`, owner-only, reason `money`, with a note).

- `--check`: only reads Google, changes nothing (no file, no backup, no resource), prints the seven steps it would do.
- No flags: backs up what it read (outside the repo, path printed), runs the seven steps (helper APIs, topic, role, service account, role binding, function, budget), then re-reads Google as the done check. A failing step stops at once with exit 2 and prints the undo.
- `--undo`: as in section 4.
- Any other flag: exit 2 before any change.
- It uses the owner's own `gcloud` login. It reads, shows and stores no key and no secret; the TTS key is not touched.
- It **is not run**. It touches money, so it never goes through `tools/runner/script_gate.py` as an agent run (owner-only). Even if the owner says go, an independent Opus approver reads it first, and the run stays an owner to-do card with ONE ready command.

### What the owner does after a go (one to-do card, at most three short steps)

1. The orchestrator sets the registry entry `3990` from `blocked` to `pending` (a reviewed PR).
2. He runs the one ready command the card shows (`owner_run.py --cmd 3990`): it checks first, then asks one y/N.
3. Done check printed by the script: "budget tts-1usd-backup and function tts-budget-stop exist, texttospeech.googleapis.com is on". To confirm by hand: Console > Billing > Budgets shows `tts-1usd-backup`, 1 USD, this project.

## What is not proven here (to be honest)

- `gcloud` is not available in the cloud session, so the script was tested against a fake `gcloud` (every call recorded and checked), not against Google. The flag spellings follow the current `gcloud billing budgets`, `gcloud functions deploy --gen2` and `gcloud iam` documentation and are re-checked by `--check` on the owner's PC only as far as reads go. If a create step is refused, the script stops with exit 2 and the undo.
- The real trip (cost reaching the budget) cannot be tested without spending. The function's decision logic is tested with fake messages. The end-to-end path is Google's own budget-to-Pub/Sub wiring.

## Out of scope

Raising our own cap (#3915). Changing pregen (separate issue). Any change in Google before the owner says go.
