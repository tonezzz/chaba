# Dispatch outcome — kanban-selftest-71c594 (KNB-1540), run 4

## What this was

Fourth dispatch of the kanban self-test card. Runs 1–3 (mn01 2026-11-30
12:16, idc02 21:25, idc02 2026-12-01 18:35) all completed the loop,
merged, and auto-closed; merge-sweep verified and closed the card at
18:43. At 20:02 the card was queued again (`tony` + `ada` "queued for
processing", classified devin 20:02) and `tony-dell` claimed it at
20:03 — this session. Card carries no `spec:` block; the deliverable
is the verification, same as prior runs. The dispatcher's
`last_failure` field still holds run-1's truncated finish line
("exit=0 were posted to the card…") — stale text, not a real failure;
the actual prior run merged and auto-closed cleanly.

## What was verified (evidence, all live)

Checked against board-api `https://idc03.taila0626a.ts.net:10000`:

1. **Re-queue of a done card** — comms show the card auto-closed
   (`merge-sweep: verified — auto-closed`, column → done) at 18:43,
   then re-queued at 20:02 without an explicit `/action do=retry`
   (attempts counter had been reset by the closeout). New vs run 3.
2. **Claim/route** — `tony-dell` claimed at 20:03; this session is
   `devin-task-25691201-200402-kanban-selftest-created-via-us`
   (`action.runner: tony-dell`, `action.status: running`).
3. **Heartbeat** — `GET /queue` at ~20:07 shows tony-dell heartbeat
   age ~71s (not stale) with this card + unit under `active[]`.
   idc02 also heartbeating (~20s); idc03 deferred earlier per its
   load/push-guard rules, consistent with prior runs.
4. **Comms write path** — `POST /comment` from this session returned
   `{"ok": true, "message": "comment added"}`; the "self-test attempt
   4" entry is live in card comms.
5. **No CI pipeline** — card has no `pipeline:` field;
   `scripts/ci/card-pipeline.py` not run.

## Result

Self-test PASS (fourth consecutive): re-queue-after-close → classify →
tony-dell claim → dispatch → heartbeat → comms round-trip all
verified live. Only diff produced is this outcome file on the
dispatch branch. No repo changes, no deploys, nothing pushed.

## How to verify

```
curl -s https://idc03.taila0626a.ts.net:10000/cards | \
  python3 -c "import sys,json; c=[x for x in json.load(sys.stdin)['cards'] if x['id']=='kanban-selftest-71c594'][0]; print(c['column'], c['action']['status'], c['action'].get('runner'))"
# expect doing/running/tony-dell while this dispatch is live, then
# review/done after merge-sweep closeout.
```

## Notes

- New wrinkle exercised this run: a card that was verified-done and
  auto-closed could be re-queued directly (no `do=retry` needed) —
  the attempt-cap refusal only applies while a card is still open.
- `action.last_failure` is sticky across closeout/re-queue cycles and
  can show a stale truncated finish line; read `action.result` +
  comms for the real last-run outcome.
- Runs 1–3 outcome docs are on master; this file is the run-4
  counterpart.

lessons:
- `action.last_failure` persists across auto-close + re-queue and can be a stale truncated exit line — verify the real prior outcome via comms/`action.result`, not that field.
- An auto-closed (done) dispatch card can be re-queued without `/action do=retry` — the attempt cap only gates still-open cards.
- `GET /queue` per-host `active[]` remains the consumer-proof surface for dispatch heartbeat verification.
- Self-test cards have no `spec:` block; PASS = live evidence of queue→claim→dispatch→heartbeat→comms, not a literal deliverable.
