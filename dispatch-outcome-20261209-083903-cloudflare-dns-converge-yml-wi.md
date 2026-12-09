# Dispatch outcome — cloudflare-dns-converge drift detection (OPS-2121)

## What changed

Commit `4589dbf5f1e` on `dispatch/20261209-083903-cloudflare-dns-converge-yml-wi` (5 files, +215):

1. **`ansible/playbooks/cloudflare-dns-converge.yml`** — added an "Emit drift-audit verdict" debug task that prints the canonical `DRIFT-AUDIT playbook=cloudflare-dns-converge.yml host=<h> drift=yes|no detail=...` line converge-check.py parses. `drift=yes` iff `to_create`/`to_update` is non-empty (same condition the playbook's own post-apply assert enforces). `unmanaged` live records appear in `detail` but do NOT flip drift — the play never deletes, so unmanaged is a codify-or-retire review note visible in the job log, not converge drift. Also added an assert enforcing the documented-but-never-checked `-e card_id=<id>` requirement on real applies (skipped under `--check`).

2. **`scripts/ops/converge-check.py`** — registered `("playbooks/cloudflare-dns-converge.yml", "idc03", "cf_dns_apply")` in CONVERGES (idc03 = cfat_ token host / play default target) and added the playbook to DIGEST_ONLY_PLAYBOOKS: a real apply mutates live edge DNS via CF API `uri` POST/PUT — side effects `--check` cannot see — so drift is detected, carded and consult-advised but never auto-applied. Repair stays manual via `ansible-run.sh ... -e cf_dns_apply=true -e card_id=<id>`.

3. **`docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`** — `playbook_registry` entry so the locate step can discover the play (second item in the conformance verdict).

4. **`tests/ops/test_converge_check.py`** — new `CloudflareDnsConvergeTests` (4 tests): pair registration + DIGEST_ONLY membership, both apply paths blocked (`classify_apply` + `consult_apply_safe`), exactly one DRIFT-AUDIT task whose Jinja template renders to a `DRIFT_RE`-parseable line with correct yes/no, fixture-row `digest_only` flag.

5. **`docs/ssot/jobs/infrastructure/2026-12-09-cloudflare-dns-converge-check-wiring.yml`** — job trail per workflow step 9.

## Result

The governed surf-thailand.com zone now gets daily scheduled drift detection via `ansible-converge-check.timer` (tony-dell, 07:17). Under `--check --diff` the play performs only read-only CF API GETs (`check_mode: false` uri tasks); POST/PUT stay triple-gated (`cf_dns_apply` + `not ansible_check_mode` + `card_id` assert). First live signal lands on the next scheduled run after this merges to the served checkout.

## How to verify

- `python3 -m unittest tests.ops.test_converge_check` → 48 tests OK.
- On tony-dell after merge: `cd ~/CascadeProjects/chaba/ansible && ansible-playbook -i inventory/hosts.yml playbooks/cloudflare-dns-converge.yml --limit idc03 -e cf_dns_apply=true --check --diff` — expect a `DRIFT-AUDIT ... drift=no|yes` line and changed=0.
- Next morning: `converge-digest-idc03` card reflects the new pair; job stdout shows the detail column.

## Notes / decision flagged

- **unmanaged semantics**: kept `drift=` = create/update only (matches the post-apply assert). If uncodified live records should card daily, flip the `drift=` expression to include `cf_diff.unmanaged | length > 0` — flagged in card comms for Tony's call.
- mn01 (dispatch host) has no ansible-playbook — verification was yaml.safe_load + jinja2 template render + mocked `run_check` parse, not a live `--check` run.
- `ssot-validate-all.mjs` reports 2 pre-existing YAML errors in unrelated job files (`jobs/ada/2026-12-09-ada-memory-search-mddb-timeout.yml`, `jobs/home-assistant/2026-12-09-sw-file-cache-upstream-issue.yml`) — not touched by this change.

lessons:
- converge-check detects drift two ways: DRIFT-AUDIT verdict lines OR changed tasks under --check --diff; API-diff playbooks like cloudflare-dns-converge produce zero changed tasks, so they MUST emit a DRIFT-AUDIT debug line to be visible.
- verdicts[-1] wins in converge-check — emit exactly one DRIFT-AUDIT line per play, and keep `detail=` on a single line free of double quotes.
- Documented apply gates can drift from enforced gates: the playbook header claimed card_id was required but no task checked it — worth asserting when wiring a playbook into a detection loop.
- tests/ops/test_converge_check.py's DigestOnlySurfaceTests pattern (pair registration + both apply paths blocked + fixture flag) is the template for registering any new digest-only surface.
