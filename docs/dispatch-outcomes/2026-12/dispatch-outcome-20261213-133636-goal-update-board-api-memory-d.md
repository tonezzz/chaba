# Dispatch outcome — migrate-agent-lane-mddb-writes-to-board-2c3e91 (SEC-2236)

## What changed

Owner decision scoped this card to repo `chaba` — the chaba-side
agent-lane mddb writes were migrated off direct `/v1/add` onto the
board-api `POST /memory` write door (implemented by
nesttools-door-mddb-writes, SEC-1911).

- **`scripts/lib/memory_door.py` (new)** — shared client:
  `api_base()` (BOARD_API → RUNNER_API → tailnet default),
  `post_memory()`, `put()`.
- **devin-handoff job ledger** (`ada-ha-bank-devin-handoff`, registry
  bank `devin-handoff`, `write_policy=confirmed` — every writer now
  asserts `confirmed:true` + `tool=<name>` + `from=chaba`):
  - `scripts/devin/devin-dispatch.sh` `mddb_job()`
  - `scripts/devin/devin-dispatch-watch.sh` `mddb_job()`
  - `scripts/devin/claude-dispatch.sh` `mddb_job()`
  - `scripts/devin/job-run.sh` `mddb_job()` (+ `BOARD_API` propagated
    into the systemd-run unit env, replacing `MDDB_URL`)
  - `scripts/board/runner-agent.py` `job_ledger_write()`
  - `scripts/devin/devin-dispatch-ledger-repair.py` repair writes
    (`memory_put()`; `/get` reads stay direct)
- **`devin-lesson-bank`** (`collections:` door=required):
  `scripts/board/dispatch_repos.py` `bank_outcome_lessons()` posts
  `lesson/<tid>/<n>` via `memory_door.put(collection=...)`.
- **`chaba-lessons`** (door=required): `scripts/board/lesson-mddb-backfill.py`
  routes adds through `{api}/memory`; `--mddb` kept but deprecated.
- **Policy SSOT** `docs/ssot/infrastructure/ssot.mddb-write-door.yml`:
  `lane_migration:` block records what moved + residuals.
- **Trail** `docs/ssot/jobs/security/2026-12-13-migrate-agent-lane-mddb-writes.yml`.
- Tests updated: `test_dispatch_close_out.py` (lesson-bank posts now
  assert `/memory` envelope), `test_runner_job_lifecycle.py`
  (`test_ledger_write_posts_memory_door`).

## Verification

- `python3 -m unittest tests.board.test_dispatch_close_out
  tests.board.test_runner_job_lifecycle tests.board.test_board_api_memory`
  — all pass **except** `test_gate_skips_venv_without_pytest`, a
  pre-existing environmental failure: `uv` is on PATH on this host so
  the merge-gate picks the uv runner (`'uv' != 'python3'`); unrelated
  to this diff (no gate code touched).
- Live `do_memory` check against the real SSOT policy + banks registry
  (upstream stubbed): all four writer payload shapes accepted and
  routed correctly — handoff/lesson-bank → leader :11023,
  chaba-lessons → cms :11027; `bank=devin-handoff` without
  `confirmed:true` refused as designed.
- `bash -n` clean on all four edited shell scripts; `py_compile` clean
  on all edited Python.

## Residuals / honest limits

- **`devin-dispatch-watch.sh mddb_add()`** still writes session notes
  to `ada-ha-bank-devin-tony` direct — bank `devin` is `writable=false`
  so `/memory` refuses it. Needs an owner decision (writable bank vs
  different collection); flagged in the policy file + card comms.
- **Not migrated (deliberate, service plane not agent-lane):**
  `sync-ada-memory-to-mddb.py` vault sync, cms-*/telemetry writers,
  `ada-ha-events-*` ops telemetry (accepted-risk), session-mining's
  `ada-cms-pages` report publish (writable=false; /report is its door).
- **ada-voice lane untouched** — `ada_remember`/`ada_forget`/
  `asset_save`/`conv_journal` live in the ada-voice repo, outside this
  card's chaba scope; guest memory collection name still needs pinning
  from ada-voice source for a `collections:` rule.
- Direct mddb writes still *work* (mddb has no per-write agent policy)
  — key scoping per caller remains the follow-up that makes the door
  exclusive.

lessons:
- write_policy=confirmed gates every actor, not just ada — chaba service writers must send confirmed:true through /memory.
- board-api actor() only accepts devin|ada|chaba|tony — daemon writers should send from=chaba.
- job-run.sh propagates env into its systemd-run unit via --setenv — a new door env (BOARD_API) must be added there or emit_done writes fail inside the unit.
- tests that stub urllib.request.urlopen globally also intercept scripts/lib/memory_door.py — but fake response objects need .read() (no `with` support) unless the client uses a context manager.
- test_gate_skips_venv_without_pytest fails on hosts with uv on PATH — environmental, not a regression signal.
