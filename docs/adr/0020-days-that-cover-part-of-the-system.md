# 0020. Days that cover only part of the system are marked as suspect

- Status: Accepted
- Date: 2026-12-22

## Context
Comparing this year with earlier ones on the public dashboard showed a step of 20 points between 15 and 16 December
2001. The cause is in the source: on 1 January 2001 and from 16 December 2001 to 29 April 2002, XM lists the capacity
and volume of only a few reservoirs (4 of 19 in December 2001). The national level of those 136 days describes about a
third of the system, and Gold treated it as normal.

`reservoir_coverage` could not see it: it divides the reservoirs that report a volume by those that report a capacity,
and both were missing. Those days entered the percentile for the date, the risk level and the training of the forecast.

## Decision
- **Measure the coverage by capacity.** `capacity_share` is the capacity reported that day over the most reported within
  180 days before or after. Under 0.7, `level_is_suspect` is true. The limit is not delicate: the bad days are at 0.53
  or less and every other day since 2000 is at 0.93 or more.
- **Mark, do not repair.** The days stay in `fct_system_daily` with their original figures. The risk level, the
  percentile, the forecast, both dashboards and Genie already leave suspect days out.
- **Two tests keep it so.** `assert_no_level_jumps` fails if national storage changes more than 10 points overnight
  (the largest real change is 3.5), and `assert_system_level_in_bounds` fails if a suspect day appears outside the
  known periods.

## Consequences
- Measured on 2026-12-22 against the previous Gold: the 136 days leave the risk history, and 63 days between December
  2013 and February 2018 go from normal to elevated, because a false low year no longer makes them look better. On
  20 December 2026 storage is lower than in 72% of earlier years, not 69%; the risk level stays high.
- The forecast barely moves, since these are 136 of about 9,800 days. Backtest 2010-2025, mean error in points:

  | Days ahead | Before | After | Season (after) |
  |---|---|---|---|
  | 7 | 1.03 | 1.03 | 1.09 |
  | 14 | 1.77 | 1.78 | 1.83 |
  | 28 | 2.78 | 2.83 | 3.02 |
  | 42 | 3.65 | 3.63 | 4.03 |
  | 56 | 4.30 | 4.31 | 4.92 |

- The gap is longer than the seven days that the features interpolate. The seasonal baseline of the backtest failed on
  such a gap, so the next retraining would have stopped; it now leaves out the rows without a later day.
- The export of the public dashboard (ADR 0019) drops its own filter and uses `level_is_suspect` like everyone else.
