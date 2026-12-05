# orchestrator state (2026-12-05 06:22)
- Standing: python=C:/Users/97254/miniforge3/python.exe; merge.py only; owner-merge PR needs his card (never record it for him); no owner scripts, no freeze script before Sat 5 Dec flip (~17-18); kill by pid only; no own watchers; no gh calls while the rate limit is exhausted (check gh api rate_limit first).
- GitHub rate limit exhausted ~05:30 (shared 5000/h; CI tools tests also burn it). Causes slow lanes, usage BEHIND alarm, stale 'no open PR'/STUCK. Week resets 5 Dec 17:00 Israel.
- Owner merge-OK cards open: PR 2115 (first: unblocks 2092), 2141, 2138, 2159. After 2115 merged + main synced: python tools/runner/merge.py 2092, tell inspector. Dot read key script (issue 2110) is an owner to-do item.
- PR 2165 (batch 2135): tools failed on rate limit, rerun failed jobs after reset (run 47460704698); reviewer TEST: PASS. PR 2175 (2173 E2 bot UA): cloud review started; merge WITHOUT Fixes, keep 2173 open with the two unmet points (no preview run proof, no game-side save test). PR 2128 (2123), 2129 (2116): checks pending. 2140 (2001), 2141 (1997): reviews done/started (bug 2142: no reviewed head sha).
- Filed: 2131 name guard, 2132 2h owner-merge alarm, 2142 sha bug, 2170-2173 game retro items; 381 reopened; 2127 P1 ready (tools job cap). Closed duplicates: 2147 2149 2150 2152 2158 2103 2120. Retro 2125 and game retro 2120 answered.
- 796 flip Sat ~17-18, then 24 h watch, T4/T5.

## UPDATE 2026-12-05 06:50
- OAuth revoked: cloud starts refused (owner to-do claude-ba85cfdb: /login). Issues run local if a lane is free. Usage BEHIND alarm = this + GitHub rate limit, add no lanes.
- Inspector asked: refresh executor. Executor-state.md (05:13, 25 lines) has fresh content under a stale 21:45 header; recover.py refresh executor said busy (background task). Not killed. Tell inspector: content is fresh, header stale, refresh refused because executor busy; retry when idle. Executor open items: 796 preview 8h clock (flip Sat 17-18), 2110 dot key, slack acceptance rows 5/6.

## UPDATE 2026-12-05 08:06
- 2142 (sha bug) and 2127 (tools cap) labelled ready; cloud starts still refused until the owner runs /login (to-do claude-ba85cfdb). 2156 blocked by PR 2159 (owner card). Inspector usage alarm repeats: soft, its own restart handles it; file a governor issue if it persists.

## UPDATE 2026-12-05 08:50
- Merge-OK owner cards (he must approve; I cannot): 2179 (first: unblocks main red 2177, then rerun failed jobs on 2180 and 2165), 2115 (then merge.py 2092, unblock 2087, close 2114), 2159 (then 2156 restarts by itself, close it), 2138, 2141. 2156 stays blocked by 1827 (decided).
- Alarms seen: nothing running 16 min with 14 ready (cloud refused until owner /login, to-do claude-ba85cfdb); watchdog run-pass backoff; game health E2 red on PC; executor-state.md over its 4000 cap (executor's job).

## UPDATE 2026-12-05 (context 102k handoff)
- Merged: 2138, 2141, 2115, 2179. Open owner steps: card for 2159 head 3e93a89 (posted via merge_ok.ensure_item, owner must answer; then merge.py 2159, 2156 restarts, close 2156); console question owner-q:0026ebf80760 gates 2087 (answer -> merge.py 2092, unblock 2087, close 2114).
- 2193 = fix for 2192 (dot key script, owner reran 2091: secret set, no redeploy; owner must NOT --revoke/rerun until 2193 merged). Cloud review started on 2192; merge.py 2193 on PASS+green, tell inspector (t75v) at once; may need merge-OK card.
- Filed: 2185 (run-pass crash on budget-guard ReadRefused, P1), 2188 epic dot helper + 2189/2190/2191 (chain by dot_ops.py), executor filed 2194/2195 (labelled). 2160 back to ready (flaky job+step in health.py). 2161/2162 ready. 2127: owner chose b, cloud review of PR 2187 posted, runner restarts fix. 2156 blocked by 1827 (decided). Cloud starts need owner /login (to-do claude-ba85cfdb).
- Never record owner answers myself; inspector records. GH budget guard under 20% blocks reads at times.

## UPDATE 2026-12-05 HANDOFF NOW
- 2193 MERGED: told inspector (new address t7cj) the owner can rerun 2091 plain. 2180 and 2165 branches updated to main (old red tools/tests); 2165 has PASS; 2180 is owner-merge (needs card after green). Check both next turn, then merge.py.
- Still waiting: owner card 2159 (head 3e93a89), console question owner-q:0026ebf80760 (gates 2087, then merge.py 2092, unblock 2087, close 2114), 2040 not looked at, 2185 runner crash fix, 2188 epic chain 2189-2191, 2194/2195. Inspector address changes after restart: hc ls.
