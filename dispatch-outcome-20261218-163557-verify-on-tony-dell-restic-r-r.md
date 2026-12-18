# Dispatch outcome — gdrive-s2g-mirror-copies-only-latest-sna-ab6210

Card: `gdrive-s2g-mirror-copies-only-latest-sna-ab6210` (OPS-2410)
Branch: `dispatch/20261218-163557-verify-on-tony-dell-restic-r-r`
Commit: `8d46b289ffe` — 3 files, +86/-25

## VERIFY result (spec step 1)

Confirmed and extended on tony-dell (restic 0.18.1, rclone gdrive remote):

- `restic -r rclone:gdrive:chaba-restic/tony-dell snapshots` → **5 snaps**:
  1 `critical` (2026-12-13, 870MiB — now 5 days stale) + 4 `lab`
  (12-15..12-18). **No `home`, no `sda5-archive`** — the ~66GiB weekly
  home tier still never leaves sdb, as the card claimed.
- **New regression found:** since the `lab` tier went live 2026-12-15,
  the mirror's plain `copy latest` resolves to the lab snap
  (04:30 > critical 03:30), so daily **critical** mirroring silently
  stopped. Gdrive's newest critical is 12-13.
- Repo on gdrive is only 1.3GiB (heavy dedup). Drive quota: 5.0TiB total,
  **3.5TiB free** — option (a) headroom is fine. First home copy is a
  one-time ~66GiB upload; steady state is weekly deltas only
  (`restic copy` is idempotent per source snapshot and pack-deduped —
  both verified).

## Restic semantics proven on scratch repos (0.18.1)

- `copy --from-repo SRC --tag T latest` resolves `latest` **within** the
  tag filter; re-copying an already-mirrored snap is a **no-op** (no
  duplicate snapshot in dst).
- Untagged `forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6`
  keeps only the **newest snap per day/week/month bucket across all
  tags** — lab@04:30 evicts critical@03:30, and Sun-02:00 home loses
  every bucket to same-day lab/critical. Per-tag forget is mandatory.
- `forget --tag T` scopes both selection and removal to tag T (other
  tags untouched — verified via --dry-run).
- `--tag a,b` (comma) means **AND**; repeated `--tag a --tag b` means
  OR. (Comma form matched zero snaps in test — trap avoided.)
- `restic prune` works standalone; forgets without `--prune` + one
  final `prune` = same end state, one index rebuild instead of three.

## What changed (option a implemented)

`scripts/ops/restic-gdrive-mirror.sh`:
- s2g leg spec gains optional 4th field `copy_tags` (comma-sep).
  `tony-dell|/dell-backup/restic|restic-dell.env|critical,lab,home`.
- Tag legs run `copy --from-repo src --tag <t> latest` per tag (skips
  cleanly when a tag has no snaps yet), then `forget --tag <t>
  $RESTIC_GDRIVE_FORGET_ARGS` per tag, then a single `prune`.
- Untagged legs (fleet s2g, all g2s) unchanged: `copy $COPY_SPEC` +
  `forget --prune`.
- `parse_leg_specs`, CHECK_LEGS build, `repo_leg`, preflight
  `report_repo_leg` all handle the optional 4th field (a 3-var `read`
  would have swallowed `|tags` into envf — fixed everywhere).

Docs: `ssot.jobs.yml` restic-gdrive-mirror note + `docs/kb/
restore-runbook.md` tier map/S2G section updated (runbook already
claimed critical+home reached gdrive — now actually true).

## End-to-end verification (on tony-dell, real gdrive backend)

- `--preflight` with the new script: all legs parse, `copy_tags=
  critical,lab,home` shown, all env files resolve — OK.
- Live run against real `rclone:gdrive:` with throwaway slug `rt-test`
  (tiny 3-tag src repo): leg init'd dst, copied all 3 tags, per-tag
  forgets kept all 3, prune clean, rc=0. Re-run: still exactly 3 snaps
  (idempotent). Test repo purged afterwards; /tmp artifacts removed.
- Live unit runs `~/CascadeProjects/chaba/scripts/ops/...` (exec
  checkout) — deploys automatically via chaba-repo-sync after merge.
  The ansible-installed `~/.local/bin/` copy is a stale older rev
  (pre-existing drift; live unit doesn't use it — next ansible apply
  refreshes).

## Expected first production run (tonight 06:45 +07)

- critical-latest (~870MiB) + lab-latest (already mirrored → no-op) +
  **home-latest 489d8ab5 (65.9GiB, first upload)** then forgets+prune.
- Retention per tag on gdrive: keep-daily 7 / weekly 4 / monthly 6 —
  home lands ~4 weekly + ~6 monthly dedup'd snaps ≈ tens of GiB repo
  growth, far inside the 3.5TiB free.
- `sda5-archive` tag (one-off 79.7GiB snap, 2026-11-18) deliberately
  NOT mirrored — stays sdb-only; card it separately if wanted.

## How to verify after merge+sync

```
ssh tony-dell 'set -a; . ~/.config/secrets/restic-dell.env; set +a;
  ~/.local/bin/restic -r rclone:gdrive:chaba-restic/tony-dell snapshots --compact'
# expect critical+lab daily AND home (Sun) tags present;
# journalctl --user -u restic-gdrive-mirror.service for copy-home line
```

lessons:
- restic forget keep-daily/weekly/monthly keeps only the NEWEST snap per bucket across ALL tags — multi-tier repos MUST forget per-tag (`--tag t` scopes both keep-selection and removal; repeated --tag flags OR, comma means AND).
- `restic copy --tag T latest` resolves latest within the tag filter and is idempotent per source snapshot — safe for nightly per-tag mirror legs.
- Plain `copy latest` silently starves whichever tier doesn't run last — tony-dell's lab@04:30 killed critical@03:30 gdrive mirroring for 3 days before anyone noticed; verify-by-surface on the DEST repo, not the producer.
- Dispatch worktree ssh+restic probes against live gdrive repos are safe read-only verification; throwaway slug repos (rt-test) give full end-to-end coverage without touching prod repos — purge after.
