# dispatch-outcome — timer-alert-idc02-jev-retrain (attempt 2)

## Result: no-op — fix already landed and verified live on idc02

This is the 5th+ dispatch on this card today. The failure was root-caused
and fixed earlier today; this session re-verified live state — nothing new
to change.

## Root cause (established, documented on card + jobs doc)

`jev-retrain.service` on idc02 runs
`~/CascadeProjects/ada-voice/scripts/jev-retrain.sh`. The old script still
targeted **retired host idc01** (OPS-0096): it completed corpus merge,
training, and checkpoint pull, then died at `[4/5] deploy to idc01` with
ssh/scp exit 255 (~40 min wasted per run). Both the 2026-11-29 05:20 alert
and the 2026-12-13 05:40 recurrence are this same failure.

Full trail:
`docs/ssot/jobs/infrastructure/2026-12-19-jev-retrain-idc01-target-still-blocking.yml`
and `docs/reports/triage/2026-12-19-idc02-jev-retrain.md`.

## Verified this session (2026-12-19 ~18:05 +07, via `ssh idc02`)

- `systemctl --user show jev-retrain.service`: `ActiveState=inactive`,
  `Result=success`, `is-failed=inactive`. `ExecMainStatus=255` is stale
  history from the last real run 2026-12-13 05:40 +07 (pre-fix).
- `systemctl --user list-timers jev-retrain.timer`: next elapse
  **Sun 2026-12-20 05:00:00 +07** (~11h out); last trigger 12-13.
- Deployed script pins `CORPUS_HOST=idc03`, `SERVE_HOST=tony-omen`,
  `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780` — i.e. ada-voice
  PR #29 fix (`435ef40`) is live on idc02's checkout.
- CMS `timer-timeline-idc02` cross-reference: prior session fetched it via
  MDDB and it still lists the 12-13 exit-code run under "Currently failed" —
  that is the stale state the sentinel keeps re-alerting on (see below).

## Why the card keeps re-dispatching

Timer-sentinel re-alerts on the last recorded `result=exit-code` until the
next scheduled run (Sun 05:00) produces a success. Each alert spawns a
dispatch that verifies the same already-fixed state — 5+ no-op runs today.
Filed **OPS-2711 `timer-alert-stale-failed-rerun`** (backlog) proposing an
acknowledge/fix-verified action so the sentinel stops re-firing; the Sunday
run then confirms for real. (Note: board-api warned the new card's spec
lacks a `spec_verified:` stamp — non-blocking lint.)

## How to verify

```
ssh idc02 'systemctl --user list-timers jev-retrain.timer; \
  systemctl --user is-failed jev-retrain.service; \
  grep -nE "CORPUS_HOST|SERVE_HOST" ~/CascadeProjects/ada-voice/scripts/jev-retrain.sh'
```

Expect: next = 2026-12-20 05:00 +07, is-failed=inactive,
CORPUS_HOST=idc03 / SERVE_HOST=tony-omen. Alert self-clears after the
Sunday run exits 0; if the card re-dispatches after that, the producer is
re-firing on stale state — that is OPS-2711, not this card.

lessons:
- jev-retrain.service `ExecMainStatus=255` persists in `systemctl show` as stale history even when Result=success/inactive — read the last-run timestamp before assuming current failure.
- This card auto-requeued 5+ times today on the same verified-fixed state; timer-sentinel has no dedupe/ack for "fix verified, awaiting next scheduled run" — filed OPS-2711.
- board-api `/card` create warns when spec cites live infra without `spec_verified:` — non-blocking, but stamp it when the write door allows.
