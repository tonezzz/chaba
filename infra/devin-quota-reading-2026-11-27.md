# Devin quota reading — 2026-11-27 08:47 ICT

Operator-reported Console values, also written to `chaba_usage.daily_quota` (source=`operator`, insertId `quota-2026-11-27-operator`).

| Metric | Value |
|---|---|
| Daily quota used | 29% (resets in ~6h, i.e. the daily window started 2026-11-26 ~15:00 ICT) |
| Weekly quota used | 18% (resets in 2 days) |
| On-demand usage | $6.97 |
| On-demand remaining | $3.55 |

Computed delta vs the last recorded reading (2026-11-26, 12% used, same daily window): **+17 quota-points**. Schema was extended additively with `weekly_used_pct`, `on_demand_usd`, `on_demand_remaining_usd` before the insert; verification query returned the row intact.

## Flag

On-demand spend is now **$6.97 with $3.55 left**. Earlier readings showed `on_demand_usage=null` on both tracked cloud sessions, so this spend came from activity outside those two baselines (or only becomes visible in the Console, not the v3 API). The automation's hard stop on `out_of_quota`/`usage_limit_exceeded` did not prevent on-demand spend — the gate needs to key off the remaining on-demand balance, not only quota status.

Recommended actions before further cloud handoffs:
1. Identify which sessions/agents incurred the $6.97 (Devin Console → usage/by session, or billing).
2. Add `--min-on-demand-balance` to the runner (e.g. hold below $5) alongside `--remaining-pct`.
3. Do not queue ADA-1458 until the spend source is understood and the billing alert is in place.
