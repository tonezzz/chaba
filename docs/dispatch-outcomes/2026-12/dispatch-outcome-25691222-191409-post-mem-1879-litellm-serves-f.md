# Dispatch outcome — litellm-idc03-stack-frozen-rollback-marker (OPS-3056)

Card: `litellm-idc03-stack-frozen-rollback-marker`
Branch: `dispatch/25691222-191409-post-mem-1879-litellm-serves-f`
Commit: `e5b1ac6d643` — "freeze stacks/idc03/litellm + deploy-litellm-gateway as rollback-only (MEM-1879)"

## What changed

Chose DONE-WHEN **(a), hardened into a hard gate** — the playbook keeps
working for a deliberate rollback but cannot fire by accident:

- `ansible/playbooks/deploy-litellm-gateway.yml` — header rewritten as
  FROZEN-ROLLBACK-DO-NOT-CONVERGE with the full contract (canonical =
  `stacks/idc02/litellm/` + `litellm-idc02-migration.yml` converge +
  `verify-litellm-gateway.yml --limit idc02`); new `litellm_frozen_ack`
  var + first-task assert refuses **every** run including `--check`
  without `-e litellm_frozen_ack=true`.
- `stacks/idc03/litellm/` — `stack.yml` status_note leads with the
  FROZEN marker + unit-ownership split; `state:`/`restore:`/`ledger:`
  corrected (config.yaml = stale snapshot, ledger job moved);
  `config.yaml` header comment marks it a frozen pre-migration
  snapshot pointing at idc02 as route truth; `deploy.sh` carries the
  same warning and drops the moved kkmac units.
- **Units decision (the card's open question):**
  - `litellm-ledger`/`litellm-restart`/`litellm-budget-watch` — **moved
    to idc02** (already true: ssot.jobs.yml `host: idc02` + rendered
    units in `systemd/generated/idc02/`; idc03 copies retired by
    `litellm-idc02-migration.yml`). The `stacks/idc03/litellm/`
    litellm-ledger.* files remain as rollback artifacts only.
  - `kkmac-admission-shim.service` — **stays ACTIVE on idc03**: it is
    the Ada Nest gate fronting kk-mac ollama; the idc02 gateway reaches
    kk-mac legs through `upstream-fwd-11447 -> shim -> kk-mac:11434`,
    and `embed-pool-capacity-kk-mac` probes `:11447` on idc03. NOT
    gateway inventory — idc03-local kk-mac infrastructure.
  - `kkmac-ollama-tunnel.service` — **stays on idc03, disabled
    fallback** (declared inactive since 2026-11-19).
- **Canonical move:** both kkmac unit files moved
  `stacks/idc03/litellm/` → `ansible/files/idc03/user-units/` (verbatim)
  and registered in `litellm-idc02-migration.yml` (fwd_units copy list,
  new `fwd_enabled_units` enable for the shim,
  `disabled_idc03_units` enforcement incl. the tunnel). Live units now
  converge via the LIVE playbook — the frozen one owns no live unit.
- **Route-truth sweep:** `tests/test_litellm_consult_routes.py` +
  `tests/litellm/test_eval_judge_route.py` repointed to
  `stacks/idc02/litellm/config.yaml` (they were asserting invariants on
  the frozen copy — the trap class itself). consult-* expectations
  updated for the 2026-12-18 OpenRouter repoint. `repo-lint.yml` path
  filters gained `stacks/idc02/litellm/**` (canonical config triggered
  no lint lane). `ansible/README.md` LiteLLM section rewritten (was
  still "idc03 only"), `bench-edu-manage.yml` comment, `ssot.llm-gateway.yml`
  + `ssot.audit.hosts.yml` notes aligned.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-22-litellm-idc03-stack-frozen-rollback.yml`

## Verification

- `grep stacks/idc03/litellm` across ssot.jobs.yml/scripts/tests: zero
  live job/playbook path treats it as route truth — only the ack-gated
  frozen deploy path + comments/docs remain.
- `pytest tests/litellm/ tests/test_litellm_consult_routes.py` — 24 +
  6 pass on the canonical idc02 config.
- `ansible-playbook --syntax-check` both touched playbooks — clean.
- `managed-coverage.py` — kkmac + litellm-ledger units still resolve
  (now via ansible/files + migration playbook); only pre-existing WARNs
  (`litellm-restart.timer`, `litellm-budget-watch.timer`,
  `litellm-spend-hook.service` on idc03 — never had owning artifacts).
- `yaml.safe_load` all touched YAML + `bash -n deploy.sh` — clean.
- NOT run: live ansible converge — repo-side markers only; first real
  `litellm-idc02-migration.yml` run will converge the moved kkmac unit
  files (expected no-op or trivial drift).

## spec_coverage

```yaml
spec_coverage:
  - item: "DONE-WHEN (a): deploy-litellm-gateway.yml header + stacks/idc03/litellm/stack.yml clearly marked FROZEN-ROLLBACK-DO-NOT-CONVERGE"
    status: done
    note: "exceeded — header + stack.yml + config.yaml + deploy.sh all carry the marker AND the playbook hard-refuses without -e litellm_frozen_ack=true"
  - item: "or (b) playbook retired/renamed rollback-only"
    status: done
    note: "chose (a) over (b): kept functional for deliberate rollback behind the ack gate; not renamed/retired"
  - item: "decide whether litellm-ledger/kkmac-* units it manages still belong on idc03 or moved to idc02"
    status: done
    note: "ledger/-restart/-budget-watch = moved to idc02 (ssot.jobs.yml host:idc02, rendered units; idc03 retired); kkmac-admission-shim stays ACTIVE idc03, kkmac-ollama-tunnel stays disabled idc03 — unit files moved to ansible/files/idc03/user-units/ + registered in litellm-idc02-migration.yml"
  - item: "Verify: grep shows no live job/playbook path treats stacks/idc03/litellm/config.yaml as route truth"
    status: done
    note: "zero ssot.jobs.yml refs; tests + scripts all point at stacks/idc02; only ack-gated frozen deploy path remains"
```

## lessons

- A "disabled rollback" stack needs its deploy path marked AND gated —
  stack.yml status_note alone did not stop the trap; the
  `litellm_frozen_ack` assert makes accidental runs impossible while
  preserving the deliberate rollback path.
- Units that stay live on the old host (kkmac-* on idc03) must not keep
  canonical copies inside the frozen stack — move them to
  `ansible/files/<host>/user-units/` and register them in the LIVE
  converge playbook so the frozen playbook owns no live unit.
- Route-invariant tests pointed at a frozen config copy keep passing
  while testing dead truth — repoint tests at the canonical file when a
  stack freezes (consult-* expectations needed the 2026-12-18 OpenRouter
  repoint values).
- `stack.yml` `ledger:`-style plain scalars break on `key: value`
  colons — use `>-` folded scalars for multi-line notes.
