# Dispatch outcome — news-retention-prune (OPS-2297)

Card: `news-retention-prune` — two unbounded growers got retention
policies via one new script, `scripts/ada/news-retention.py`
(`--scope wp|jsonl`, dry-run by default, `--apply` to write).

## What changed (commit 96cb566e676 on dispatch/20261213-131636-…)

- `scripts/ada/news-retention.py` — new. WP scope: paginates
  `/wp/v2/news?status=publish&before=<cutoff>` (REST + wp-boards.env
  Basic auth, same as news-fetch.py), reports per-category x
  age-bucket counts, `--apply` trashes via `{"status":"trash"}`
  (reversible, never delete) capped at `--max-apply=500`/run and
  posts a one-line summary to the card when it trashes >0.
  Exemptions: digest parents (slug `d-*`), sticky posts,
  `meta.situation` watching|pinned, and the `situation-watching` /
  `situation-pinned` tag mirror (covers flags written before
  chaba-boards 0.6.0 registered the meta keys).
  JSONL scope: gzips
  `experiments/gold-thb-usd-causality/data/news_headlines_YYYY-MM.jsonl`
  when the file's month is >12 months old (month-index rule — every
  record already past the window) AND month-end age >= 90d floor;
  byte-identical verify before the `.jsonl` is removed.
- `docs/ssot/infrastructure/ssot.jobs.yml` — two jobs:
  `wp-news-retention` (idc03, Sun 05:10 weekly, `--apply`) and
  `lab-news-headlines-archive` (tony_dell, 1st of month 09:20,
  `--apply`). `render-jobs.py --check` OK (474 jobs).
- `systemd/generated/{idc03,tony_dell}/` — rendered unit pairs
  committed (jobs-as-code path; install rides the standard
  jobs-units-converge flow post-merge).
- `docs/ssot/jobs/board/2026-12-13-news-retention-prune.yml` — runbook
  with findings, verification, rollback.

## Evidence (also posted to card comms)

- WP dry-run on idc03 vs boards.surf-thailand.com: retention=90d ->
  0 publish posts before cutoff (news CPT oldest post 2026-10-14,
  ~60d — first trashes land ~mid-Jan 2027). Sanity run at 30d: 3405
  scanned, 141 digest parents exempted, 3264 candidates across 9
  categories — proves the query/exemption path end-to-end.
- WP `--apply` on idc03: trashed=0 failed=0 deferred=0 (nothing
  eligible — correct).
- JSONL dry-run + `--apply` on tony-dell live data dir: only
  `news_headlines_2026-12.jsonl` exists (persistence began today) —
  kept; disk free 64.4GB. Synthetic apply proved the archive path:
  2025-11 file (months_old=13) -> byte-identical `.jsonl.gz`,
  original removed; 2025-12 (months_old=12) correctly kept; rerun
  idempotent.
- Consumer proof: wp-news-digest rc=0 (~1h before check, 3 new
  digests), wp-news-situation rc=0 (sweep+index, 2 situations),
  wp-news-fetch healthy — all unaffected (change is additive).

## Judgment calls

- Digest parents (`d-*`) exempted beyond the card's literal
  watching/pinned exemption: they are the curated summary layer, an
  actively-updated old digest would be destroyed by date-based trash,
  and their Developments lists embed external URLs not child posts.
  Trashing old children is safe. If Tony wants digest pruning too,
  that's a follow-up decision.
- Both jobs run `--apply` (policy is "live"); script default stays
  dry-run for ad-hoc audits. Trash is restorable via WP admin/REST;
  gzip is decompressible.

## How to verify post-merge

- `python3 scripts/render-jobs.py --check` -> OK.
- After units install: `systemctl --user list-timers | grep
  news-retention` on idc03, `lab-news-headlines` on tony_dell.
- Manual audit anytime: `news-retention.py --scope wp` (dry-run
  report) on idc03; `--scope jsonl` on tony_dell.

lessons:
- WP REST filters in this repo ride as real query args (`&`-joined
  after the path inside rest_route=), never a literal `?` — a `?`
  gets percent-encoded into the route value and 404s.
- `Path(__file__).resolve().parents[N]` crashes on /tmp copies of a
  script — guard repo-root derivation when jobs may be verified from
  ad-hoc paths.
- news-situation flags are dual-written (registered meta + post_tag
  mirror); retention/audit code must check both or it misses
  pre-0.6.0 flags.
- The news CPT began 2026-10-14 — any retention window >~75d has zero
  eligible items today; verify retention scripts with a tighter
  --retention-days sanity run, not just the production value.
