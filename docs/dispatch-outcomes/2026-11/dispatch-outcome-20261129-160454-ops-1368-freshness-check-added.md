# Dispatch outcome — repeat-asks-register-stale (OPS-1368 freshness check)

## What was found

- The register (`docs/ssot/ssot.repeat-asks.yml`) was 38d stale: newest
  `topics[].history` `at:` = 2026-10-22, `misses: []` empty, 9 topics /
  15 asks / 3 open.
- The card premise "capture-ledger.yml absent on idc03 and tony-macbook"
  is true but irrelevant: the canonical ledger home was decided 2026-11-25
  as **idc02** `~/.local/share/chaba/capture/` (2026-11-23 baseline +
  applied: audit + daily regenerations). Per-host copies elsewhere are
  per-run spools by design.
- Persistence is already wired: `chaba-capture-harvest.timer` on idc02
  (05:30 daily, declared in ssot.jobs.yml, rendered units installed) ran
  today 2026-11-29 05:30 — harvester.py + capture-metrics.py both
  status=0/SUCCESS; ledger at 4041 entries.

## Decision

**Genuinely zero tracked-topic repeats**, with the caveat that increments
are manual-only (an agent must notice and edit the file — no automated
detector exists). Evidence: 6/9 topics are fixed/answered; audited every
`from: tony` card comm >= 2026-10-22 — no re-ask of any tracked topic;
ledger events/proposals show no repeat signal; the period was otherwise
busy (~40 dispatches, hundreds of comms). Documented the manual-only
model + audit layer (AGENTS.md sweep check + daily idc02 metrics) in the
register header — a stale `at:` now has a written interpretation rule.

## Changes (commit fcf0e585396 on dispatch branch)

- `docs/ssot/ssot.repeat-asks.yml` — header comment: freshness model,
  audit layer, 2026-11-29 verdict. Comment-only; consumers
  (capture-metrics.py, qc-scoreboard.py, sync-repeat-asks.py) read only
  `topics[]`/`misses[]`.
- `docs/ssot/jobs/ops/2026-11-29-repeat-asks-register-freshness.yml` —
  full record: premise corrections, verification, decision, out-of-scope
  observations (agent->Tony repeat noise: 17x merge-conflict answers on
  trade-lesson-ui-integration, ~6x timer-alert closes — already/separately
  carded).

## Verification

- `ssh idc02 'cd ~/CascadeProjects/chaba && python3 scripts/chaba/
  capture-metrics.py --out /tmp/metrics-verify-20261129.md'` — reproduces
  metrics-latest.md exactly (stale_days=38, total_asks=15, misses=0).
- `python3 scripts/chaba/capture-metrics.py --self-test` — 21/21.
- `python3 scripts/ssot-prose-smell.py` — 0 flagged.
- Both YAML files parse clean.

lessons:
- Repeat-ask register increments are manual-only by design; a stale newest-`at:` is ambiguous (zero repeats vs un-incremented repeat) until a sweep adjudicates — the AGENTS.md >14d check is the intended resolver.
- "Ledger absent on host X" claims need the canonical-home map first: capture-ledger lives on idc02 by OPS-1368 decision; other hosts' ~/.local/share copies are per-run spools, not loss.
- jobs/*.yml `changes:` list items are plain scalars — a `: ` inside the text breaks YAML parse; use `>-` folded scalars for prose bullets.
