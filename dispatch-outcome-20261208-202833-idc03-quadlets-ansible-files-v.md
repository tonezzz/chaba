# Dispatch outcome — idc03-quadlet-dual-canonical-divergence (OPS-2071)

## What was found

Verified live on idc03 (all 20 `~/.config/containers/systemd/*.container`
pulled and diffed): the card's claim "live matches stacks/, NOT
ansible/files" was only half true. The dual-canonical divergence was
**bidirectional**:

- `ansible/files/idc03/containers/{trade-api,yomi-api}.container` — stale
  OPS-1929 hand-unit reconstructions. A converge run would have flipped
  live to: wrong env path (`~/.config/yomi/yomi-api.env`,
  `~/CascadeProjects/trade/.env` vs live `~/.config/secrets/*.env`),
  added tailscale-serve ExecStartPre/ExecStopPost hooks, yomi memory
  limits, different Restart policy.
- `stacks/idc03/mddb/mddb.container` — stale: still had embeddings ON;
  live (and ansible/files) carry the 2026-12-07 embeddings-off fix
  (commits bafa0e1/d9af242, applied live ~12:00 same day).
- `stacks/idc03/mddb-cms/mddb-cms.container` — stale: GOMEMLIMIT=2000MiB
  vs live/ansible 1500MiB.
- `chaba-postgres.container` — comment-only drift.

Repo-internal check across the whole fleet: divergence was **idc03-only**;
every other host's ansible mirror already agrees with its stacks
canonical.

## What changed (commit 04e0f33aadc on dispatch branch — not pushed)

- `ansible/files/idc03/containers/{trade-api,yomi-api,chaba-postgres}.container`
  := stacks canonicals (literal copies).
- `stacks/idc03/mddb{,-cms}/*.container` := ansible/live content
  (embeddings-off block + GOMEMLIMIT=1500MiB).
- `scripts/ops/quadlet-catalog-audit.py`: new `mirror_divergence()` pass —
  every `ansible/files/<host>/**/*.container` with a `stacks/<host>/` or
  `stacks/services/` canonical must `norm()`-match it; reported as
  `MIRROR-DIVERGED` in text+JSON output and folded into the deduped
  `/inbox` signature (state file gains a `mirror` key).
- `ansible/playbooks/container-quadlet-converge.yml`: header declares
  stacks/ = canonical catalog, ansible/files = deploy mirror that must
  stay in sync.
- Job record: `docs/ssot/jobs/infrastructure/2026-12-08-idc03-quadlet-dual-canonical-sync.yml`.

## Verification

- Repo copies now byte-identical between ansible/files and stacks/ for
  all 5 files; both norm()-equal live on idc03.
- Converge dry-run equivalent: 0 files would change live (norm level).
- `mirror_divergence()` unit-tested: returns `[]` post-sync, correctly
  flags the pre-fix HEAD content.
- Pre-commit SSOT gates passed on commit.
- **No live changes were made** — repo-only sync; idc03 untouched.

## Notes for reviewer

- The audit script change takes effect on idc03's served checkout
  (`~/CascadeProjects/chaba-tony-dell`) after merge + repo-sync; first
  run posts at most one inbox note if the mirror set is non-empty.
- Remaining catalog gaps (con01/tony-omen tei-*/n8n UNKNOWN quadlets)
  are unrelated and unchanged.

lessons:
- Card brief "live matches stacks" was half-true — verify EVERY diverged file against live; mddb + mddb-cms had already moved past the stacks canonicals.
- The daily audit only surfaced live-vs-canonical DRIFT (never inbox-noted) and had no repo-mirror check — that invisibility is what let OPS-1929 vs OPS-1935 diverge for 2 days.
- norm() comment-stripping hides comment-only drift; prefer byte-identical mirror copies so future diffs stay meaningful.
- `ansible/files/<host>/<svc>.container` at host ROOT is deployed by service-specific playbooks (e.g. mddb-ops-maintenance.yml), not converge — mirror glob covers it anyway.
