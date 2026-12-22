# Dispatch outcome — omen exec checkout holds uncommitted devin-cli-summaries-prune job WIP

Card: `omen-exec-checkout-holds-uncommitted-dev-8bd317` (OPS-1835)
Date: 2026-12-06, host idc03, worktree `dispatch-wt-20261206-112522-omen-exec-checkout-holds-uncom`

## What I found

The card's premise was partially stale. Verified live on tony-omen via SSH:

- `docs/ssot/infrastructure/ssot.jobs.yml` on omen's exec checkout is **clean** —
  the +20-line dirty hunk no longer exists (a git-safe-pull autostash-pop reset
  had already restored it; checkout was 26 behind origin/master, sync healthy).
- The real leftover was the job *payload* as untracked files:
  `scripts/devin/cli-summaries-prune.py` +
  `systemd/generated/tony_omen/devin-cli-summaries-prune.{service,timer}` —
  sha256-verified **byte-identical** to unmerged branch
  `feat/devin-cli-summaries-prune` commit `3ed0063cc8d` (the documented
  intended resolution from the 2026-12-04 checkout-untangle job).
- Live units were absent — the 2026-12-05 drift remediation had removed the
  "orphan" timer because the job was not yet declared on master.

## What I changed

- Cherry-picked `3ed0063cc8d` onto this dispatch branch as `3538a478c30`
  (clean apply; no conflict with the batch-2 ssot.jobs.yml additions). Lands
  on master at dispatch close-out: job declaration + script + rendered units.
- Installed the units on tony-omen ahead of the merge (files already
  identical, declaration incoming): copied to `~/.config/systemd/user/`,
  `daemon-reload`, `systemctl --user enable --now
  devin-cli-summaries-prune.timer`.
- Wrote the trail doc
  `docs/ssot/jobs/infrastructure/2026-12-06-devin-cli-summaries-prune-landing.yml`
  (commit `748e6f064e3`, all pre-commit SSOT gates green).

## Verification (consumer proof, not just producer)

- `Persistent=true` caught the missed Sun 06:00 elapse and fired the service
  at 11:31:45 +07 — exit 0/SUCCESS in 14.4s:
  `summaries: 0 deleted (kept: {'young': 141})`, backups/logs 0, no
  MDDB-unreachable warning (MDDB guard path exercised).
- `systemctl --user list-timers`: next elapse **Sun 2026-12-13 06:00 +07**.
- `python3 scripts/render-jobs.py --check`: OK 339 jobs / 8 hosts; re-render
  of this job is byte-identical to the committed generated units.
- Post-merge convergence on omen: repo-sync updates ssot.jobs.yml (no local
  mod to conflict) and safe-pull's untracked-collision resolution drops the
  identical local files — checkout becomes clean for this job.

## Follow-ups (not done, noted on card + trail doc)

- `origin/feat/devin-cli-summaries-prune` is redundant after this merges
  (cherry-pick, not merge — `--merged` won't flag it); safe to delete.
- omen still has unrelated ` M docs/ssot/jobs/kanban/2026-12-06-lesson-qc.yml`
  — routine autostash territory, out of scope.

## How to verify

- On omen: `systemctl --user list-timers devin-cli-summaries-prune.timer`
  and `journalctl --user -u devin-cli-summaries-prune.service --since today`.
- In repo: `grep -n "devin-cli-summaries-prune" docs/ssot/infrastructure/ssot.jobs.yml`
  and `python3 scripts/render-jobs.py --check`.

lessons:
- Card notes go stale fast on exec checkouts — always re-verify live state (ssh host, git status) before acting on a "dirty checkout" card; the risky hunk had already self-resolved.
- Untracked files byte-identical to an unmerged branch are the real residue — sha256-compare against the branch before deciding whether safe-pull will absorb them.
- `systemd-analyze`-style NEXT="-" right after `enable --now` on a Persistent timer is normal — the catch-up elapse fires within seconds; check the .service journal for proof.
- docs/ssot/jobs/*.yml trail docs must be valid YAML with a `title:` field or the husky pre-commit gate rejects them — the older pseudo-markdown job docs are grandfathered, new ones are not.
