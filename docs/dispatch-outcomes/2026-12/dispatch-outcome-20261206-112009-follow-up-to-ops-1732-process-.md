# Dispatch outcome — takeout-nest-future-import-hardening

Card: `takeout-nest-future-import-hardening` (follow-up to OPS-1732,
process-google-photos-takeout-export-ext-7bb71b). Worktree:
`dispatch-wt-20261206-112009-follow-up-to-ops-1732-process-` on mn01.
No commits to master, no push, no deploy — codify + verify only.

## What changed

### Piece 1 — `tools/stage-packs.py` (new, 512 lines)
Scans `gdrive:Takeout/*.zip` vs `gdrive:takeout-nest/manifest/`
coverage (per-mode: a zip can need idx XOR med), emits `<zip>-idx` /
`<zip>-med` pack dirs in the exact pack.yml shape the 2026-12-04
session hand-generated, chains `takeout-index-barrier-N` /
`takeout-media-barrier-N` (new barrier requires previous barrier + new
packs), emits a `takeout-catalog-<ts>` pack gated on the previous media
barrier, and — once the newest media barrier is DONE — stages
`cls-<album>`/`bnd-<album>` packs for album dirs lacking manifests.
Idempotent (manifests + pack dirs are the ledger), `--dry-run` prints
the plan, `--no-albums` skips phase B. Verified live: 136 candidate
zips, 0 new packs needed, 136 covered; album phase correctly staged 27
packs for the 14 album dirs OPS-1732 never classified/bundled —
**not written** (see open items).

Edge cases handled that the inline original didn't: tiny-zip and
too-young-zip filtering (Takeout streams files into Drive), per-mode
gap detection, med packs gated on covering index barrier AND a fresh
catalog pack (dedup armed before any med run), and **slug-collision
disambiguation** — `album_slug()` is lossy for non-ASCII album names
(Thai-only titles collapse to `Google_Photos`/`root`), so manifest
slugs get a deterministic `-<h6>` suffix via new `--slug` flags on
classify.py/bundle-build.py, and pack names follow the existing
`cls-<last-comp-slug>` convention with ownership checks before reuse.

### Piece 2 — `tools/catalog-build.py` (new, 412 lines)
Builds `gdrive:takeout-nest/catalog/photos.db`: `photos` table PK
`content_hash` = sha1(content)[:8] (the `-hash8` filename suffix —
verified `IMG_3197-4c3853c3.MOV` → `4c3853c3`), album, taken_ts,
lat/lon, source_zip, slip_* fields joined from `classified/index/*.jsonl`
by hash; `albums` rollup; `slips` view conf>=0.7; also emits
`catalog/known-hashes.txt` (`hash8<TAB>size` per line). **Ran live:**
57s → 7,183 photos (9,547 extracted files − 2,364 multi-album merges),
25 albums, 338 slips >= 0.7, `index_joined=9547`,
`files_without_hash_suffix=0`. Artifacts verified in
`gdrive:takeout-nest/catalog/` (photos.db 3.1MB, known-hashes.txt
7,183 lines, stats-latest.json).

### Piece 3 — `tools/extract.py` `--skip-known`
Media pass computes sha1 h8 during write (hashing was already there for
the filename suffix — verified same algo), skips files whose `(hash8)
or (hash8,size)` is in the skip-list (default
`<store>/catalog/known-hashes.txt`, fetched via rclone; missing list =
dedup off, non-fatal), still counts them in `media_matched` for
coverage, reports `media_skipped_known` + `skipped_known_members` (cap
200) in the manifest. Zips that are 100% known still write their
`-media.json` manifest → pack artifact contract holds, nothing uploaded.

### Piece 4 — durable workers
5× `takeout-nest-pack-worker` entries in `docs/ssot/infrastructure/
ssot.jobs.yml` (idc02, idc03, con01, tony_dell, tony_omen),
`dispatch: systemd`, `every: 1m`, `timeout: infinity`, exec =
`/usr/bin/python3 %h/CascadeProjects/chaba/scripts/ada/nest-worker.py
--remote gdrive:takeout-nest --once`. Semantics match the transient
`while true; --once; sleep 60` loop: `--once` drains all claimable
packs per pass, `OnUnitActiveSec=1min` re-arms after each pass, and
elapses during a long pass drop harmlessly (oneshot can't double-run).
`render-jobs.py --check` → OK 342 jobs; units rendered under
`systemd/generated/<host>/` for all 5 hosts.

### Owed items
- **Data-tier declaration**: `Takeout` (cold-source, read-only input)
  and `takeout-nest` (warm tier) roots added to
  `docs/ssot/infrastructure/ssot.gdrive-roots.yml` with a full `layout:`
  block (manifest/, index/, classified/, extracted/, packs/, catalog/,
  bundles/, queue/, tools/).
- **Host hygiene**: `expected_absent: takeout-nest-worker.service`
  tripwires added on all 5 worker hosts in `ssot.audit.hosts.yml` —
  flags the transient ghost until disabled at install. Verified via
  ssh that exactly one transient unit runs per host (idc02/idc03/
  tony-dell/tony-omen), no stray timers. con01 SSH still
  publickey-denied — declared anyway per card, flagged UNVERIFIED in
  the job note.
- **Job report**: `docs/ssot/jobs/infrastructure/2026-12-06-takeout-nest-
  import-hardening.yml` — full change log, install steps, verification,
  open items, quarterly cadence runbook.

### Canonical tools home
All 5 tools live in repo `tools/` (previously only on
`gdrive:takeout-nest/tools/` — never committed). All uploaded to
gdrive so packs keep fetching working copies; docstring notes mark
repo as canonical.

## How to verify
- `gdrive:takeout-nest/catalog/` → photos.db + known-hashes.txt +
  stats-latest.json; `sqlite3 photos.db 'select count(*) from photos'`
  → 7183.
- `python3 tools/stage-packs.py --dry-run` → plan JSON, 0 writes.
- `python3 scripts/render-jobs.py --check` → OK; units in
  `systemd/generated/{idc02,idc03,con01,tony_dell,tony_omen}/
  takeout-nest-pack-worker.{service,timer}`.
- `systemctl --user list-units takeout*` on worker hosts → one
  transient `takeout-nest-worker.service` each (expected_absent now
  armed against it).

## Open items (operator decisions — documented in jobs doc)
1. **stage-packs real run**: dry-run shows 27 album packs pending for
   14 album dirs never classified/bundled (mostly Noble-park albums +
   2 Thai-titled). Writing them spends Gemini + bandwidth — left for
   Tony. `python3 tools/stage-packs.py` to execute.
2. **Install rendered workers**: per-host `render-jobs.py --install`
   then `systemctl --user disable --now takeout-nest-worker.service`.
   Not done — dispatch scope is codify+verify.
3. **con01 unverified** (SSH denied from mn01).
4. **mn01 has working gdrive:** but no worker declared (card listed 5
   hosts; transient fleet never included mn01).
5. bundle-build output dir uses raw last-path-component (not slug) —
   same-named albums in different parents could collide there;
   manifest slugs are protected by `--slug`, bundle dir is not.

## Notes / pre-existing drift surfaced (not mine, left alone)
- `render-jobs.py --host` rewrites ALL units for a host; it surfaced
  stale generated units (`idc03/ada-embed-bench.service`,
  `idc03/mddb-backup.service`, `tony_omen/chaba-mn01-sync.service`
  modified; `idc02/trip-wiki-refresh.*`,
  `idc03/memory-recall-ablation.*` untracked) — pre-existing
  ssot.jobs.yml↔generated/ drift, reverted/untracked, NOT included.

lessons:
- album_slug()-style filename slugs are lossy for non-ASCII names —
  Thai-only album titles collapse to `Google_Photos`/`root` and would
  silently clobber manifest/<slug>-*.json ledgers; disambiguate with a
  deterministic hash suffix and pass it through as an explicit --slug.
- `nest-worker.py --once` drains ALL claimable packs per pass (not one
  pack) — a rendered every:1m oneshot+timer is semantically equivalent
  to the transient `--once; sleep 60` loop; timeout:infinity is required
  because a drain pass over a fresh import runs for days.
- Pack-tooling that lived only on gdrive: (takeout-nest/tools/) silently
  never made it into git — OPS-1732's whole pipeline was uncommitted;
  check `gdrive:<store>/tools/` for canonical copies before assuming
  repo coverage.
- rclone `lsf --recursive --format p` + one batched `rclone copy` of a
  small manifest dir beats ~50 individual `rclone cat` calls by an
  order of magnitude when resolving per-file ownership on Drive.
