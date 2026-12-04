# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-04 02:35 (fresh start reads this)
- Owner asleep. Standing owner decisions: no merge-OK gate for PASS + green CI (not hard stops, not CLAUDE.md/permissions/settings; issue 1831 comment); blanket for the 1906 chain. Never self-record a merge-OK: the gate reads the owner record only (I declined for PR 1915).
- Merged tonight: 1888, 1892, 1893, 1894, 1898, 1901, 1904, 1897, 1911, 1902 (rename factory-), 1912 (merge rule 1910).
- Open PRs: 1915 (issue 1914, CI shard timeout caps; PASS, green, label owner-merge; owner card asked in the questions issue; main is RED until it merges: merge.py 1915 once the card is answered), 1908 (1906 chain PR 1; body fixed to Refs; cloud review started 02:10, read verdict, merge.py after PASS).
- Main red: issue 1913 (closes by itself when green); tests shards 1 and 4 time out (playwright install, 1914).
- 1906 chain (Slack/dot e2e, 12 cases): PR1=1908 (cases 1,8,10 +9,12 pending), PR2 cases 2,3,4,5 (live dot tests by the inspector), PR3 cases 6,7,11 + slack-map table + reports/slack-e2e.md, PR4 morning report by 08:00. Due lines on 1906: 05:00, 07:30. Owner script at the end.
- Pending: 1905 (owner DM + FACTORY ACK/INFO; worker started), 1895 (watchdog old runner module; NOT started, low memory killed my command; label P0 express ready-for-agent then runner.py 1895), 1860 fast path, 1867 wiring, flake lane 1809/1823/1836/1848.
- Owner questions waiting (morning round): delete the old lane branch with the kid name in an old commit (privacy), merge-OK for 1915, owner steps: create private factory-dot channel + run the 1899 owner script, run 1910 wording script, 1900 rename script.
- Not sent: executor task 1614 deploy-tour LIVE line (Due 4 Dec 10:00); 1818 LIVE line; close 1726, 1224 after LIVE; 1226 needs LIVE line; 1865 Due 4 Dec 12:00; 3-repo move 796 Due lines (08:00, 09:00).
- 1851: game health weekly cloud task does not exist (W48 alarm not a failed run).
- Lessons: GitHub GraphQL budget guard blocks reads under 20% (reset hourly): avoid extra reads. False STUCK after PR open: strip blocked + needs-orchestrator. Watchdog started before a merge keeps old modules (1895).
- Rules: usage brake until Sat 5 Dec 17:00; python = C:/Users/97254/miniforge3/python.exe; merge.py only.
