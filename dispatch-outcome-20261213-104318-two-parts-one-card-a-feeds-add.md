# Dispatch outcome — market-news-feeds-collect

Card: `market-news-feeds-collect` (docs/ssot/kanban/cards/market-news-feeds-collect.yml)
Branch: `dispatch/20261213-104318-two-parts-one-card-a-feeds-add` — commit `5b3a17123f0` (9 files, +731/-8). Not pushed (per dispatch rails).

## What changed

**A) FEEDS — `scripts/ada/news-feeds.json`** (+7 feeds before `hf-blog`):
- `gn-fin-gold-en`, `gn-fin-thb-en`, `gn-fin-set-en`, `gn-fin-dollar-en`, `gn-fin-oil-en` — Google News RSS queries per spec, `hl=en-US&gl=US&ceid=US:en` (Google 302s `gl=TH&ceid=TH:en` English queries to US:en anyway — verified), categories `[finance, gold|markets]`, tags `[google-news, finance, en]`, `require` + `max_items: 10`.
- `gn-fin-th-th` — Thai query (ราคาทอง OR ค่าเงินบาท OR หุ้นไทย), `hl=th&gl=TH&ceid=TH:th` (no redirect), categories `[finance, gold, markets]`, tags `[google-news, finance, th]`.
- `kaohoon-finance` — direct RSS `https://www.kaohoon.com/feed` (verified real RSS, Thai stock/business), categories `[finance, markets]`, tags `[kaohoon, th, finance]`.
- Optional-RSS evaluation: The Standard unreachable (conn fail), Thansettakij `/feed` = SPA HTML, efin.finance = SPA/no RSS (`/api/news/rss` → "Unknown service"), themomentum.co = real RSS but general-interest not finance. Only kaohoon added.
- `_comment` extended documenting the finance desk + pointer to part B.

**B) SURFACE — new `scripts/ada/market-news-update.py` + `scripts/ada/market-news-feeds.json`** (flood-news-update.py model):
- Renders `<!-- market:news -->` block into ada-cms-pages `market-report` (en+th docs), disjoint markers vs `market:auto` / `market:research`.
- content_md5-gated: `<!-- market:news-md5:<12hex> -->` inside block; unchanged item set → skips MDDB write (verified: `--force` rerun printed "block unchanged" for both langs).
- Registry doc `ada-cms-automation`/`market-report:news` (enabled/interval_min/run_now/last_run) — disjoint from market-report-update's `market-report` key.
- Meta publish preserves existing fields, refreshes timestamps + shared static fields only (same convention as market-research-update — no generated_by/sources/written_by flapping).
- Job `market-news-refresh` in `ssot.jobs.yml`: host idc03, `on_calendar: '*:10:00'` hourly (clear of market-report 06:45 and market-research 14:45 windows), MDDB_BASE_URL pinned; units rendered to `systemd/generated/idc03/market-news-refresh.{service,timer}`.

**Sibling fix (clobber hazard):** `market-report-update.py` + `market-research-update.py` `apply_block` inserted missing blocks before the first `^## ` heading — but the market-report page's only `## ` headings live *inside* managed blocks, so a fresh insert would corrupt a sibling block. Added `MANAGED_RE` + `first_heading_pos()` to market-report-update.py; both siblings + market-news-update.py (via importlib `mru`, same pattern as market-research-update) now insert outside managed regions.

**Trail doc:** `docs/ssot/jobs/trading/2026-12-13-market-news-feeds.yml`.

## Verification

- `news-fetch.py --dry-run` per new feed: gold 10, thb 7, set 1 (weekend-thin, correct), dollar 10, oil 10, th 10, kaohoon 5 items.
- `market-news-update.py --dry-run` renders en+th blocks; real run published `market:news` into `market-report` en+th — **verified by surface**: re-read MDDB docs, both `market:auto` and `market:news` blocks intact with own headings.
- WP side: categories verified live (finance=15, gold=16, markets=17; bangkokpost-business already lands finance items — anon REST query returned them). wp-boards.env exists only on idc03/tony_dell/tony_omen so WP writes self-verify on the next hourly `wp-news-fetch` after merge+repo-sync. Check: `curl 'https://boards.surf-thailand.com/wp/index.php?rest_route=/wp/v2/news&categories=16&per_page=5'`.
- `render-jobs.py --host idc03` produced only the 2 new unit files (no unrelated drift).
- `tests/ops/test_render_jobs.py`: 1 pre-existing failure on clean master (tony_omen `ada-tg-webhook-watch`/`devin-dispatch-tg-watch` units declared but never rendered) — unrelated, noted in trail doc.
- news-digest/news-situation consume the CPT unchanged — no edits needed (situation sweep only watches disaster categories; finance correctly excluded).

## Post-merge steps (operator)

1. Merge dispatch branch; idc03 `chaba-repo-sync.timer` picks it up.
2. Install timer: `render-jobs.py --host idc03 --ids market-news-refresh --install` on idc03 (or let the usual install flow handle it).
3. Hourly `wp-news-fetch` imports fin-* items automatically.

lessons:
- kaohoon RSS descriptions append "The post ... appeared first on ข่าวหุ้นธุรกิจออนไลน์" — bare `หุ้น` in a require regex matches EVERY item; use `หุ้น(ธุรกิจ)` negative lookahead.
- Google News `gl=TH&ceid=TH:en` 302s to `gl=US&ceid=US:en` — write US:en directly; only `hl=th&gl=TH&ceid=TH:th` keeps Thai region.
- `USD/THB OR "Thai baht"` GN query is dominated by Bybit crypto-converter pages — title-anchored `(?!convert)` lookahead in `require` filters them (Python re supports lookaheads; news-fetch compiles per-feed).
- CMS pages whose only `## ` headings live inside managed blocks break naive "insert before first ##" logic — managed-block-aware `first_heading_pos` is required for disjoint sibling blocks.
- wp-boards.env is absent on tony-macbook — WP-writing jobs can't be live-verified from dispatch worktrees there; dry-run + post-merge hourly timer is the verification path.
