# Dashboard best practices (#1802) and how the factory board top applies them

Written from the sources below (read from memory of the published texts; no page was fetched in this session, so check the wording against the links before quoting).

## Rules taken

1. **Glanceable, 5-second rule.** A dashboard is read at a glance; the key state must be clear in a few seconds. Source: Stephen Few, *Information Dashboard Design* (2006): a dashboard is "a visual display of the most important information needed to achieve one or more objectives, consolidated on a single screen so it can be monitored at a glance". NN/g, "Dashboards: Making Charts and Graphs Easier to Understand" (nngroup.com/articles/dashboards-preattentive).
2. **KPI tile = big value + short label + target/trend.** A single number needs context (target, previous period). Source: Grafana docs, "Dashboard best practices" and the Stat panel (grafana.com/docs/grafana/latest/dashboards/build-dashboards/best-practices); Google SRE Workbook ch. on dashboards.
3. **One colour for problems only.** Colour is for what needs attention; normal state stays neutral so a problem pops out. Source: Few (above); Grafana best practices ("avoid colour overload"); NN/g preattentive attributes.
4. **Sparklines for trend.** A tiny word-sized trend line next to the number gives history without a chart. Source: Edward Tufte, *Beautiful Evidence* (2006), "sparklines".
5. **Limit the number of tiles.** About 5 to 9 items fit working memory; keep the top to about 6. Source: NN/g and Few (dashboards that scroll lose the at-a-glance property); Miller 1956.
6. **Words only where needed.** Labels are short; sentences belong to the drill-down. Source: Few, Tufte (data-ink ratio).

## What the board does

- Top section = six tiles, no sentences: **Needs you** (count, red only above 0, opens the first question), **Week** (% bar, projection, sparkline from history), **Lanes** (busy/allowed, `frozen` when frozen), **PRs today** (merged/open, arrow vs yesterday), **Credit** (USD left, spent today), **CI main** (pass / red fail).
- Red only for a problem. Missing data is the word `n/a` in the grey unknown tone, never green or red. Usage is never red (#1116).
- Tile width 92 px, wraps: three per row in the 320 px side panel.
- Lower part (Running now, projects, folds) keeps agent names, task text and the full explanations (governor reason moved into the Usage fold).
- Screenshots of three states (alarm open, all quiet, credit unknown): `docs/agents/dashboard-screens/`.
