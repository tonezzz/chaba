# Dispatch outcome — kanban-selftest-71c594 (KNB-1540), run 3

## What this was

Third dispatch of the kanban self-test card. Run 1 (mn01, 2026-11-30
12:16) and run 2 (idc02, 21:25) both completed the loop, merged, and
auto-closed. After run 2 the card's `action.attempts` hit the cap (2/2)
and every re-queue was refused ("attempt cap reached — /action
do=retry re-arms it") until Tony sent `/action do=retry` at 17:02 and
18:33 on 2026-12-01. This session is the post-retry loop exercise —
a new path vs runs 1–2 (retry re-arm → classify → defer → claim →
dispatch). Card carries no `spec:` block; the deliverable is the
verification, same as prior runs.

## What was verified (evidence, all live)

Checked against board-api `https://idc03.taila0626a.ts.net:10000`:

1. **Retry re-arm** — comms show `tony` "retry requested" 18:33 after a
   day of refused re-queues (attempt cap 2/2); `ada` re-queued 18:02.
2. **Defer/route** — `idc03` deferred twice (load/core 2.74 > 0.7 and
   push-guard: no push creds on that host's exec checkout), then
   `idc02` claimed at 18:34; dispatch
   `devin-task-20261201-183503-kanban-selftest-created-via-us`
   started on idc02 at 18:35 (this session; `action.runner: idc02`).
3. **Heartbeat** — `GET /queue` at ~18:35 shows idc02 heartbeat age
   ~13s (not stale) with this card + unit under `active[]`
   (`devin-task-20261201-183503-kanban-selftest-created-via-us`).
4. **Comms write path** — `POST /comment` from this session returned
   `{"ok": true}`; re-`GET /cards` shows the "self-test attempt 3"
   entry in card comms, card state `column: doing`,
   `action.status: running`.
5. **No CI pipeline** — card has no `pipeline:` field;
   `scripts/ci/card-pipeline.py` not run.

## Result

Self-test PASS (third consecutive): retry re-arm → queue → classify →
idc03 defer (load + push-guard) → idc02 claim → dispatch → heartbeat →
comms round-trip all verified live. Only diff produced is this outcome
file on the dispatch branch. No repo changes, no deploys, nothing
pushed.

## How to verify

```
curl -s https://idc03.taila0626a.ts.net:10000/cards | \
  python3 -c "import sys,json; c=[x for x in json.load(sys.stdin)['cards'] if x['id']=='kanban-selftest-71c594'][0]; print(c['column'], c['action']['status'])"
# expect doing/running while this dispatch is live, then
# review/done after merge-sweep closeout.
```

## Notes

- The attempt-cap → `/action do=retry` → re-dispatch path worked
  end-to-end; worth remembering that auto-closed self-test cards keep
  refusing re-queues until an explicit retry action.
- Run 1 and run 2 outcome docs are on master
  (`dispatch-outcome-20261130-121648-…` and `…-212510-…`); this file is
  the run-3 counterpart.

lessons:
- Attempt-capped dispatch cards refuse re-queue until `/action do=retry` — the retry path is itself part of the loop worth self-testing.
- `GET /queue` per-host `active[]` remains the consumer-proof surface for dispatch heartbeat verification.
- Repeated kanban-selftest rejections in comms ("attempt cap reached") are expected noise, not a dispatch failure.
