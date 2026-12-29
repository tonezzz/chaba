# Dispatch outcome — remainder of ssot-jobs-yml-register-ada-memory-digest-e5873b

Card: `ssot-jobs-yml-register-ada-memory-digest-e5873b-spec-gap` (gen=1)
Branch: `dispatch/20261229-154149-remainder-of-ssot-jobs-yml-reg` — clean, up to date with `origin/master`, **zero commits** (verify-only).

## What was verified

The sole uncovered spec item — "DONE WHEN: entries merged to chaba master" —
is already satisfied. The prior dispatch's commit `26dc91494c4`
(`jobs(idc03): register ada-memory-digest + ada-memory-search-ledger (ADA-3052)`)
merged at close-out and is an ancestor of `origin/master` (HEAD `8aeeffab006`).

Full DONE-WHEN re-verified live on idc03:

- `docs/ssot/infrastructure/ssot.jobs.yml` — both entries present
  (lines 195–230; digest carries the `env:` MDDB_BASE_URL/PYTHONUNBUFFERED
  pins the prior dispatch documented as a deliberate spec deviation).
- `systemd/generated/idc03/ada-memory-{digest,search-ledger}.{service,timer}`
  — all 4 files committed and tracked in git.
- `python3 scripts/ops/jobs-render-drift.py` → `7 ok, 0 warn, 0 fail`
  (both `--repo-only` and `--hosts idc03`; host lane silent = clean).
- Installed units on idc03 `~/.config/systemd/user/` are **byte-identical**
  (`cmp`) to the committed renders for all 4 units.
- `systemctl --user`: both timers `enabled` + `active`;
  `ada-memory-digest.timer` next elapse Wed 2026-12-30 05:54 +07,
  `ada-memory-search-ledger.timer` next elapse Mon 2027-01-04 06:13 +07.

No code changes, no installs, no pushes were needed — the merge and the
idc03 install both already happened.

## spec_coverage

```yaml
spec_coverage:
  - item: "DONE WHEN: entries merged to chaba master"
    status: done
    note: "26dc91494c4 is ancestor of origin/master (verified via git merge-base --is-ancestor); entries live at ssot.jobs.yml:195-230"
  - item: "DONE WHEN: systemd/generated/idc03/{ada-memory-digest,ada-memory-search-ledger}.{service,timer} committed"
    status: done
    note: "All 4 files tracked in git on master (git ls-files)"
  - item: "DONE WHEN: scripts/ops/jobs-render-drift.py clean for idc03"
    status: done
    note: "--repo-only and --hosts idc03 both report 7 ok / 0 warn / 0 fail; installed units byte-identical via cmp"
  - item: "DONE WHEN: both timers active on idc03"
    status: done
    note: "systemctl --user: both enabled+active; digest next Wed 05:54, ledger next Mon 06:13 (+07)"
```

lessons:
  - "Spec-gap 'merged to master' remainders are often pure verification: the dispatch close-out merge satisfies them — check `git merge-base --is-ancestor <commit> origin/master` before writing any code."
  - "jobs-render-drift host lane stays silent on a clean host — pair it with a direct `cmp` of systemd/generated/<host>/<unit> vs ~/.config/systemd/user/<unit> for byte-level proof."
