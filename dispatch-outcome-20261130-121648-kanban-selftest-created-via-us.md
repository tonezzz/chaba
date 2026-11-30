# Dispatch outcome — kanban-selftest-71c594 (KNB-1540)

## What this was

A re-queued kanban self-test: "Created via user request to queue
kanban-selftest". The original `kanban-selftest` card (KNB-0030,
`docs/ssot/kanban/cards/archive/kanban-selftest.yml`) was archived on
2026-11-09 after its first successful loop exercise; this card
(`kanban-selftest-71c594`) is a fresh dispatch-loop verification.

## What was verified (evidence, all live)

The card carries no `spec:` block, so the deliverable is the verification
itself. Every hop of the loop was checked against the live board-api
(`https://idc03.taila0626a.ts.net:10000`):

1. **Create/classify** — card exists on the board (`GET /card/kanban-selftest-71c594`
   → `ok:true`, column `doing`, ref KNB-1540). Comms show ada created it,
   chaba classified `devin` lane (fallback conf 0.15).
2. **Queue routing / deferral** — idc03 deferred twice with real reasons:
   host overload (5m load/core 3.54 > 0.7) and the push-cred guard
   (`git push --dry-run` fails in the exec checkout — card
   runner-push-cred-gap). mn01 then claimed. Multi-host deferral logic
   worked as designed.
3. **Dispatch** — `devin-task-20261130-121648-kanban-selftest-created-via-us`
   started on mn01 at 12:16 (this session; `action.runner: mn01`,
   `status: running`).
4. **Heartbeat** — `GET /queue` shows mn01 heartbeat age ~59s with this
   unit listed under `active`.
5. **Comms write path** — `POST /comment` from this session returned
   `{"ok": true, "via": "tonezzzz@gmail.com"}` and the entry is visible
   in the card's comms on re-GET. Both directions of the board API work.
6. **No CI pipeline** — card has no `pipeline:` field, so
   `scripts/ci/card-pipeline.py` was not run.

## Result

Loop verified end-to-end on 2026-11-30: queue → classify → defer/route →
claim → dispatch → heartbeat → comms. The only diff produced is this
outcome file (committed on the dispatch branch). No repo changes, no
deploys, nothing pushed.

## How to verify

```
curl -s https://idc03.taila0626a.ts.net:10000/card/kanban-selftest-71c594
# expect column: review (post-closeout), action.status done,
# and comms entries from devin at ~12:18 and the final summary.
```

## Notes for the next self-test

- The card file lives only on the served checkout (idc03); dispatch
  worktrees cut from `origin/master` may not contain it until the
  kanban-commit push lands. Fetch the card via `GET /card/<id>` rather
  than the worktree path when the file is absent.
- `GET /card` wants `/card/<id>` or `/cards?id=<id>`; bare `/card?id=`
  returns "missing card id".

lessons:
- Card YAML may be absent from the dispatch worktree (written on the served checkout, not yet pushed); use `GET /card/<id>` on board-api as the source of truth.
- board-api `GET /card?id=<id>` errors with "missing card id" — the id must be a path segment (`/card/<id>`) or a `/cards?id=` query.
- Self-test cards created via queue-request may carry no `spec:` block — verify the loop by evidence (comms, /queue heartbeat, action state) rather than a literal spec.
