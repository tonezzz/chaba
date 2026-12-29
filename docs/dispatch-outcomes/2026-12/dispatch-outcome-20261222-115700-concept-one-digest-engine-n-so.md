# Dispatch outcome — digest-engine-multi-source (attempt 2)

Card: `digest-engine-multi-source` (ref OPS-2746), branch
`dispatch/20261222-115700-concept-one-digest-engine-n-so`, host con01.

Attempt 1 died in 3.6s on tony-omen (provider/session flake — no work
landed, nothing to recover). This attempt built the full engine in the
worktree.

## What changed

**New — the engine** (`scripts/ops/digest-engine.py`, ~460 lines):
one runner owns everything a digest needs per source — off switch
(`~/.config/digest-engine/<name>.off` + per-source `OFF_FILES`),
non-blocking flock (`/tmp/digest-engine-<name>.lock`), state
(`~/.local/state/digest-engine/<name>/state.json`, legacy state files
auto-migrated via `LEGACY_STATE`), calendar cadence gates
(day/week/month/year with catch-up fuses), and delivery. Delivery is
tracked **per window per channel** in `state["channels"]["<cad>|<period>"]`:
email via `scripts/gmail.py mail-send` (recipient `DIGEST_ENGINE_TO` or
the token profile address) + Telegram via `board_notify channel=tg`
(ada-tg-relay 127.0.0.1:8911 — loopback on idc03). A failed channel
retries next run without duplicating the landed one; `last_sent` stamps
only on full delivery. `--source/--cadence/--dry-run/--list` CLI;
`--cadence` forces a cadence due like the legacy flags.

**New — sources** (`scripts/ops/digest_sources/`):

- `fleet_health.py` — tenant 1. Day digest (always sends, all-clear
  included): job-runs MDDB envelopes via `scripts/lib/jobruns.py`
  (24h window, 48h fetch for recovery context) → BROKEN (latest run
  failed) / RECOVERED (fail→ok) / FLAKY (≥3 fail+success), plus
  timer-timeline CMS rollup diff (NEW/still/recovered) and local
  `systemctl --user --failed` units. Week/month/year rollups read
  persisted per-day buckets, never re-scan MDDB. 503 SEARCH_BUSY gets
  bounded retry (mddb_http keeps HTTPError loud); total fetch failure
  degrades to an explicit DATA GAP digest, not silence.
- `netdata_mail.py` — tenant 3 (OPS-1733 consumer). Adapter over the
  proven `gmail-netdata-digest.py` functions (ingest/daily buckets/
  render/Netdata-Digested markers/Trash) — zero digest logic
  re-implemented. Legacy state + off switch honored; the legacy
  script's `main()` now `execv`s into the engine so manual runs share
  the same flock/state/delivery.
- `tierc_mail.py` — tenant 2 (OPS-2680 Phase B steady state). Scans
  Gmail `in:anywhere newer_than:9d` across `from:` tokens built from
  tier-C rules in `ssot.apps.mail-triage.yml`, keeps
  `classify()==C`, digests by group/sender. After the day digest lands,
  pending ids get a `Digest/TierC` marker label. **Trash is OFF by
  default** (`TIERC_TRASH=1` env) — rules file is still proposed-v1;
  flagged for Tony's call on the card.
- `mail_finance.py` — tenant 4. Adapter over `mail-finance-digest.py`
  (gmail+hotmail finance scan, bucket grouping, mark-read). Was
  TG-only; now rides the standard email+TG envelope. Undelivered rows
  persist in state and retry.

**Modified**: `gmail-netdata-digest.py` + `mail-finance-digest.py`
`main()` → `execv` delegation into the engine (legacy bodies kept as
inert reference). `docs/ssot/infrastructure/ssot.jobs.yml` — repointed
`gmail-netdata-digest` (06:45) and `mail-finance-digest` (Mon 07:30)
ExecStart to `digest-engine.py --source <name>` (job ids kept for
job-health/emit_run continuity); added `digest-engine-fleet-health`
(daily 07:10) and `digest-engine-tierc-mail` (daily 07:30), all on
idc03 with `condition_path` gates. Rendered units +
`docs/ssot/generated/jobs.idc03.yml` catalog regenerated.

**Docs**: `docs/ssot/jobs/ops/2026-12-22-digest-engine.yml` runbook —
source contract, per-source feeds, decisions (incl. CMS infra-digest
evaluation), state/ops, install+verify steps.

## Verification done here (con01)

- `render-jobs.py --check` clean (566 jobs); units rendered for idc03.
- Engine channel-tracking tested with a stub source + fake DELIVER:
  email-ok/tg-fail → rc=1, only email recorded; next run retries **tg
  only** (no duplicate email); completed window → zero sends; off
  switch skips. This is the "no duplicate sends" guarantee.
- fleet-health fixture test: fabricated job-runs → correct
  broken/recovered/flaky render, timer diff section, failed-units
  section, rollup aggregation, `after_run` baseline promotion with no
  `_runs`/`_timer_rows` state leakage.
- Edge cases fixed+retested: timer-timeline fetch failure no longer
  reports false "recovered" timers (baseline kept, error line
  rendered); the partially-covered oldest fetch date no longer
  corrupts previously complete daily buckets.
- Degraded-path dry-runs: no gmail token / hotmail creds / MDDB
  reachable from con01 → every source fails soft (stderr diagnostics,
  empty-window marking, rc=0), never crashes the engine.

## What could NOT be verified from con01

- Live email+TG arrival: gmail token `~/.config/secrets/ada-gmail-token.json`
  is absent on con01; ada-tg-relay :8911 is idc03-loopback only; MDDB
  :11027 was mid-restart/flaky during testing. First real sends happen
  on idc03 after merge + repo-sync + `render-jobs.py --host idc03
  --install` (units are `condition_path`-gated until
  `digest-engine.py` exists on the exec checkout — safe to install
  any time post-merge).
- `jobs-render-drift.py` currently FAILs on the four idc03 units
  ("declared but never installed" + content drift vs old units) —
  expected pre-merge state for any jobs change; resolves at install.
  (Unrelated pre-existing drift on tony_dell units also present.)

spec_coverage:
  - item: "one digest engine, N sources; source={name,fetch,items,template}; cadences day/week/month/year per source"
    status: done
    note: "scripts/ops/digest-engine.py + digest_sources/ contract (NAME/TITLE/CADENCES/CHANNELS/prepare/due/collect/after_run); 4 sources registered, --list verified"
  - item: "delivery email (gmail.send) + Telegram (board_notify/ada-tg-relay :8911 idc03)"
    status: done
    note: "engine DELIVER: gmail.py mail-send + board_notify channel=tg; channel-tracking retry verified by stub test; live arrival pending idc03 install"
  - item: "marker/state per source in ~/.local/state/digest-engine/"
    status: done
    note: "state.json per source + /tmp flock + .off switches; legacy state auto-migrates (netdata/mail-finance)"
  - item: "tenant 1 fleet-health — job-runs.jsonl, timer failures, unit crashes; daily what-broke/what-recovered"
    status: done
    note: "fleet_health.py: MDDB job-runs (24h/48h) + timer-timeline diff + local failed units; day always sends; fixture-verified; timer declared digest-engine-fleet-health.timer 07:10 idc03"
  - item: "tenant 2 tier-C mail noise — OPS-2680 Phase B consumer"
    status: done
    note: "tierc_mail.py scans tier-C rules window, digests by group/sender, Digest/TierC marker on delivery; trash OFF pending Tony (TIERC_TRASH=1); timer declared 07:30 idc03"
  - item: "tenant 3 netdata alerts — OPS-1733 consumer (optional Netdata Cloud API evaluation)"
    status: done
    note: "netdata_mail.py adapter reuses proven ingest/bucket/marker/trash; job repointed to engine. Cloud-incident-API evaluation remains an OPS-1733 follow-up, not blocking this card"
  - item: "tenant 4 CMS infra-digests — fold existing digest jobs into same envelope"
    status: done
    note: "evaluated: CMS infra-digest pages are not send jobs (nothing to fold); the real parallel senders — netdata + mail-finance — are now on the engine; report-delivery-digest deliberately stays on /publish (runbook decision)"
  - item: "deterministic templates only (no LLM for v1)"
    status: done
    note: "all rendering is string templates; no LLM calls anywhere in engine or sources"
  - item: "storm-dedup (count by class, list top-N examples)"
    status: done
    note: "netdata aggregates host/class/transition with storm collapse; fleet-health flaky>=3 + top-N caps (MAX_JOBS/MAX_SAMPLE); tierc group+sender histograms"
  - item: "per-source off switch; flock; ssot.jobs.yml timers on idc03"
    status: done
    note: "~/.config/digest-engine/<name>.off + legacy OFF_FILES; flock per source; 4 jobs declared+rendered for idc03 (2 new, 2 repointed)"
  - item: "DONE WHEN: fleet-health daily digest arrives email+TG"
    status: partial
    note: "delivery path fully tested (channel tracking, templates, degraded modes) but live arrival unverifiable from con01 (no gmail token, TG relay idc03-only, MDDB flaky); fires on idc03 post-merge install — see runbook verify steps"
  - item: "DONE WHEN: mail digests migrated onto engine"
    status: done
    note: "netdata-mail + mail-finance are engine sources; legacy scripts execv-delegate; both timers repointed — single lock/state/delivery path"
  - item: "DONE WHEN: no duplicate sends from legacy digest jobs"
    status: done
    note: "legacy ExecStarts repointed (no parallel timers); wrappers execv into engine; per-window channel tracking prevents cross-run dup sends — stub-tested"

lessons:
  - "MDDB :11027 goes through warmup 503/404 storms after restarts — any new MDDB consumer needs bounded 503 retry + an explicit DATA GAP render path, not just loud failure."
  - "Gmail message labelIds are label IDs (Label_NNN), not names — marker-label checks must map via GET /labels first (netdata legacy code's startswith() on raw ids is a latent miss)."
  - "Rolling-window bucket rebuilds must skip the partially-covered oldest date or they silently corrupt a previously complete day bucket."
  - "Fetch-error paths need a 'suppress the diff' mode — an empty snapshot otherwise renders every previously-bad item as 'recovered'."
  - "jobs-render-drift FAIL 'declared but never installed' is the EXPECTED pre-merge state for ssot.jobs.yml changes — resolves at post-merge render-jobs --install, don't chase it in the dispatch worktree."
