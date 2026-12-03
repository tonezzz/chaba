# CI Fast Gates + Nightly Triage

## Fast PR gates (touched changes)

Run the smallest gate that proves the change:

- **Shell scripts:** `bash -n <file>` (+ `shellcheck` when available).
- **Python/tests:** `python3 -m py_compile <files>` and `pytest -q <affected tests>`.
- **Ansible:** `ansible-lint` on touched playbooks/roles; `ansible-playbook --check --diff --limit <host>` before apply.
- **SSOT/YAML:** SSOT validators/hooks; `yamllint`/schema checks where configured.
- **Generated artifacts:** rerender and ensure `GeneratedTree`/manifest checks pass (e.g. `python3 scripts/render-jobs.py`).

PRs should not merge on red fast gates. Nightly covers full breadth.

## Nightly failure triage

When `chaba-pytest-suite.service` or other nightly jobs fail:

1. **Capture evidence:** host, service, run time, exit code, failing test/node ids, first-bad-run.
2. **Classify:** `regression` (code change broke behavior), `env` (deps/checkout/host drift), `flaky` (passes in isolation/rerun), `stale-test` (test no longer matches intended behavior).
3. **Record:** update timer-alert card comms and/or `docs/ssot/audit/fleet-service-drift-triage-*.yml` with classification, owner, and next action.
4. **Fix or quarantine:** fix regressions/env drift; for flaky tests add marker + card + expiry, do not silently ignore.
5. **Close loop:** confirm next green run before closing timer-alert; include command/output evidence.

## Flaky quarantine

- Mark with explicit pytest marker (e.g. `@pytest.mark.flaky` or project convention) and reason.
- Open/update a card with owner, reproduction, expiry date, and removal condition.
- Quarantined tests must still be tracked; expired quarantines become backlog bugs.

## Pinned pytest env

`chaba-pytest-suite` uses `scripts/ops/run-chaba-pytest-suite.sh` with pinned `~/.venvs/chaba-pytest` (`--system-site-packages`) and preflight dep checks. Cross-repo ada-voice contract is checked by `scripts/ops/check-ada-voice-contract.sh` (`ADA_VOICE_ROOT`, default sibling checkout).
