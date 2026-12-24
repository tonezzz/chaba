# Dispatch outcome — lab-job-output-csvs-vs-repo-sync-recover

## What changed

Implemented **option B** (preserve-and-reapply) in `ansible/playbooks/repo-sync-recover.yml`:

- New play var `repo_sync_preserve_paths` — git pathspecs for tracked files that scheduled jobs mutate in place on exec checkouts. Defaults cover the verified members of the class:
  - `experiments/gold-thb-usd-causality/data/` (collect.py / analyze.py / score_window.py daily appends + rewrites)
  - `stacks/web/public/apps/ha/ssot.ui.ha.yml` (network-scan-tony → build-ha-devices-ui.py, every 15m)
  - `stacks/web/public/apps/tony-live/ssot.ui.tony-{family,live}.yml`, `stacks/web/public/apps/focus/data/decision-tree.json` (same generated-UI family)
- The recover task now captures `git diff HEAD --binary` restricted to those paths **before** cutting the rescue branch (`<host>/wip-preserve-<epoch>.patch` + `preserve-paths.txt` in the report dir), and after the pull (ff-only or git-safe-pull) re-applies it via a fallback chain: `git apply` → `git apply --3way` → wholesale `git checkout <rescue-branch> -- <paths>` + unstage. Result JSON gains `preserve_reapplied: true|"rescue-branch"|false`. Re-apply also runs on pull-failed, since the checkout still sits on the old master.
- Non-preserved WIP behavior is unchanged: still committed to `rescue/<host>-wip-<epoch>` and reverted live.

Runbook/decision doc: `docs/ssot/jobs/infrastructure/2026-12-15-repo-sync-recover-preserve-job-outputs.yml`.

## Prior-attempt failure

Both 2026-12-13 attempts died on provider rate-limiting before producing work (zero commits). This run landed the deliverable.

## Verification

- `ansible-playbook playbooks/repo-sync-recover.yml --syntax-check` — PASS. Bring-up surfaced two real parser gotchas, both fixed: bash `${#arr[@]}` length expansion contains a `{#` sequence jinja2 reads as an unclosed comment (→ "unbalanced jinja2 block or quotes"), and an apostrophe in a shell comment unbalances ansible's quote counting. The merged script avoids both (gates on `-s preserve-paths.txt` instead of array length).
- Scratch-repo simulation of the exact script sequence (bare origin, exec checkout behind+dirty, upstream commit, ff-only):
  - Clean case: fresh CSV rows and `ui-v2` survived the ff; non-preserved `app.py` WIP correctly reverted; preserved files left unstaged-dirty as before.
  - Conflict case (upstream appended to the same CSV): plain apply failed → rescue-branch fallback restored the freshest local rows; no conflict markers.
- Live verification path: next `recover=true` run on an exec checkout will show `preserve_reapplied` in `reports/ansible-benchmark/repo-sync-recover/<host>.yml`, and `git status` on the exec checkout keeps the preserved paths modified while other WIP stays clean.

## Not done / notes

- No deploy: the playbook change takes effect on the next ansible-repo-sync-recover run (idc02 systemd units); no unit changes were needed.
- `-e repo_sync_preserve_paths='[...]'` overrides/extends the default list per run.

lessons:
- ansible `shell:`/`script:` blocks are jinja2-templated AND quote-counted: bash `${#arr[@]}` (`{#` = jinja comment opener) and stray apostrophes in comments both fail with "unbalanced jinja2 block or quotes" — gate on file existence (`-s`) instead of array length.
- repo-sync-recover's wip-behind rescue reverts ALL tracked dirty files on exec checkouts to the last committed snapshot — any tracked job-mutated path needs a `repo_sync_preserve_paths` entry or it will snap back after every recover.
- `git apply` → `git apply --3way` → `git checkout <rescue-branch> -- <paths>` is a workable fallback chain for re-applying rescued diffs over a fast-forwarded tree; the rescue branch is the safety net for every step.
