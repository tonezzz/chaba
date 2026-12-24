# Dispatch outcome — macbook-dispatch-push-guard (OPS-1865)

## Decision
Picked **option (b)** per the card's own recommendation: exclude
tony-macbook from dispatch routing in SSOT now, file option (a) — the
ansible deploy-key/pushurl/push:chaba restore — as a follow-up card.
Rationale: the host is a suspend-prone laptop; the safe interim state is
"not declared dispatch-capable" rather than "in the fleet with broken
push creds".

## What changed (commit a913c2a on dispatch/25691206-122513-...)

- `docs/ssot/kanban/ssot.kanban.yml` — `runner_fleet` prose: tony-macbook's
  served types changed `(dispatch+script, ...)` → `(script — dispatch
  SUSPENDED 2026-12-06, card macbook-dispatch-push-guard: ...)`. The host
  stays in the fleet (script claims + fleet-health audit continue); only
  dispatch is excluded.
- `tests/board/test_queue_starvation.py` — comment/assertion updated:
  macbook now asserts `dispatch` AND `container` absent from types.
- `docs/ssot/jobs/kanban/2026-12-06-macbook-dispatch-exclusion.yml` —
  decision record (context, shipped, verification, follow-ups).

## Follow-up filed

- `macbook-push-chaba-creds-restore` (SYS-1871, backlog, dispatch-type,
  NOT queued) via board-api `POST /card` — spec covers: diagnose the
  `git push --dry-run` failure on-host, ansible playbook (tony-dell is
  the working controller) for deploy key + pushurl + live probe verify,
  then `push:chaba` in RUNNER_LABELS + prose flip back to
  dispatch+script. Credential changes flagged as needing Tony's approval.

## Verification

- `fleet_capabilities()` on the edited SSOT: tony-macbook →
  `types={script}`, labels unchanged.
- `unsatisfiable_reasons`: dispatch card pinned `host: tony-macbook` →
  `["tony-macbook serves ['script'], not dispatch"]`; script card pinned
  there → `[]`; unpinned dispatch card → `[]` (other hosts serve).
- `pytest tests/board/test_queue_starvation.py
  tests/board/test_fleet_host_parsing.py` → 38 passed;
  `test_dispatch_runner_resilience.py test_runner_defer_spam.py` →
  25 passed. Full tests/board run exceeded the 5-min window at ~40% —
  no failures observed before timeout; all fleet-prose-dependent files
  were run individually.
- Both edited YAML files `yaml.safe_load` clean.

## Honest scope note

`runner_fleet` prose is the *declared* claim surface — live claim gating
is each host's unit env + the push probe; nothing on tony-macbook reads
this file to decide claims. The exclusion is therefore declarative: it
makes routing truth consistent everywhere the fleet table is consulted
(queue warnings, unclaimable flags, fleet-health) and documents intent.
Hard enforcement = keep the runner inactive (current state per the card
brief); if reactivated before (a) lands it claims-and-defers on the push
guard exactly as before — no regression. This is recorded in the job
file's `notes:`.

## How to verify after merge

- `python3 -c "import sys; sys.path.insert(0,'scripts/board'); import
  dispatch_repos as dr; print(dr.fleet_capabilities()['tony-macbook'])"`
  → `{'labels': {...}, 'types': {'script'}}`
- Queue a test dispatch card pinned `action.host: tony-macbook` →
  board-api queue warn / kanban-dispatch comms should say it serves
  script, not dispatch.

lessons:
- runner_fleet prose is parsed by regex (`(type+type)` first paren
  group): removing ALL types defaults the host back to {dispatch} —
  always leave a non-empty type set when excluding a host.
- fleet-health `fleet()` lists every `<host>:` mark regardless of
  types — hosts excluded from dispatch stay under audit; don't delete
  the entry, change its types.
- Live claim gates never read ssot.kanban.yml — "exclude host in SSOT"
  cards change the declared surface only; real enforcement is unit env
  or keeping the runner off. Say so in the outcome or the next reader
  will assume claims stopped.
- tests/board full suite exceeds 5min on this host — run the
  fleet-prose-dependent files (test_queue_starvation,
  test_fleet_host_parsing, test_dispatch_runner_resilience,
  test_runner_defer_spam) for targeted verification.
