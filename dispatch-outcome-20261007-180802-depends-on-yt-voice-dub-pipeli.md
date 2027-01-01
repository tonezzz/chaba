# dispatch outcome — yt-dub-liam-e2e pass-1 diagnosis + discovery fixes

## What happened

Tony answered the prior session's readiness request: "Check my
transcript, Ada didn't know about it." This session audited transcript
`ece770ccb0` (2026-10-07 17:55–17:56 ICT, idc03 ada-pi-pwa): 4 user
turns, zero tool errors — the pass failed at ASK on **discovery**, not
infra.

Root causes found (journal `function_call` evidence):

1. `cms_read action=list limit=10` returned an unordered subset of 373
   CMS docs (cam/flood/migration pages) — Ada wrongly concluded "CMS
   only has traffic reports and CCTV". `cms_read` has no search action.
2. `voice-dub-demos` — the catalog page Ada's `yt` tool guide points to —
   was stale (2026-10-06) and missing `LLALMFmabV4-dub.mp4`.
3. `reports-index` was flooded: ada-pi's `_cms_reports_index` writes
   th-mirror rows and has no per-domain cap → 59/60 cam rows;
   `cached-videos-report` was absent entirely.
4. `ada_memory_search` returned devin-session dumps (degraded=True).
5. Side bug: MDDB meta is shared per key across langs — the th publish
   overwrote the en title ("วิดีโอที่แคชไว้" on both).

## Changes

- `voice-dub-demos` CMS page (live MDDB): added `LLALMFmabV4-dub.mp4`
  row + numbered-vcast-screen recipe (`cast_to_screen` play with direct
  mp4 URL) + summary/domain meta. Updated 2026-10-07.
- `scripts/lib/cms_index.py`: `DOMAIN_CAP=25` + per-domain overflow
  footer — index regenerated live; `voice-dub-demos` and
  `cached-videos-report` both now listed (cctv capped, +53 overflow).
- `scripts/ada/cached-videos-update.py`: bilingual title
  `Cached Videos / วิดีโอที่แคชไว้` (shared-meta fix; verified live —
  republished via `--force`).
- Job trail: `docs/ssot/jobs/yt-dub/2026-10-07-yt-dub-liam-e2e-pass1-diagnosis.yml`
- Follow-up card `ada-cms-discovery-fixes` filed (backlog): port index
  filters/cap into ada-pi, add `cms_read` search/ordering, fix
  `ada_memory_search` bank pollution. NOTE: ada-pi's `_cms_reports_index`
  rewrites reports-index on every cms tool write — the chaba-side index
  fix is transient until that card lands.
- Card comms updated; new board request raised asking Tony to re-run the
  voice pass.

## Precondition re-verify (all still green)

- `/apps/yt-live/LLALMFmabV4-dub.mp4` → HTTP 200, 4.7MB
- yt-live-api :8791 → health ok, phase=complete
- `cached-videos-report` (regen 18:22 ICT) lists `LLALMFmabV4-dub.mp4`

## How to verify

- `curl -s http://127.0.0.1/apps/yt-live/LLALMFmabV4-dub.mp4 -o /dev/null -w '%{http_code}'` → 200
- MDDB `ada-cms-pages`: `voice-dub-demos` lists `LLALMFmabV4-dub.mp4`;
  `reports-index` rows include both media pages.
- Live: Tony asks Ada for the Liam+Noel Thai dub → play on screen 2 →
  what's cached → stop (scenario: ada-pi
  `tests/scenarios-live/yt_dub_liam_e2e.yaml`).

## Blockers

Final verify still needs Tony's live voice pass — request
`discovery-gaps-fixed-please-re-run-the-v-1ab017` raised on the card.
