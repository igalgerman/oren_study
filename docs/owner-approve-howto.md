# Approving from anywhere (#4713)

1. Say it in your own words: "approve 4595" (a PR number or card key), or "approve all" for every merge-OK card with the recommended yes (never a permission card).
2. Dot: send `APPROVE <PR|key|all> "your words"` in the Dot channel (your own typed message, checked by the bridge; the whole message is only a yes and what you approve, nothing else, e.g. `approve 101`, `אשר את 101`, `approve all`). Claude app: ask Claude to approve; it calls the `answer_card` tool. Console / inspector chat: same words (`qwin.py approve <ref> --quote "..."`).
3. All four paths call ONE function (`qwin.owner_answer`): exact option only, your quote stored, PR head checked, one record.
4. A card that changes a permission rule needs you to name it in your words ("approve the permission 4595") from the console, the inspector chat or the Claude app; the Dot can never do it.
5. Anything else (money, secrets, privacy) is unchanged: it stays your own click.
6. The Claude app has exactly the inspector chat's power (owner 19 Dec, #4788: "Duet == inspector same permsitions!!!", #4820).
