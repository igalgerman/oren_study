# Console design guide (#1033)

Owner, 28 Nov 2026: "I want the console to be minimalistic and show the data in an easy way. Many times AI adds too much and it is hard for a human to understand."

Every console screen follows this guide. Every console PR is checked against it (see "Review step").
The reader is ONE non-technical person, mostly on a phone, in Hebrew (RTL).

## Research (online, 28 Nov 2026)
What the sources agree on, and the rule we took from it:

| Finding | Rule |
|---|---|
| A dashboard is a single-screen display of the most important information; the key items are the largest and most prominent; no scrolling to see the main answer (Stephen Few, via the [UXmatters review](https://uxmatters.com/mt/archives/2007/04/book-review-information-dashboard-design.php) and the [BI book chapter](https://ljkelly3141.github.io/bi-book/15.4-dashboard-design-principles.html)) | R1, R2 |
| Top level of 4-6 KPIs; detail only on click; "if everything is important, nothing is" ([BI book](https://ljkelly3141.github.io/bi-book/15.4-dashboard-design-principles.html), [UX Pilot](https://uxpilot.ai/blogs/dashboard-design-principles)) | R2, R3 |
| Glanceable: big bold status, minimal clutter; the test is "where am I and what do I do next in a few seconds" ([Smashing Magazine, real-time dashboards](https://smashingmagazine.com/2025/09/ux-strategies-real-time-dashboards/), [AdminLTE](https://adminlte.io/blog/25-best-dashboard-design-examples-for-2026-real-products-principles/)) | R1, R4 |
| Do not rely on colour alone; pair colour with an icon or word; avoid red/green-only ([Smashing](https://smashingmagazine.com/2025/09/ux-strategies-real-time-dashboards/)) | R6 |
| Overview first, then drill down step by step ([Toptal](https://www.toptal.com/designers/ui/dashboard-design-best-practices), [The New Stack](https://thenewstack.io/5-dashboard-design-best-practices/)) | R3 |
| Show how fresh the data is (real-time dashboard guidance, Smashing) | R7 |
| RTL: set `dir="rtl"`, mirror the layout, use logical CSS properties (`margin-inline-start`, not `margin-left`), flip directional icons, isolate Latin text and numbers inside Hebrew ([W3C Hebrew layout requirements](https://www.w3.org/TR/2024/DNOTE-hebr-lreq-20240709), [Material bidirectionality](https://m2.material.io/go/design-bidirectionality), [Apple RTL](https://developer.apple.com/design/human-interface-guidelines/right-to-left), [Mozilla RTL guidelines](https://firefox-source-docs.mozilla.org/code-quality/coding-style/rtl_guidelines.html)) | R8 |

Caveat: most sources are practitioner guides, not studies; the numbers (4-6 items) are heuristics. We pick 5.

## The rules
1. **R1. One question per screen.** Each screen answers exactly one: "what needs me?", "what is happening?", "what got done?". The title is that question. A second question = a second screen.
2. **R2. One sentence or number first, then the list.** Top line, large: e.g. "2 things need you" / "הכול בסדר". Then the list. Nothing above it (no logo, no menu bar bigger than one row).
3. **R3. At most 5 items on the first view.** The rest sits behind one "עוד N" button (progressive disclosure). Details (issue numbers, PR links, logs, ids) appear only inside an item's detail view, never on the first view.
4. **R4. One main action per screen.** At most one prominent button. Other actions are small text links or inside the detail view. If nothing needs the owner, there is no button.
5. **R5. Nothing appears just because the data exists.** Every element must answer the screen's question. Before adding an element, name the question it answers; if you cannot, leave it out. Prefer removing to adding (CLAUDE.md, Simplicity first).
6. **R6. Colour only for state, always with a word or icon.** Four states, four colours, no others: needs you (amber), running (blue), done (green), stuck (red). Everything else is grey/black on white. Never colour alone.
7. **R7. Data time always visible.** Small grey line at the bottom of every screen: "נתונים מ-14:05". Older than 10 minutes: the line turns amber and says "הנתונים ישנים".
8. **R8. Hebrew first, plain, short, RTL.** Lines of at most ~6 words; no jargon (lane, PR, merge, runner, governor) on the first view; plain words ("בעבודה", "מחכה לך", "הסתיים", "תקוע"). Parent-facing, so no nikud needed. `dir="rtl"`, logical CSS properties, numbers and Latin names isolated with `<bdi>`, back arrow mirrored.
9. **R9. Phone first.** Design at 390 px wide; the desktop view is the same single column, centred, max 560 px, never extra panels. Touch targets at least 44 px, text at least 16 px, no horizontal scroll, no hover-only information.
10. **R10. No charts unless a number cannot say it.** Prefer one number, then a short sentence. A trend is an arrow word ("יותר מאתמול"), not a graph.
11. **R11. Never ask twice, never show noise.** Observer/watchdog findings do not appear here (CLAUDE.md, Owner load). Only the owner-facing kinds do: what needs him, what is happening, what got done.

## Home screen (see `mock.html`)
Question: "what needs me?"
- Top: one sentence ("2 דברים מחכים לך" or "הכול בסדר, אין מה לעשות").
- List of at most 5 items that need him, each one line plus one state word. One main button on the first item only.
- Below, one quiet line each: "בעבודה עכשיו: 3" and "הסתיימו היום: 7" (each opens its own single-question screen).
- Bottom: "נתונים מ-HH:MM".
That is the whole screen.

## Review step
Every console PR is checked against this guide. The reviewer adds one line before the VERDICT:
`CONSOLE: PASS` or `CONSOLE: too much on screen <rule numbers>`.
A violation is RED (`VERDICT: FIX`) for: more than 5 items on the first view, a second main button, a first-view issue number or jargon word, colour without a word, no data time, a non-RTL layout. Polish (spacing, wording) is BLUE.
Open screens that must follow this: #873, #887, #949, #888, #879, #880.

## Owner approval
The owner approves the look of the mock once. Until `python3 tools/runner/owner_q.py gate #1033` prints OPEN, the mock is a proposal only.
