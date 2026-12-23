# Dispatch outcome — kanban-selftest-71c594 (KNB-1540), run 2

## What this was

Second dispatch of the kanban self-test card. Run 1 (mn01, 12:16)
completed the full loop, was merged by merge-sweep at 12:32
(`d94bfd06`, auto-closed, `verified: true`), then the card was
re-queued at 21:24 — so this session is itself the second loop
exercise. Card carries no `spec:` block; the deliverable is the
verification, same as run 1.

## What was verified (evidence, all live)

Checked against board-api `https://idc03.taila0626a.ts.net:10000`:

1. **Re-queue** — comms show `tony`/`ada` "queued for processing" at
   21:24, `chaba` re-classified `devin` (fallback conf 0.15).
2. **Claim/route** — `idc02` claimed at 21:24; dispatch
   `devin-task-20261130-212510-kanban-selftest-created-via-us`
   started on idc02 at 21:25 (this session; `action.runner: idc02`).
   Different host than run 1 (mn01) — multi-host routing exercised
   again.
3. **Heartbeat** — `GET /queue` shows idc02 heartbeat age ~42s with
   this card + unit listed under `active` and in `claimed[]`
   (`status: running`).
4. **Comms write path** — `POST /comment` from this session returned
   `{"ok": true}`; re-`GET /cards` shows the entry in card comms.
   Card state flipped `done`→`doing`, `action.status: running`.
5. **No CI pipeline** — card has no `pipeline:` field;
   `scripts/ci/card-pipeline.py` not run.

## Result

Self-test PASS (second consecutive): queue → classify → claim →
dispatch → heartbeat → comms round-trip all verified live on idc02.
Only diff produced is this outcome file on the dispatch branch. No
repo changes, no deploys, nothing pushed.

## How to verify

```
curl -s https://idc03.taila0626a.ts.net:10000/cards | \
  python3 -c "import sys,json; c=[x for x in json.load(sys.stdin)['cards'] if x['id']=='kanban-selftest-71c594'][0]; print(c['column'], c['action']['status'])"
# expect doing/running while this dispatch is live, then
# review/done after merge-sweep closeout.
```

## Notes

- A self-test card that was auto-closed can be re-queued and will run
  the whole loop again — useful for regression-checking the dispatch
  path after infra changes.
- Run 1's outcome doc
  (`dispatch-outcome-20261130-121648-kanban-selftest-created-via-us.md`)
  is on master; this file is the run-2 counterpart.

lessons:
- Auto-closed self-test cards can be re-queued and re-dispatched — treat repeat kanban-selftest dispatches as loop regression checks, not duplicates.
- `GET /queue` `claimed[]` + per-host `active[]` is the consumer-proof surface for dispatch heartbeat verification.
- Card state visible via `GET /cards` flips done→doing on re-queue — check `action.status`/`column`, not just comms, to confirm which run is live.
