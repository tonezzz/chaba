# Dispatch outcome — migrate-agent-lane-mddb-writes-to-board-2c3e91 (attempt 2)

## What happened

Attempt 1 (tony-macbook, 13:36) actually completed the work — commit
`e672b9cec16` on `origin/dispatch/20261213-133636-goal-update-board-api-memory-d`
— but its auto-merge to master was rejected ("fetch first") and the worktree
was GC'd before merge-sweep could see the commit, so the verified gate failed
with "nothing committed" and queued this retry.

This attempt recovered the delivered work instead of re-implementing it:

- Cherry-picked `e672b9cec16` onto fresh `origin/master` (`11dacdcb148`) as
  `f5d5b72e4b9` on `dispatch/20261213-141130-goal-update-board-api-memory-d`.
- One conflict: `scripts/devin/runner-tooling.manifest.json` `runner_agent`
  sha256 pin. HEAD had since landed `1f23d5fad26` (family-scoped rate-limit
  brake) which changed `runner-agent.py`, so neither side's pin was valid.
  Recomputed the pin against the auto-merged file
  (`8583d34a026ef852b530bac9722e2e765889d5355aecee4545776d97c02a477d`) —
  all other six pins already matched current sources.
- Verified the auto-merge of `runner-agent.py` kept both changes (door-routed
  `job_ledger_write` + family-scoped `ratelimit_record`); `py_compile` clean.

## What the commit contains (chaba scope, per owner decision)

All chaba-side writers of door-managed MDDB collections now POST board-api
`/memory` instead of direct mddb `/v1/add`:

- devin-handoff job ledger (`write_policy=confirmed`): `devin-dispatch`,
  `devin-dispatch-watch`, `claude-dispatch`, `job-run` `mddb_job`,
  `runner-agent` `job_ledger_write`, `devin-dispatch-ledger-repair` — all send
  `op=put` + `confirmed:true` + `tool` + `from=chaba`.
- `devin-lesson-bank` (`door:required`): `dispatch_repos.bank_outcome_lessons`.
- `chaba-lessons` (`door:required`): `lesson-mddb-backfill` adds.
- New shared client `scripts/lib/memory_door.py`; `job-run.sh` propagates
  `BOARD_API` into its systemd unit env.
- SSOT trail: `docs/ssot/jobs/security/2026-12-13-migrate-agent-lane-mddb-writes.yml`,
  `ssot.mddb-write-door.yml` updated, runner-tooling manifest pins bumped
  same-commit as required.

## Verification

- `pytest tests/board/test_runner_tooling_contract.py
  tests/board/test_dispatch_close_out.py tests/board/test_runner_job_lifecycle.py`
  → **100 passed** (includes the manifest pin-contract test).
- `bash -n` clean on all four edited shell dispatchers; `py_compile` clean on
  all edited Python.
- Grep confirms no remaining direct `/v1/add` writes to door-managed
  collections (only a docstring mention in ledger-repair).
- Prior session verified payload shapes live against the real `do_memory`
  policy + SSOT banks.

## Notes / scope boundary

Card brief also lists ada-voice (`ada_remember`/`ada_forget`/`asset_save`) and
`comms.conv_journal` — those live in the ada-voice repo, outside this dispatch's
repo=chaba constraint. The owner answer scoped this run to chaba; the
ada-voice lane presumably needs its own card/dispatch.

## lessons

- When merge-sweep reports "nothing committed / old base", check
  `git branch -r | grep <card-slug-or-timestamp>` and `git log` on pushed
  dispatch branches BEFORE re-implementing — attempt 1's work was already on
  origin and only needed a cherry-pick.
- Cherry-picking across a moved master can invalidate
  `runner-tooling.manifest.json` sha256 pins (same-commit pin rule) — always
  recompute pins against the merged tree, not either side's value.
- `ratelimit_record` gained a defaulted `family` param, so old 2-arg callers
  stayed compatible — defaulted params made the auto-merge safe here.
