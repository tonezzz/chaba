# Dispatch outcome — service-retirement-env-drift-check

Card: `service-retirement-env-drift-check-7e3d35` (SEC-3055)
Branch: `dispatch/20261222-185337-when-a-service-unit-is-retired`
Date: 2026-12-22

## What changed

The card's gap: `ssot.audit.hosts.yml expected_state` proves a unit is in
its declared state but nothing checks who still *points at* it — the
bankq drift (ada-bankq-student retired while `ADA_BANKQ_ROUTER_*` kept
rendering into 3 env slots → every memory_search hit dead :8791, fixed
at source by 683067f6f75) is the canonical miss.

Chose the "retire-service checklist + grep tool" candidate over extending
`audit-hosts.py`: the audit is a remote-probe differ with no declared
unit→env-var link; wiring consumer checks into every audit run would need
new SSOT schema + vault decrypt + per-host ssh, and would false-positive
on legitimately-inactive units (warm standbys keep references by design).
The drift matters at retirement *time*, when the operator knows the
port/env-prefix — a tool + checklist covers the same surfaces exactly
then. Reasoning recorded in the job doc.

Deliverables:

- `scripts/retire-service-check.py` — greps ALL consumer surfaces for a
  retired/repointed unit's name/port/env-prefix:
  - repo: `git grep -F -i` over tracked files, bucketed into
    `secrets-config` (host_vars plaintext env slots), `ssot.jobs`
    (env_file consumers), `code` (env defaults/URLs), `docs`,
    `reference` (backups/, data/, dispatch-outcomes, */archive/*);
  - `vault.yml`: decrypted in-memory via ansible DataLoader, reports
    KEY PATHS only (`secrets_vault.<slot>.vars.<KEY>`), values never
    printed; skipped gracefully without the vault password;
  - `--host`: ssh-greps live `~/.config/secrets/**`, returns env KEY
    names + value class (`off|set|addr|commented`) — never values;
    `.bak`/`_attic` hits bucket as `live-env-archive`;
  - all-digit terms (ports) get boundary matching (`:8791` hits,
    `0.0018791` inside CSV floats does not); unit names expand to
    case/separator variants; `--deep` adds name-token derivation;
    `--strict` exits 1 on actionable-surface hits; `--repo`, `--json`.
- `docs/kb/host-hygiene-rules.md` — R2 extended with the "Retirement
  consumer-grep" checklist: the four spec surfaces, the invocation, and
  the rule that actionable surfaces must be clean or deliberately `off`
  before close.
- `docs/ssot/jobs/infrastructure/2026-12-22-service-retirement-env-drift-check.yml`
  — decision record + verification + residual findings.

## Verification

Re-ran the bankq case end-to-end:
`retire-service-check.py ada-bankq-student.service --term BANKQ --term 8791 --host idc03 --strict`

- `secrets-config`: 0 hits — declared-source fix (683067f6f75) holds.
- `vault-declared`: 0 hits for bankq terms; independently verified the
  pass works with a known-present term (`litellm` → 103 key-path hits
  across con01/idc02/idc03 vaults, zero values emitted).
- `ssot.jobs`: 1 hit — `yt-live-api :8791` (different service sharing
  the port number; judged benign, exactly the kind of hit the tool is
  meant to surface for human review).
- `code`: hits are historical bankq-corpus/bench references +
  vi-skill-eval-door :8791 (different service) — attributable via the
  `[term]` label on every hit.
- `live-env` (idc03): 9 hits, all `ADA_BANKQ_ROUTER_MODE=<redacted:off>`
  (deliberate end state, confirmed directly: value is `off` with an
  explanatory comment) + commented-out URL lines.
- `live-env-archive`: 33 hits in `.bak-*`/`_attic-*` files — correctly
  segregated so they can't fail `--strict` forever.
- `--strict` rc=1 as designed (actionable hits remain for review).

Unit-level checks: term derivation, digit-boundary matcher (12 cases),
bucket mapping (12 paths) all pass; `ast.parse` + `yaml.safe_load` clean.

## Residual findings (not fixed here)

- `docs/ssot/infrastructure/ssot.secrets.catalog.yml` still lists
  `ADA_BANKQ_ROUTER_{MODE,URL}` in the ada-chaba.env key-names note —
  machine-owned ("do not hand-edit: regenerate from a triage report"),
  needs a secrets-catalog re-triage run. Metadata only, not a render
  source; not blocking.
- Port terms are inherently ambiguous when numbers are reused across
  hosts (8791 = bankq-student@idc03-localhost, yt-live-api@omen,
  vi-skill-eval@dell). Tool reports file:line+term for judgment.
- Consumer code in other repos (ada-voice env defaults) needs a second
  run via `--repo` — documented in the checklist.

spec_coverage:
  - item: "grep ALL consumer surfaces before closing: (1) ansible/inventory/host_vars/*/secrets-config.yml + vault.yml env slots"
    status: done
    note: "secrets-config bucket via git grep; vault.yml decrypted in-memory, key paths only (verified: 0 bankq hits post-fix, 103 litellm key-path hits prove the pass works)"
  - item: "(2) ~/.config/secrets/*.env on hosts"
    status: done
    note: "--host N ssh-greps live env files, values redacted to key names + off/set/addr/commented class; verified live on idc03"
  - item: "(3) ssot.jobs.yml env_file consumers"
    status: done
    note: "ssot.jobs bucket greps ssot.jobs.yml (env_file + exec lines); other ssot.* in ssot-other bucket"
  - item: "(4) code env defaults"
    status: done
    note: "code bucket covers scripts/apps/stacks/ansible/systemd/mcp/web/edge/tools/workflows/infra/docker/etc; --repo supports other checkouts (ada-voice)"
  - item: "Candidate fix: extend audit-hosts or add a retire-service checklist line"
    status: done
    note: "delivered stronger variant: dedicated scripts/retire-service-check.py + R2 checklist block in host-hygiene-rules.md; audit-hosts extension evaluated and rejected (no declared unit->env link, FP risk on warm standbys) — rationale in job doc"

lessons:
  - git grep -e patterns must precede the `--` pathspec separator — `-e` after `--` is parsed as a path.
  - ssh remote argv gets re-split by the remote shell — send scripts+JSON terms via stdin (`ssh host python3 -`) and embed terms with repr(), never as argv.
  - ansible-vault host_vars decrypt fine in-memory via DataLoader + ~/.config/secrets/ansible-vault-password — grep key PATHS only, never values.
  - Live ~/.config/secrets contains .bak/_attic quarantine dirs that legitimately retain old vars — bucket them as archive or --strict gates can never pass.
  - Port-number terms collide across hosts/services (8791 used by 3 different units) — boundary-match digits and expect human judgment on hits.
