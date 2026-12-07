# Dispatch outcome — ha-pwa-workbox-cache-cap (HOM-2012)

## What was found

The card offered three options; two were already covered before this
dispatch:

- **Root cause (option c) — DONE upstream-track**: the 21G bucket is a
  verified HA frontend bug — the catch-all `file-cache` workbox route in
  `src/entrypoints/service-worker.ts` has `maxAgeSeconds` but no
  `maxEntries` and caches cross-origin responses (map tiles, camera/media
  embeds). Already filed as card `ha-frontend-sw-file-cache-crossorigin`
  with a ready-to-paste GitHub issue body (needs a lane with GH API
  access — no token on hosts).
- **Reactive sweep (option b, partial) — already shipped**: PR #328
  (f904ae9) added a Chrome Service-Worker CacheStorage probe+sweep to
  `ansible/playbooks/disk-remediate.yml` (>5GiB total + apply + >7d-age
  gate). But it only runs when someone invokes the playbook during disk
  pressure — nothing bounded the cache *between* incidents.

**The actual gap**: no *scheduled* job kept CacheStorage under a
threshold — exactly the card's DONE WHEN ("a sweep job keeps
CacheStorage under threshold").

## What changed (commit 07bd7645d1e on dispatch branch)

- **`scripts/ops/chrome-sw-cache-gc.py`** (new) — scheduled GC mirroring
  `nest-worker-gc.py` conventions:
  - Discovery is signature-based: any `*/Service Worker/CacheStorage`
    under `~/.config` and `~/Library/Application Support`, at both flat
    (`google-chrome/Default`) and vendor-nested (`BraveSoftware/
    Brave-Browser/Default`) depths — future browsers covered without a
    hardcoded list; non-browser dirs never contain the path.
  - Policy: total ≤ `CHROME_SW_CAP_GIB` (5, matching
    `disk_chrome_sw_cap_gib`) → report only. Over cap → phase 1 deletes
    files older than `CHROME_SW_AGE_DAYS` (7, matching
    `disk_chrome_cache_age_days`), then phase 2 deletes oldest-first
    until under cap — pure age-based sweeping cannot bound a cache whose
    entries are all fresh.
  - Guards: leveldb index files/dirs (`index`, `index-dir`) never
    deleted (missing blob = cache miss; missing index = corruption);
    files <`CHROME_SW_MIN_AGE_H` (1h) never deleted; symlinks and
    outside-root resolves skipped; empty dirs pruned bottom-up.
    Reports → `reports/chrome-sw-cache-gc/{latest.json,stats.jsonl}`
    with per-origin-dir byte breakdown (`top_origins`).
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — `chrome-sw-cache-gc`
  entries for `tony_dell` + `tony_omen`, `OnCalendar
  00,06,12,18:10 Asia/Bangkok` (same cadence as nest-worker-gc),
  persistent, 10m timeout, `condition_path` on the script.
- **`systemd/generated/{tony_dell,tony_omen}/chrome-sw-cache-gc.{service,timer}`**
  — rendered via `render-jobs.py --ids chrome-sw-cache-gc`.
- **`docs/runbooks/disk-pressure-ansible-remediate.md`** — SW sweep row
  now points at the scheduled job.
- **`docs/ssot/jobs/infrastructure/2026-12-07-chrome-sw-cache-gc.yml`**
  — decision/runbook trail.

## Verification

- Fixture tests (`/tmp/chrome-fixture`): under-cap → zero deletes;
  over-cap → phase1 removed >7d files, `index-dir` leveldb preserved;
  tight cap → phase2 oldest-first trimmed to cap; vendor-nested Brave
  layout discovered; absent roots → clean no-op.
- Live run on mn01 (this host): found a real CacheStorage root,
  0.42GiB / 2333 files → `under-cap`, zero deletes.
- `render-jobs.py --check`: OK 394 jobs, 8 hosts; `systemd-analyze
  calendar` validates the OnCalendar expression; pre-commit SSOT
  validation passed on commit.

## Result / how to verify

Cache regrowth is now bounded by a scheduled sweep: 6-hourly on
tony_dell + tony_omen, CacheStorage total is trimmed to ≤5GiB (age pass
then oldest-first). **Pending step**: after merge + `chaba-repo-sync`
on each host, run
`python3 scripts/render-jobs.py --host <tony_dell|tony_omen> --ids chrome-sw-cache-gc --install`
(the card carries no `verify.deploy_hosts`, so deploy-window won't
auto-install). Card DONE-WHEN check: `du -sk` on the tony-ha origin's
CacheStorage dir after ~7d shows bounded size; per-run evidence lands
in `reports/chrome-sw-cache-gc/latest.json` on each host.

lessons:
- disk-remediate.yml's Chrome SW sweep (PR #328) is reactive-only —
  apply-gated and needs_fix-gated; "sweep exists" != "cache bounded".
  Scheduled bound needed a separate nest-worker-gc-style job.
- Chrome CacheStorage discovery should be signature-based
  (`*/Service Worker/CacheStorage` under config roots) — vendor-nested
  layouts (BraveSoftware/Brave-Browser/Default) break fixed-depth globs.
- Never delete CacheStorage `index`/`index-dir` leveldb state in a GC —
  missing blobs are cache misses, missing index is corruption.
