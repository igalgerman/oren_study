# Governor review (#1138): why it chose 0 lanes on 28 Nov, and the fix

Written 2026-11-28 23:37 (Israel). Code: `tools/runner/runner_gov.py` (`burn_fit`, `lane_plan`, `governor`), `tools/runner/runner_gov_pass.py` (`floor_clamp`, `decision_line`),
`tools/runner/ai_governor.py` (`apply_ai`, `overlay`; the AI overlay was removed in #3380, this review is history). Replay data: `tools/runner/testdata/governor_replay_1128.jsonl`.

## 1. Inputs
- `.runs/usage.json`: the 5h % and the week % (integers), with their reset times.
- `.runs/usage_hist.jsonl`: one sample per pass: 5h %, week %, busy **cloud** lanes (`busy`), the same weighted by model (`wlanes`).
- Ready issues (`ready`), busy cloud lanes, the last lane count (`prev`), the 5h windows' efficiency (`wins`).
- Config: reserve 5% (released over the last 12 h), 5h cap 97%, ceiling 24, floor 2, stops 99% (5h) and 97% (week).

## 2. How the base burn is fitted
`burn_fit` takes the last 6 h of samples since the weekly reset and fits, per pair of passes,
`dWeek = b * wlanes * dt + b0 * dt` (b = week-% per busy lane-hour, b0 = base burn %/h of everything that is not a cloud lane:
the 4 control sessions, local workers, the AI governor step, the owner's own chats). When b comes out at or under 0.02
(lanes do not seem to move the burn) b keeps the prior 0.20 and b0 is fitted alone (#1116).

## 3. Is 0.78%/h a real rate or a spike? Real.
Samples since the 17:00 weekly reset (week %, busy cloud lanes):

| time  | week | 5h  | busy cloud lanes |
|-------|------|-----|------------------|
| 17:02 | 0%   | 4%  | 14-18 |
| 18:14 | 2%   | 10% | 7-12  |
| 19:44 | 4%   | 18% | 5-8   |
| 21:13 | 6%   | 26% | 5     |
| 21:45 | 6%   | 1% (new 5h window) | 1-4 |
| 22:42 | 8%   | 6%  | 0-2   |
| 23:21 | 9%   | 10% | 1-2   |

- 17:00-19:44, about 10 busy lanes: 4% in 2.7 h = 1.5%/h.
- 19:44-23:21, about 1-5 busy lanes: 5% in 3.6 h = 1.4%/h.
- The 5h counter (8x finer) says the same: 4% -> 26% in 4.2 h (5.2%/h) with many lanes; 1% -> 10% in 1.7 h (5.3%/h) with 1-2 lanes.

The burn did not drop when the cloud lanes went from ~15 to ~1. So the fit is right that the cloud lanes moved the
burn very little tonight (b fitted -0.04 to -0.07, i.e. noise around 0), and the ~0.8-0.9%/h that stays is a real,
steady rate of the sessions on this PC, not a one-off spike. What the fit cannot know: whether that rate holds all week
(nights, when the owner does not chat). It is fitted on 6 evening hours only.

## 4. What a negative need means
`need = (C - W - b*L*0.5) / H - b0`: week-% per hour left for the lanes **after** the base burn.
Tonight: C 94, W 9, H 162 h -> the budget allows 0.53%/h in all; the base burn alone is 0.89%/h -> need = -0.36%/h.
A negative need says: "the base burn alone is over the week budget". It does **not** say "stop the lanes": the lanes
are not what burns it (section 3), so 0 lanes saves almost nothing and only stops the work.
The old code then set N_lo = 0, N_week = -1.8, the core said 0 lanes and the AI step, which is told to stay in [N_lo, N_hi]
= [0, 16], followed the core ("hold at 0 lanes"). That is the 0 the owner saw.

## 5. Why 'week 8%' and 'projected 135%' both appeared
Both are true at once. 8-9% is what is used now; the projection is `W + (b_meas * lanes + b0) * H` = 9 + 0.89 * 162 = 153%:
"if tonight's evening burn went on for the whole week, the week would end at 150%". The panel text added
"ahead of pace (need 0.0%/h)" (the negative need was printed as `max(0, need)`) and "budget tight, fewer lanes" (p < 0),
which read as a contradiction. In plain words: little is used so far, but the current rate is too high for the week.

## 6. The AI overlay
`apply_ai` clamps the AI's lanes into [N_lo, N_hi], refuses lower quality floors, and only raises model/effort.
It is not the cause: it followed the core's bounds. With N_lo = 2 its 0 is refused and clamped to 2.

## 7. What changed (#1138)
1. `lane_plan`: N_lo = `governor_floor` (2) while work is ready, whatever the need; N_hi >= N_lo. The efficiency hold
   (#245) never goes under it either. The AI therefore sees [2, N_hi]. `floor_clamp` stays as the last step.
   Week hard stops (97%, C = 99 - reserve, 99%) and the 5h stop (99%) are unchanged.
2. Tight budget (need <= 0, or N_week under the floor): usage is lowered by model/effort, not by stopping: no budget shift +1
   and the AI's model/effort raises are dropped, so workers run at their floors (sonnet medium; reviewer Opus stays).
3. The text says what really happens: "ahead of pace (base burn 0.89%/h alone is over the 0.53%/h budget)", never "need 0.0%/h".
4. One plain line per decision (`decision_line`, logged on every lane change and stored as `line` in governor.json):
   `2 lanes | rule: floor 2 (ready work) | week 9%, 162 h to reset, budget 0.53%/h, base burn 0.89%/h (fit), lane 0.20%/h (prior), 1 busy, 95 ready, 5h 11%`.
5. Replay test (`test_runner.py`, "#1138 replay"): tonight's samples, tonight's AI answer (0, hold) -> 2 lanes.

## 8. Open points (not in this issue)
- If the base burn stays above the budget all week, the week ends early whatever the lanes do; the levers are the local
  sessions (control sessions, local workers), not the cloud lanes. The week hard stops still protect the end of the week.
- b0 is fitted on 6 h; a day-long fit window would tell evening chat from a 24/7 rate.
