# Dispatch outcome — lessons-mddb-mirror-thin (attempt 3)

## Result: no-op — work already landed and verified upstream

Attempt 2 (con01, 2026-12-06 20:41) completed the card and merge-sweep
verified + auto-closed it at 22:03. This attempt 3 was dispatched on a
stale claim.

## Evidence

- Card comms: attempt 2 reported DONE — backfilled 13 missing docs via
  `scripts/board/lesson-mddb-backfill.py`; MDDB `chaba-lessons` mirror went
  from 253 → 266 docs covering every wiki lesson slug.
- Fix commit `c5debee8bbf` "lessons-mddb-mirror: backfill 13 + mirror
  /publish lesson events" is in `origin/master` (verified via
  `git branch -a --contains` / `git log origin/master`).
- Outcome commit `7cfd359f348` "dispatch outcome: lessons-mddb-mirror-thin"
  also merged to `origin/master`.
- merge-sweep comms: "dispatch/20261206-201545-... already in origin/master
  — marked verified — auto-closed" + pub milestone event evt-e41674c2f8ea4841.

## Root cause (from attempt 2, for the record)

The mirror wasn't 2 docs — it held 253, missing 13 wiki lessons. The
misses were `kind=lesson` events routed straight to the wiki-education
sink via `/publish` (e.g. `wiki-lesson-migrate --apply`, the 2026-12-06
Cape Town batch OPS-1853), which bypasses `do_lesson` and therefore never
mirrored to MDDB. Fix: `WikiLessonSink.on_delivered` hook wired in
board-api `_pub_sinks` → `_lesson_publish_mirror`, building the same
`lesson_mddb_doc` via the door's writer.

## Changes this attempt

None — zero-commit finish. No-op marker posted to card comms.

## Verify

- `git log origin/master --oneline | grep c5debee` → fix commit present.
- `git show c5debee8bbf --stat` → board-api + backfill changes.
- Card column / comms show verified + auto-closed.

lessons:
- Attempt 3 of a card can still be dispatched after merge-sweep already auto-closed it — check card comms for "already in origin/master — marked verified" before doing any work; the fix is often just post `no-op:` and write the outcome doc.
- `/publish` lesson events bypass `do_lesson` — they don't mirror to MDDB `chaba-lessons`; any new sink routing lesson events must hook `on_delivered` (now wired in `_pub_sinks`).
