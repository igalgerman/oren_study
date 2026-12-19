# Approving from anywhere (#4713)

1. Say it in your own words: "approve 4595" (a PR number or card key), or "approve all" for every merge-OK card with the recommended yes (not from the Claude app: there name the card).
2. Dot: send `APPROVE <PR|key|all> "your words"` in the Dot channel (your own typed message, checked by the bridge). Claude app: ask Claude to approve; it calls the `answer_card` tool. Console / inspector chat: same words (`qwin.py approve <ref> --quote "..."`).
3. All four paths call ONE function (`qwin.owner_answer`): exact option only, your quote stored, PR head checked, one record.
4. A card that changes a permission rule needs you to name it in your words ("approve the permission 4595") from the console or inspector chat; the Dot and the Claude app can never do it.
5. Anything else (money, secrets, privacy) is unchanged: it stays your own click.
