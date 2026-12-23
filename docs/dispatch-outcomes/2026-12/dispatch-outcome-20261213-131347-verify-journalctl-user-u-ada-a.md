# Dispatch outcome — wp-lane-timeline-empty-items-session-ids-gone (OPS-2278)

## Verified findings (all on idc03 unless noted)

- `journalctl --user -u ada-ai-kraut.service` — **0 `session=` matches** in
  ALL retained journal. Caveats: `--since 30d` does not parse on this
  journalctl (use `30 days ago`), and retention only reaches Dec 11 14:04
  (~2d effective under restart spam; 505MB shared user journal).
- `~/.local/share/ada/transcripts` — 395 files, newest **2026-12-10 14:08**,
  but MDDB attribution proves those are **tony-lane** sessions
  (`ada-ha-recall-summary-tony`), not mn-ha.
- Newest **mn-ha/michael**-attributed transcript: **2026-10-17** — the lane
  has been genuinely idle ~8 weeks. `ada-ai-kraut.service` is active and
  healthy; `@KrautMNBot` relay is polling with zero inbound messages Dec 11–13.
- Backend session-id logging is **intact**: `pwa_server.py` logs
  `session=%s client connected` at INFO per ws connect;
  realtime_provider/openrouter_provider emit `session=` throughout
  (idc03 @ e435195). Journal-independent `~/.local/share/ada/call-logs/`
  also stops Dec 10 — corroborates idle, not a logging regression.
- All mn-ha surfaces (voice PWA :8003, telegram relay →
  `ws://127.0.0.1:8003/ws`, webchat) funnel through
  `ada-ai-kraut.service` — the script's unit mapping was already correct.

## Decision (card's three candidates resolved)

- **different unit** — not needed; :8003 is the single funnel (verified).
- **lane retired** — no; infra up, lane just unused since Oct 17.
- **filename-date fallback** — rejected; shared transcript pool has no
  lane tag, would import other lanes' sessions.
- **Chosen fix**: port `lane-retention.py`'s proven model — attribute sids
  via MDDB ops-plane collections `ada-ha-{recall-summary,actions,events}-michael`
  (`meta.session_id` @ `http://100.123.163.11:11025/v1`), union journald as
  bonus; skip the WP write when items==0 so degraded runs can't blank the post.

## What changed (commit 5ed2c569529 on dispatch branch)

- `scripts/ada/lane-transcript-timeline.py` — MDDB sid attribution +
  empty-items write guard; docstring/env updated (`ADA_OPS_MDDB_URL`).
- `docs/ssot/infrastructure/ssot.jobs.yml` — wp-lane-timeline note updated.
- `docs/ssot/jobs/ops/2026-12-13-wp-lane-timeline-mddb-sid-attribution.yml` — trail.

## Verified end-to-end

- `--dry-run` on idc03 with the new script: **72 sids → 30 transcripts →
  200 items** (was 0/0/0).
- Real run wrote WP post 872: `items=200 update=200 modified=2026-12-13T06:19:20+07`.
  Post now shows the lane's real last turns (Oct 17) instead of blank.
- Until this merges and idc03's exec checkout syncs (~15min cadence), the
  old deployed copy keeps writing items=0 — self-heals, no manual deploy.
- Caveat: REST GET on `timeline_block/872` is 403 for the boards
  app-password (write-only scope); write proof is POST 200 + advancing
  `modified`, same as every prior job run.

## Side observation (not this card)

`ada-scenario-smoke` on idc03 fails every scenario hourly
(education-correction, eye-look-*, fleet_jobs, gesture-*, gs-capture,
host-status-kk-mac …) — likely worth its own card if untracked.

## Lessons

- journalctl `--since 30d` fails to parse on idc03's systemd — use `30 days ago`.
- idc03 user-journal retention is ~2d under load; never use journald as the
  sole session-attribution source — MDDB ops-plane `ada-ha-*-<instance>`
  `meta.session_id` is the durable map (lane-retention.py pattern).
- `~/.local/share/ada/transcripts` is shared across ALL lanes with no lane
  tag — recent files can belong to a different lane than assumed.
- mn-ha lane = michael instance: voice :8003 (ada-ai-kraut), @KrautMNBot
  tg relay, webchat — all ws into ada-ai-kraut.service.
- WP `timeline_block` CPT GET is 403 for the boards app-password; verify
  writes via POST response `modified` timestamp.
