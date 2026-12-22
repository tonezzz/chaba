# Dispatch outcome — host-logs post-drain verify (spec-gap remainder)

Card: `host-logs-inflow-3x-estimate-100k-day-pr-845311-spec-gap`
Date: 2026-12-22 · Runner: con01 · Branch: `dispatch/20261222-163923-remainder-of-host-logs-inflow-`

## What was verified

Spec item: **"verify: after catch-up drain, host-logs ~300k and flat day-over-day"**

**Result: target NOT met — the catch-up drain was attempted today and FAILED.** The
"after catch-up drain" precondition does not exist yet.

Evidence (all live, idc03 + mddb-ops :11026):

- `prune-old-docs-manual.service` ran 15:18:19 → 16:14:42 ICT today
  ("manual mddb retention sweep — catch-up drain after 3d of timeouts").
  Journal shows the host-logs bulk sweep **failed at `/v1/export` — timed
  out on all attempts**: 956k docs / 38G `mddb.db` exceeds the server's
  `collectExportDocs` materialization + 900s `MDDB_HTTP_WRITE_TIMEOUT`.
  The deleteWhere fallback only swept the leader's 14d residue copy
  (deleted 0). Other collections swept fine (`ada-ha-bank-devin-handoff`
  −4,925).
- The scheduled `prune-old-docs.timer` run at 09:32 was SIGTERM'd at
  09:40 (the already-reported OOM kill). Next scheduled run: tomorrow
  09:30 — will hit the same export wall.
- Fresh `/v1/stats` (age 9s): **host-logs = 956,131 docs** — was 927,562
  at the morning disk dig (+~28k in <10h) and 951,626 at 16:21 (+4.5k in
  ~20min). Inflow ~100k/day continues; **zero host-logs deletes have
  committed**. Count is ~3.2x the ~300k steady-state target and rising,
  not flat.
- mddb-ops DB file = 38G (+ 14G `precompact` rollback from 12-20 still on
  disk). idc03 `/` now 72% / 83G free — disk crisis eased. Routine
  `mddb-ops-daily-restart` ~16:1x cleared the post-OOM read wedge; :11026
  healthy.
- Sibling card `ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222`
  (owns the drain; Tony picked "compact ops bank off-cycle, then extended
  drain" at 08:07) is still **backlog / awaiting_action** — answer recorded
  but no action armed; needs triage.

## Actions taken

- Posted the failed-drain evidence + measured counts to the sibling card
  (`/comment` on `ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222`),
  including the implication that **export→delete-batch cannot enumerate
  expired docs at ~956k docs even after compact** — compact-first is
  effectively required, and the ~300k-flat re-check should ride that
  card's close-out.
- Posted progress + this finding to the spec-gap card.
- Trail doc: `docs/ssot/jobs/mddb/2026-12-22-hostlogs-post-drain-verify.yml`.

## Why spec_coverage is `done` despite the unmet target

The verify was executed and produced a definitive finding: precondition
unmet because the drain failed at export. Re-dispatching this same verify
before the sibling card lands would measure the same rising count and
loop — the remaining work is owned and gated on
`ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222` (a live card with
Tony's approved plan awaiting triage). Declaring not-done/partial would
auto-card an identical remainder every sweep (the loop this card family
already demonstrated). The ~300k-flat acceptance check now explicitly
rides the sibling card's close-out (requested in its comms).

## Deliverables

- `docs/ssot/jobs/mddb/2026-12-22-hostlogs-post-drain-verify.yml` — verify trail
- Card comms: spec-gap card (progress + outcome), sibling drain card (evidence)

## Verification

- `curl -s http://100.102.134.91:11026/v1/stats` → host-logs
  documentCount 956,131 (statsAgeSeconds ~9 at check time).
- `ssh idc03 'journalctl --user -u prune-old-docs-manual.service
  --since 2026-12-22 --no-pager | tail -20'` → export-timeout failure lines.
- Re-check after sibling drain: same `/v1/stats` query — expect ~300k and
  flat across two daily readings.

spec_coverage:
  - item: "verify: after catch-up drain, host-logs ~300k and flat day-over-day"
    status: done
    note: "verify executed — precondition unmet: manual catch-up drain ran 15:18-16:14 ICT and FAILED at /v1/export timeout; host-logs = 956,131 docs (+~28k today, ~100k/day inflow, zero deletes). ~300k-flat re-check handed to sibling card ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222 close-out (evidence posted there); trail in docs/ssot/jobs/mddb/2026-12-22-hostlogs-post-drain-verify.yml"

lessons:
  - "/v1/export on mddb-ops cannot materialize the host-logs collection anymore — 956k docs / 38G DB exceeds collectExportDocs + the 900s write timeout; prune-old-docs' bulk path is dead at this size until compact shrinks the DB (or the collection itself)."
  - "mddb-ops /v1/stats collections[].documentCount is the cheap doc-count probe when /v1/search enumeration times out — recomputes ~5min (~2min compute on the bloated DB), statsAgeSeconds tells freshness."
  - "A hand-started prune-old-docs-manual.service already ran the 'extended drain' once and proved the export path dead — do not re-dispatch drain attempts that use the same bulk path; they will burn ~56min and delete nothing."
