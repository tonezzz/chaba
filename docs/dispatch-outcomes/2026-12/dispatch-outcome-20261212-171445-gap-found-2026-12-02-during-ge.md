# Dispatch outcome — secrets-subdir-env-vault-gap (attempt 4: strand landing + re-verify)

Date: 2026-12-12 · Worktree: dispatch-wt-20261212-171445-gap-found-2026-12-02-during-ge · Host: idc02

## What this run was

Not a re-implementation — a strand-landing + live re-verification. The card's
substantive work landed on master via attempt-2's merge `fda94a4c`
(2026-12-05); attempt-3 resolved the merge-sweep conflict by merging the
stranded attempt-1 head but its branch `dispatch/20261206-101817-...`
(head `7dbc273d42a`) was itself never merged — 2026-12-08 triage left the
card in review noting "work exists but is STRANDED".

## What I found (verified on current master `af62a0acb8f`)

- Role subdir-slot support present: `ansible/roles/secrets/tasks/main.yml`
  validates `secrets_dir`-relative names (rejects `..`, absolute, empty
  segments), creates parent dirs 0700 on apply, writes files 0600; consumer
  restart logic unchanged.
- `ansible/inventory/host_vars/idc03/vars.yml` declares all 4 subdir slots:
  `tony-ha/backend.env` (9 consumers), `ada-ha/backend.env`,
  `kk-ha/backend.env`, `michael-ha/backend.env` — plus the lane
  `keys.json` files (lines 223-239), which the 12-05 job doc listed as
  residual; that residual has since been closed by follow-up work.
- `secrets-config.yml` carries the non-secret flag vars; vault entries
  proven live by the converge run below (`vault_backed=True` comes from
  decrypting vault.yml during the play).
- `verify-llm-keys.yml` undeclared-file scan recurses subdirs (skips
  quarantine dirs).
- Job doc `docs/ssot/jobs/security/2026-12-05-secrets-subdir-env-vault.yml`
  on master records method, per-key classification, and the rotation
  round-trip proof.

## What changed (this branch)

- Merge commit `c8caaea5d66` merging `origin/dispatch/20261206-101817-...`
  (`7dbc273d42a`) into this dispatch branch. Three-dot delta was exactly 3
  docs files, all new paths — clean ort merge, zero conflicts. Once this
  branch lands, the stranded head is an ancestor of master: landed by
  construction, same trick attempt-3 used.
  - `dispatch-outcome-20261205-070915-*.md` (attempt-1 outcome)
  - `dispatch-outcome-20261206-101817-*.md` (attempt-3 outcome)
  - `docs/ssot/jobs/security/2026-12-06-secrets-subdir-env-conflict-resolution.yml`
- This outcome doc.

## Verification

- `scripts/ansible-run.sh playbooks/secrets-converge.yml --check --diff
  --limit idc03` run live from this worktree (idc02 controller, vault
  password present): `idc03: ok=6 changed=0 failed=0`; zero DRIFT/MISSING
  across all slots. All 4 subdir slots audit
  `mode=0600 | vault_backed=True | config_backed=True`:
  - `tony-ha/backend.env` — 9 consumers (ada-ha-tony, ada-line-relay,
    ada-memory-distill, ada-retention-{kk,michael,tony}, ada-tg-relay,
    mddb-memory-standard, ops-health-report)
  - `ada-ha/backend.env` — ada-ha-ada.service
  - `kk-ha/backend.env` — ada-kk.service, ada-tg-relay-kk.service
  - `michael-ha/backend.env` — ada-ai-kraut.service, ada-tg-relay-mn.service
- Card "done when": tony-ha/backend.env vault-backed ✓ (live audit),
  converge --check audits it ✓ (re-verified today on current master),
  rotation round-trips vault→host→restart without manual edits ✓ (proven
  2026-12-05 via ADA_CONVERGE_PROBE add/remove, job doc
  `2026-12-05-secrets-subdir-env-vault.yml`; role restart logic unchanged
  since — verified by reading tasks/main.yml).

## How to verify

- After merge-sweep lands this branch:
  `git merge-base --is-ancestor 7dbc273d42a origin/master` → true.
- Re-run the audit: `scripts/ansible-run.sh playbooks/secrets-converge.yml
  --check --limit idc03` → 4 `*/backend.env` slots `vault_backed=True`.

lessons:
- A dispatch branch stranded by a failed auto-merge can be landed by a
  later dispatch simply merging the old remote head — when the three-dot
  delta is docs-only, the merge is clean and the old head becomes an
  ancestor of master ("landed by construction").
- `git diff A B` (two-dot) on an old dispatch branch shows thousands of
  unrelated files — always use three-dot (`A...B`) or `merge-base` to see
  what the branch itself actually changed.
- secrets_slots subdir support got reused beyond env files: lane
  `keys.json` files are now declared slots too — check host_vars before
  assuming a residual from an older job doc still stands.
