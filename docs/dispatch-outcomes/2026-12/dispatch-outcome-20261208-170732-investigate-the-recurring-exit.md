# Dispatch outcome — timer-alert-tony-omen-focus-dispatcher-overnight (2026-12-08)

## What was wrong

`focus-dispatcher-overnight.service` on tony-omen failed the 2026-12-08
03:00 run with `Result=exit-code`. Journal showed the pipeline aborting
at its SSOT validation gate:

```
Total files checked: 9183 / Valid files: 9182 / Total errors: 1
Validating: jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml
  ❌ Errors: YAML syntax error: while scanning a simple key ...
  could not find expected ':'  (lines 106-107)
[overnight] aborting: SSOT validation failed
```

Root cause: `docs/ssot/jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml`
(landed via c99d45cdbdf on 2026-12-07, dispatch 25691207-142049 on con01,
merged through 9369c278032) used multi-line **plain scalars** containing
colon-space sequences — `deploy.commits` items quoting commit subjects
like `"litellm: enable ..."`, and `lessons:` items containing literal
`': '` examples plus a trailing `steps:`. YAML reads `: ` as a mapping
indicator → parse error → `ssot-validate-all.mjs` exits nonzero →
overnight-focus-review.py aborts before running the dispatcher steps.

This is the **third recurrence** of the same failure class on this timer:
11-26 (two malformed job records), 12-06 (.yml-extension prose records),
12-08 (this file). Different file each time, same shared gate — one bad
job-trail .yml breaks the overnight pipeline on every synced host.

## What changed

- `docs/ssot/jobs/infrastructure/2026-12-07-litellm-cache-prod-enable.yml`:
  converted the two `deploy.commits` items and all four `lessons:` items
  to `>-` folded block scalars (literal text, immune to `: ` hazards).
  Prose content unchanged.
- `docs/ssot/jobs/infrastructure/2026-12-08-overnight-focus-litellm-yaml-fix.yml`:
  new job-trail record (context, root cause, verify gate, followups).
- Commit `4a7dfc75d7c` on `dispatch/20261208-170732-investigate-the-recurring-exit`.
  Pre-commit hooks passed (SSOT syntax + full validation + optimize gate).

## Verification (done-condition met)

Deployed the repaired file to tony-omen's `~/CascadeProjects/chaba`
(scp, md5-verified), then ran
`systemctl --user start focus-dispatcher-overnight.service`:

- `Result=success`, `ExecMainStatus=0`, `ActiveState=inactive`
- Run window 2026-12-08 17:12:34 → 17:17:29 +07 (~5 min)
- Journal ends `[overnight] completed`; `~/var/chaba/overnight-status.json`:
  all 9 steps rc=0, `status: success`, `exit_code: 0`
- File then restored to HEAD on omen (`git checkout --`) so the hourly
  chaba-repo-sync pulls the merged fix cleanly — same pattern as the
  2026-11-27 dispatch for this card.

Local check: `node scripts/ssot-validate-all.mjs` in worktree —
9331 files, Total errors: 0.

## Notes for the next reader

- Sibling card `fix-yaml-syntax-error-in-2026-12-07-lite-bc057e`
  (backlog, OPS-2093) tracks this exact file — this dispatch is its fix;
  it can close once this branch merges.
- Systemic gap worth a card: the per-file pre-commit SSOT check should
  have caught this, so the con01 dispatch worktree likely committed
  without hooks (no core.hooksPath / --no-verify). A full-tree
  ssot-validate in CI or pre-push would close the hole — noted in the
  trail doc's followups.
- Tonight's 03:00 timer run depends on this branch merging + omen's
  hourly repo-sync landing before then — expected well inside the window.

lessons:
- Multi-line plain scalars in YAML cannot contain ': ' anywhere — even inside quotes that are literal text; job-trail prose quoting commands/errors must use >- or |- block scalars (I reproduced the same bug in my own trail doc before catching it).
- python3 -c "import yaml; yaml.safe_load(...)" iterates parse errors faster than the batched validator — run it on any hand-edited SSOT yml before deploying to the failing host.
- systemctl --user start on a Type=oneshot unit blocks for the whole run — background the ssh and poll `systemctl show ... -p Result,ExecMainStatus` instead of waiting on the call.
- This timer-alert card has now recurred 4+ times, each a DIFFERENT malformed SSOT file tripping the same validation gate — the fix is always file-level; the durable fix is a full-tree validation gate on the commit path (see trail doc followups).
