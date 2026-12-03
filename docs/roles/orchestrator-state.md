# orchestrator state (rolling handoff, #923)

## HANDOFF 2026-12-03 23:56 (fresh start reads this)
- Merged tonight: 1866, 1869, 1859, 1690, 1880, 1885 (1883), 1886 (1824 closed; no live push proof seen). PR 1849 (1226): owner merge-OK recorded, auto-merge armed; then 1226 needs a LIVE line from the deploy tour before closing.
- Open PRs: 1888 (1884 instant Slack posts, needs review PASS then merge.py), 1878 (watchdog step limit 1871, auto-merge armed).
- Queue (owner orders, P0 express first): 1884 (PR 1888), 1890 popups root cause (python.exe -> pythonw, owner script recover reinstall; worker run-1890 started), 1891 scrub false positive (Blocked by 1884), 1881 restart script watchdog/runner/bridge, then dot test ROY REQUEST test-1 (after restart), 1877 PC sync alarm, 1860 fast path, 1871 (PR 1878), 1887 dot as second executor (Blocked by 1884; owner answer YES recorded, gate OPEN; A/B split; CLAUDE.md owner script, never run by an agent), 1867 wiring, flake lane 1809/1823/1836/1848 P1.
- Not sent: executor task for 1614 deploy-tour LIVE line (Due 4 Dec 10:00); 1818 LIVE line to owner; close 1726, 1224 after LIVE. 1865 Due 4 Dec 12:00.
- 3-repo move: Due lines on 796 (4 Dec 08:00 proof verdict + sitting 2 09:00; 5 Dec 10:00 sitting 3; 12:00 progress). Proof-run result NOT read, needs inspector/executor.
- Open: watchdog beat stalls in ticks (1871), no PushNotification tool here, beatcheck.py --install owner step, restart-pc.py not in repo.
- Lessons: merge-OK needs the card with the head marker (merge_ok.ensure_item); a free GitHub comment or plain ask never opens a gate (owner_q gate reads the record). runner.py takes the ISSUE number. False STUCK after a merged or open PR: strip blocked and needs-orchestrator by hand (1841 fixes the runner). Never name the dot/owner or put Slack ids in GitHub text. powershell process listing was denied: do not work around.
- Rules: usage brake until Sat 5 Dec 17:00; python = C:/Users/97254/miniforge3/python.exe; merge.py only.
