# dispatch-outcome — timer-alert-idc02-jev-retrain (attempt 1 of this run; 4th dispatch on this card today)

## Verdict: no-op — fix already landed and verified live

## What was verified on idc02 (2026-12-19 ~17:30 +07)

- `jev-retrain.service`: `is-active=inactive`, `Result=success`; the
  `ExecMainStatus=255` visible in `show` output is stale history from the
  last real run **2026-12-13 05:00→05:40 +07** (before the fix).
- `jev-retrain.timer`: armed, next elapse **Sun 2026-12-20 05:00 +07**.
- Executed script: `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh` at
  commit `435ef40` — `fix(jev-retrain): harvest from idc03, deploy to
  tony-omen (#29)`. `CORPUS_HOST=idc03`, `SERVE_HOST=tony-omen`,
  `SERVE_URL=http://tony-omen.taila0626a.ts.net:8780`. Comment in script:
  "idc01 is retired (OPS-0096)".

## Root cause (established earlier today, PR ada-voice #29)

`jev-retrain.sh` still targeted retired host **idc01** for corpus/deploy;
it died at the deploy step with exit 255 after ~40 min of wasted training.
Fix: harvest corpus from idc03, deploy checkpoint to tony-omen where
jev-student serves :8780. Squash-merged as `435ef40`, idc02 checkout pulled.

## Cross-reference

CMS `timer-timeline-idc02` / card comms: prior dispatches (15:48, 16:08,
17:01 today) each verified the same state and auto-closed the card three
times; it keeps re-queueing. The 12-13 failure is the only real failure in
the window and it predates the fix.

## How to verify

```
ssh idc02 'systemctl --user show jev-retrain.service -p Result,ExecMainStatus; \
  systemctl --user list-timers jev-retrain.timer; \
  grep -nE "CORPUS_HOST|SERVE_HOST" ~/CascadeProjects/ada-voice/scripts/jev-retrain.sh'
```

Expect: timer NEXT = next Sunday 05:00, script pins idc03/tony-omen.
Alert self-clears after the 2026-12-20 05:00 successful run. If the card
keeps re-dispatching after that, the alert producer is re-firing on stale
state — that would be a new card, not this one.

lessons:
- jev-retrain.service ExecMainStatus=255 persists in `systemctl show` as stale history even when Result=success/inactive — read LAST run timestamp before assuming current failure.
- This card auto-closed 3x today yet re-queued each time; repeated identical "no-op verify" dispatches suggest the timer-alert producer doesn't dedupe on verified-close — worth a card if it keeps happening.
