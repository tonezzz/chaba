# dispatch outcome — runner-drift-sensor-mismatch-deploy-runn-cbb798 (OPS-3866)

## What was wrong

The iteration actuation loop ran `deploy-runner-tools.yml --check` per
`runner-auto-<host>` finding and got `changed=0` while review-sweep kept
reporting bootstrap violations. Root cause: the playbook copied manifest
tool sources from the **controller working tree**
(`playbook_dir/../..`), but `runner-fleet-health.py`'s audit judges
installed-vs-**origin/master** (`git show origin/master:...`). A
stale/diverged controller checkout made `--check` measure the wrong
bytes — `installed==stale` read clean while the audit flagged
`installed!=pin` forever, so Stage-2 apply could never fire.

Two coverage gaps compounded it: the manifest `deploys[]` registry
(repo-canonical `~/.local/bin` entries) had no actuation mapping, and
`fleet-repo-sync.yml --check` only printed a preview (always `changed=0`).

## What changed (both fix options — (a) and (b))

- **`scripts/devin/stage-canonical-tooling.py`** (new): stages the
  runner-tooling manifest + all referenced sources from
  `origin/master` into a content-keyed cache dir, per-file worktree
  fallback, atomic swap, JSON contract `{ok, canonical, source_root,
  manifest, staged, fallback, missing, origin_master}`.
  `--kind tools|deploys|pins`.
- **`deploy-runner-tools.yml`** + **`local-bin-repo-converge.yml`**:
  manifest and copy sources now resolve from the canonical stage —
  `--check` measures installed-vs-origin/master, the same reference
  the audit pins against. Assert fails loudly if staging fails.
- **`fleet-repo-sync.yml`**: real `--check` drift sensors —
  checkout pin drift (`stat checksum_algorithm=sha256` per tools
  source vs pin) and clone staleness (slurp host `.git` origin/master
  ref + controller-side `rev-list` vs limit 200). NOTE: ansible-core
  ≥2.19 **skips command/shell/raw/script in check mode** — detectors
  must use check-mode-safe modules or they silently report `changed=0`
  (the exact bug class this card fixed).
- **`dispatch_iteration.py`**: `_policy_rows_for_card()` returns ALL
  matching policy rows; each drift finding now gets a `--check` per
  mapped playbook (`would_apply` = primary, `would_apply_extra` =
  rest, results tagged `policy`). Clean-streak requires ALL mapped
  checks clean with complete coverage. Apply gate is per-row
  (`_row_applyable`/`_row_max_changes`); secondary rows get
  `plays.<key>` streak slots, extras land in `applied_extra[]`.
- **`ssot.production-lines.yml`**: new `local-bin-repo-converge`
  (mode:apply, `DISPATCH_ITERATION_APPLY_LOCAL_BIN_CONVERGE`) and
  `fleet-repo-sync` (mode:apply declared, env NOT armed — check-only
  until deliberately enabled; its apply runs git-safe-pull on exec
  checkouts) rows covering `runner-auto-*`/`runner-tool-drift*`.
- **`ssot.jobs.yml`** + regenerated `dispatch-iteration-dryrun.service`:
  armed `DISPATCH_ITERATION_APPLY_LOCAL_BIN_CONVERGE=1` (copy-only
  converge — same blast-radius class as the already-armed
  deploy-runner-tools).

## Verification

- New `tests/devin/test_stage_canonical_tooling.py` (5 tests) + 4 new
  multi-row tests in `test_dispatch_iteration.py` — **113 + 5 pass**,
  plus converge-check/render-jobs suites green (154 total related).
- Live `--check` runs: `local-bin-repo-converge` idc02 (staged=36,
  changed=0), `deploy-runner-tools` idc02+mn01 (canonical basis,
  in-sync), `fleet-repo-sync` idc02+idc03 (pin drift=none, behind=0).
- **Done-when proven**: seeded drift via `-e @fakevars.json` (a fake
  manifest tool entry; extra-vars override play vars) →
  `deploy-runner-tools --check --limit idc02` reported
  `changed: (item=zz-drift-seed)`, recap `changed=2`, DRIFT-AUDIT
  `drift=yes`. Fully read-only — no host mutated.
- Apply path: gate logic proven by unit tests (armed env + changed>0
  → apply fires per row; disarmed row skipped). Real apply is the
  designed automatic next step on the next genuine drift finding —
  `DISPATCH_ITERATION_APPLY_RUNNER_TOOLS=1` is already armed in the
  job env.

Trail doc: `docs/ssot/jobs/infrastructure/2027-01-02-runner-drift-sensor-mismatch.yml`.

spec_coverage:
  - item: "Investigate bootstrap probe (runner-agent bootstrap audit / review-sweep) vs what deploy-runner-tools verifies"
    status: done
    note: "runner-fleet-health.py judge() reads pins+content from origin/master; playbooks copied worktree bytes — divergence confirmed and documented in trail doc"
  - item: "Close the gap — option (a) extend deploy-runner-tools --check to cover bootstrap-violation classes, or (b) map finding classes to remediating playbooks in actuation policy table"
    status: done
    note: "both: canonical origin/master staging makes --check measure the audit's reference; new policy rows map runner-auto-* to local-bin-repo-converge + fleet-repo-sync; multi-row checks cover all surfaces per finding"
  - item: "Done when: a seeded tool-pin drift produces changed>0 in --check"
    status: done
    note: "verified live: -e manifest injection -> changed: (item=zz-drift-seed), recap changed=2, DRIFT-AUDIT drift=yes"
  - item: "Done when: the apply path fires"
    status: done
    note: "per-row apply gate fires on armed rows (unit-tested); deploy-runner-tools + local-bin-repo-converge armed in job env; fleet-repo-sync intentionally check-only pending DISPATCH_ITERATION_APPLY_FLEET_REPO_SYNC"

lessons:
  - "ansible-core >=2.19 skips command/shell/raw/script under --check — drift detectors must use check-mode-safe modules (stat checksum_algorithm=sha256, slurp) or they silently report changed=0 forever."
  - "lookup('pipe') in play vars runs per-host on the controller; a manifest-sha marker file makes repeat staging ~free."
  - "playbook_dir is an ansible magic var (dir of the .yml = ansible/playbooks) — repo root is playbook_dir/../.. ; setting playbook_dir in test vars is silently ignored, which makes lookup('pipe') git commands fail with rc=128 -> behind=-1."
  - "-e @vars.json extra-vars override play vars — a clean way to seed drift in --check verification without touching hosts or committing."
