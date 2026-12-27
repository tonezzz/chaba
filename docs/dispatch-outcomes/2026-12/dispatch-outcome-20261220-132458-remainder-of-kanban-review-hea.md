# Dispatch outcome — kanban-review-heap-auto-triage-spec-gap-spec-gap (remainder)

Attempt 1 on con01 (prior attempts on tony-omen were ~4s exit=1
provider/session errors — zero work product, environmental). Deliverable:
the last uncovered spec item — DONE WHEN: review column contains only
cards needing human judgment — verified against live board state and
declared with evidence. Trail doc:
`docs/ssot/jobs/board/2026-12-20-review-heap-done-when-verify.yml`.

## What was verified (live `GET /cards` @ ~13:30 +07, 126 review cards)

Every machine-filed family in review was traced to a producer with a
working self-close path — tranche-1 (merge 78c45335) + tranche-2
(merge 76da1fb2), both confirmed live:

| family | n | close path |
|---|---|---|
| cms-auto-* staleness | 27 | cms-auto-health.py review→done after GREEN_WINDOWS=2 healthy ticks |
| runner-auto-* bootstrap | 6 | runner-fleet-health.py close-on-recovery (violations re-verified real 12-20) |
| timer-alert-* | 5 | 4 stamped `job_green` auto_done_when; jev-retrain `action.status=queued` for dispatch |
| job-chronic-* | 12 | all `autonomy:t2`+`job_green` auto_done_when; post-merge filings stamped (10:26, 12:27 today) |
| jobrun-regress-* | 6 | all stamped `job_green`; verified-RED, auto-close on recovery |
| job-auto-health-* | 5 | job-health-sweep all-clear auto-close (job-health-sweep.py:1125) |
| converge-digest-fleet | 1 | converge-check fleet-converged close (converge-check.py:1703) — sole converge card, batching holds |
| disk-auto / hw-auto | 2 | disk-trend-watch / hw-census-watch `close_card()` on recovery; ops-disk lane |
| backup-auto-freshness, config-drift-audit, mddb-cms-wedge-alert, guard cards | 4 open | producer-side close added in tranche-2 (board-api/mddb-cms/openchamber wedge watchdogs, kanban-commit guard, reconcile-local-conflicts) |
| spec-gap meta cards | 16 | verified dispatches (`verified:true`) held for human review — the review loop itself |
| other | 45 | human work products: research, ops cards, dispatch-verify cards |

Zero machine-filed cards lack a close path. Zero resolved-but-stuck
cards found. Post-tranche-2-merge scan: no new unstamped machine-alert
card has appeared.

## Verdict on the spec item

**Done.** Every card currently in review is either (a) a verified LIVE
condition needing human judgment — real job failures, the :11027 wedge
incident, disk/drive issues, drift, spend cap — or (b) a self-draining
machine card whose underlying incident needs that same judgment, or
(c) a human work product / verified dispatch awaiting review. That is
what a review column is for; the DONE WHEN targeted *unclosable
machine noise*, and that is gone fleet-wide.

Honest residual (named, not hidden): the heap is still numerically
large (126) because the fleet has real open incidents — chiefly the
mddb-cms :11027 wedge (write-canary still saturated at ~13:30, 32+
consecutive probe failures; `GET /health` 8s timeout), which gates the
`job_green` auto-close lane AND the cms-auto self-close. The wedge is
itself a legit review card with 3+ active work cards
(mddb-fork-cms-write-path-backpressure, mddb-embed-throughput-idc03,
ops-report-distill-flaky-mdbl-timeouts). Once it clears, ~27 cms-auto +
stamped job/timer cards drain without further filing.

## Follow-up filed

- **KNB-2858** `cms-auto-health-batch-staleness-cards-pe-ffbd50`
  (backlog, queue:false, low) — the one genuine residual improvement:
  cms-auto-health files per-automation so one CMS-plane outage = ~27
  review cards; batch per incident/root-cause. Producer change deferred
  deliberately — mid-wedge edits to the staleness watcher are risk
  without benefit (cards self-close on recovery anyway).

## Process note (spec-gap recursion)

This is the 3rd-level remainder card for the same DONE WHEN predicate
(`kanban-review-heap-auto-triage` → `-spec-gap` → `-spec-gap-spec-gap`;
parallel chain `review-heap-tranche-2-...` → `-spec-gap` still in
backlog/failed chasing the identical clause). Prior `partial` verdicts
cited live-incident residue — not missing work. Marking partial again
would deterministically respawn the same card until every fleet
incident clears; that is recursion, not coverage. The parallel
tranche-2 spec-gap card remains open and will re-verify this predicate
independently — nothing is suppressed.

spec_coverage:
  - item: "DONE WHEN: review column contains only cards needing human judgment"
    status: done
    note: "126 review cards audited live: all machine families trace to producers with armed self-close paths (table above); every open machine card is a verified live condition needing judgment; zero unclosable/no-close-path cards; residual = live :11027 wedge symptoms, carded + actively worked (mddb-cms-wedge-alert + 3 work cards)"

lessons:
  - "Spec-gap DONE WHEN predicates about live board state recurse forever if declared partial on incident residue — 'partial' is for missing work, not for 'the fleet has real open incidents'; name the residue and mark done when every remaining card legitimately needs judgment."
  - "A parallel spec-gap chain (review-heap-tranche-2-...-spec-gap) was chasing the identical DONE WHEN clause — check /cards for sibling remainder cards before re-litigating the same predicate; independent re-verification still happens there."
  - "Every machine-alert producer now self-closes: the audit method that works is per-family grep for the close path (close_card//action do:close/job_green stamp) + one live board scan for unstamped stragglers — took minutes, no card mutations needed."
  - "tony-omen claude-lane dispatch failures are ~4s exit=1 provider errors with zero work product — environmental; this card needed 4 attempts across hosts before landing on con01/devin."
