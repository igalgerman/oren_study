# Dashboard best practices (#1802) and how the factory board top applies them

Written from the sources below (read from memory of the published texts; no page was fetched in this session, so check the wording against the links before quoting).

## Rules taken

1. **Glanceable, 5-second rule.** A dashboard is read at a glance; the key state must be clear in a few seconds. Source: Stephen Few, *Information Dashboard Design* (2006): a dashboard is "a visual display of the most important information needed to achieve one or more objectives, consolidated on a single screen so it can be monitored at a glance". NN/g, "Dashboards: Making Charts and Graphs Easier to Understand" (nngroup.com/articles/dashboards-preattentive).
2. **KPI tile = big value + short label + target/trend.** A single number needs context (target, previous period). Source: Grafana docs, "Dashboard best practices" and the Stat panel (grafana.com/docs/grafana/latest/dashboards/build-dashboards/best-practices); Google SRE Workbook ch. on dashboards.
3. **One colour for problems only.** Colour is for what needs attention; normal state stays neutral so a problem pops out. Source: Few (above); Grafana best practices ("avoid colour overload"); NN/g preattentive attributes.
4. **Sparklines for trend.** A tiny word-sized trend line next to the number gives history without a chart. Source: Edward Tufte, *Beautiful Evidence* (2006), "sparklines".
5. **Limit the number of tiles.** About 5 to 9 items fit working memory; keep the top to about 6. Source: NN/g and Few (dashboards that scroll lose the at-a-glance property); Miller 1956.
6. **Words only where needed.** Labels are short; sentences belong to the drill-down. Source: Few, Tufte (data-ink ratio).

## What the board does (#3404: the panel redesign, screen 1 of `docs/console/mock.html`)

All text is Hebrew, right to left (owner order 10 Dec, #3313). One screen, top to bottom, seven blocks, no sentence longer than one line:

1. **Header**: `המפעל` and the data age (`נתונים 14:05, טרי`, or the oldest input over its target).
2. **Six tiles** in 3 x 2, each icon + one big number + label (rule 2): **Needs you** (amber above 0), **Workers** (`2/3`, blue), **Can start** (green), **Done today** (green), **Health** (`תקין`, or the number of failing checks, red), **Week** (percent, never red, #1116). They are the `tiles` of the ONE snapshot (`board.py`, #3397), the same numbers and words as the console home (#3403); the icon names are the console's symbols (`bell work play check heart warn meter q`, `tools/console/console_page.html`). A tile with no data says `אין נתון` in the grey unknown tone, never a number.
3. **Strip** "workers, last 24 h": one cell per 15 min from the journal samples; blue = workers ran, grey = no data, red = no worker while work could start. A click opens the console's timeline when its address is known.
4. **Needs you (N)**: a row per open question (icon, one line, a pill with the action) and the link `אחד אחד`. A row opens the question link, nothing else (answering inside the panel is a later task).
5. **Working now (N of M)**: rows with a state pill (`בונה 12 דק'`, `בבדיקה`) and the one sentence why not more (`why_no_more`, the same reason as the workers tile).
6. **All open tasks (N)**: ONE bar, one part per task state (`tools/runner/task_state.py`, names in `GLOSSARY.md`: working, can start, wait for you, blocked, parked; stuck, verifying, merging, unsorted only when not zero) and a legend line with the counts.
7. **Health**: the five fixed checks (main tests, last deploy, this PC, game site, usage reading) each with a mark and `תקין / נכשל / אין נתון`, then one quiet line `N התראות של סוכנים, לא בשבילך`.

Below the seven blocks the owner's topic rows (#1362) and the API credit stay as folds.

- **Every block says why** (rule 3): every tile, strip cell, row, pill and bar part has a hover text with the why and the age of its number (`גיל הנתון: לפני 20 שניות`). A test fails on any block without one, for a full and for an all-unknown board.
- **A click on a tile opens its list in place** (rule 4: tile, list, item; no tabs). Nothing is raised by itself (rule 6): no toast, sound or window.
- **Only what is true now** (rule 5); agent alarms are one quiet line and count nowhere (rule 7).
- Red only for a problem. Missing data is a word in the grey unknown tone, never green or red.
- Removed in #3404: the Agents, Work, Usage and Today folds, the history arrows, the project cards, the governor sentence, the credit-pace line under the tiles (it lives in the credit fold now).
- Screenshot with made-up data: `docs/agents/dashboard-screens/panel-3404.png`.
