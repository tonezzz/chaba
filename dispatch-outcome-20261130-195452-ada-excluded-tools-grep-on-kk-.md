# Dispatch outcome — kk CMS-only pilot window check (2026-11-30)

**Result: assessment complete — pilot mechanics verified healthy, but zero
real usage makes it inconclusive; found a bigger live defect (`wp` seat
strip on all keep-list lanes).** Read-only; nothing applied, committed,
or pushed.

## Env grep (kk-ha/backend.env on idc03)

Managed blocks intact and live in the running process (PID env verified;
service up since 2026-11-27 19:46 +07, env mtime 11-26 13:04):

- `ADA_INCLUDED_TOOLS` = 21 names; `ADA_EXCLUDED_TOOLS` = 36 names, first
  five the pilot drops (`ada_memory_search`, `ada_remember`,
  `ada_forget`, `ada_session_recall`, `web_search`).
- `ada-env-knobs` block: `ADA_SESSION_PRIME=1` (default — no-op),
  `ADA_PRIME_SKIP_HISTORY=1` (the real change — kills session-history/
  bank-fact prime; CMS catalog stays via `ADA_CMS_CATALOG_PRIME=1`).
- Snapshot `backend.env.bak.20261126T060430Z` retained; line 14's old
  hand-written exclude is retired to a comment.

## API surface

- `/api/health` :8007 → `ok:true, degraded:false`, 0 active sessions;
  Gemini quota reset 2026-12-01 15:00+07, kk lane spend $0.0248.
- `/api/tools` → 200, 150 raw runner names incl. all 5 pilot tools —
  expected: raw registry, not the session-filtered surface.
- Effective session surface (tool-lint census on idc03 ada-voice
  @5d1d383): 16 declared tools kept; `wp_post`/`cpt_post`/`place_report`
  are aliases of merged `wp` — but **`wp` is in neither include nor
  exclude → stripped**. `wp_read`/`wp_update` are dead names (no alias,
  no such wp actions). `kk_places` correctly absent (drop 23 undeployed,
  no Maps key).

## Key finding — `wp` seat strip (predates pilot, live on kk + tony)

The 2026-11-24 tool merge collapsed the WP writers into one declared
tool `wp` (actions post|record|place|chat_page); profiles still list the
absorbed names, and the env filter exact-matches declaration names — so
`wp` is stripped everywhere a keep-list names only aliases. Proven by
post-merge decl snapshots (tony-voice 11-28: no wp names; michael-voice
11-30: has `wp`) and `render-tool-profiles.py --lint` warnings. **KK
currently cannot wp_post/cpt_post/place_report/wp_chat_page — the pilot
plan's "public writes unchanged" is false.** Reverting the pilot does
NOT fix this; it needs `wp` added to include lists (kk, tony, bench
mirrors) + re-render + restart — a prod change, Tony gate.

## Pilot exercise status

**Zero usage** — last `lane:"kk"` usage.jsonl entry 2026-11-24; journal
since 11-26 is health probes only; no session reports/transcripts since
11-25; TG relay shows only Telegram API poll errors; LINE path down
(yomi expired). Every daily check is vacuous; bench (kk_memory_cms 3/3)
is the only green evidence.

## Keep vs revert / decision criteria (~Dec 1-3)

- **Prerequisite either way:** land the `wp` include-seat fix first.
- **Keep requires all:** wp fix verified in a real session + ≥1 real KK
  session passing covered-recall/honest-miss/no-fabrication/no-denial
  checks + KK preference + bench still 3/3.
- **Revert triggers:** fabrication, invented URLs, KK dissatisfaction,
  tool_denied storm, CMS write failures, bench regression — **plus
  default-revert if still zero usage by ~Dec 3** (unexercised restriction
  = frozen personal-kk bank writes + lost web_search for unproven gain).
- Revert = move 5 tools back to include, drop env_knobs, re-render,
  restart ada-kk — minutes, no data touched.

**Recommendation: revert at window end unless real usage materializes in
the next ~72h; file the `wp` strip as its own fix — it's a live prod
defect on two lanes independent of this decision.** Full trail:
`docs/ssot/jobs/ada/2026-11-30-kk-cms-pilot-window-check.yml`.

## Verify

- `ssh idc03 'grep -nE "ADA_(INCLUDED|EXCLUDED)_TOOLS|ADA_SESSION_PRIME|ADA_PRIME_SKIP_HISTORY" ~/.config/secrets/kk-ha/backend.env'`
- `ssh idc03 'systemctl --user is-active ada-kk.service; curl -s http://127.0.0.1:8007/api/health'`
- `ssh idc03 'cd ~/CascadeProjects/chaba && ADA_PI_REPO=~/CascadeProjects/ada-voice python3 scripts/ada/render-tool-profiles.py --lint'` (shows the wp warnings)
