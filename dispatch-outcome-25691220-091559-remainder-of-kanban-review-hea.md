# Dispatch outcome — kanban-review-heap-auto-triage-spec-gap (remainder)

Attempt 2 (attempt 1 on tony-omen failed exit=1 in ~4s — claude-lane
provider/session error, zero work product; this run is executor=devin
on tony-dell). Deliverable: spec item (4) BACKFILL completed + DONE
WHEN verified. Board-state changes via board-api; trail doc
`docs/ssot/jobs/board/2026-12-20-review-heap-backfill.yml`.

## What was done

1. **Deploy verified** — merge 78c45335 (PR #389) is live: new code
   confirmed in idc03 served checkout (`chaba-tony-dell`) and all job
   exec checkouts (idc03/con01/idc02/mn01/tony-dell `~/CascadeProjects/
   chaba`); live proof = job-health-sweep filed
   `job-chronic-chaba-cached-videos-idc03` at 07:24 today WITH
   `autonomy:t2`+`auto_done_when` stamped at create, and converge-check
   retired all 8 `converge-digest-<host>` cards into
   `converge-digest-fleet` at 07:40.
2. **Backfill stamps (47 cards via POST /card-set)**:
   - 2 open pins the parent's YAML pass missed
     (`job-chronic-devnest-capacity-broker-tony-dell`,
     `job-chronic-mddb-cms-wedge-watchdog-idc03`) — pre-merge cards
     that were `done` at backfill time and reopened via the
     done→review path, which does not stamp.
   - 45 done-column `job-chronic-*`/`jobrun-regress-*` cards — closes
     the reopen hole permanently: every card of these families now
     carries `autonomy:t2`+`auto_done_when:[job_green:jid@host]`
     (jid@host parsed verbatim from each card's producer-written note).
     After this, no unstamped card of these families can exist —
     creation stamps, reopen preserves fields.
3. **Green-card closes (10 cards)** — evaluated `job_green` semantics
   (last 3 envelopes non-failure + cadence freshness, 45d window)
   against each host's `~/var/chaba/reports/job-runs.jsonl` spool —
   the same envelopes kanban-act reads from MDDB, which is currently
   wedged. GREEN → closed via `/comment` 'auto-triage backfill …' +
   `/action close`: opencode-models-sync on all 5 hosts,
   opencode-models-verify@con01, job-health-sweep@con01,
   log-shipper-severe@con01, deploy-preflight@idc03,
   served-checkout-watchdog@idc03. The 16 still-open
   jobrun-regress/job-chronic review cards were all verified RED
   against live envelopes — correctly stay open and will auto-close
   on recovery.
4. **Follow-ups filed**: KNB-2838 `kanban-act-gated-by-kanban-brief-
   step` — chaba-kanban-brief's ExecStart chain skips kanban-act.py
   when kanban-brief.py fails (verified live during the wedge: unit
   failing, zero `verified: auto` stamps since deploy — the whole
   T2 auto-close layer is currently hostage to the prose step);
   KNB-2839 `review-heap-tranche-2-machine-alert-producers` — the
   ~55 remaining machine-alert cards (35 cms-auto-*, 6 runner-auto-*,
   5 timer-alert-*, watchdog alert logs) are outside this card's
   WORK items.

## Environment caveat (not a regression)

mddb-cms :11027 is wedged (listen backlog 176, /health 200, /v1/add +
/v1/search time out, embed queue 108/4000, MemoryMax hit) — the known
chronic wedge (watchdog consec=164+). It currently blocks job_green
evaluation AND job-run-distill's 06:20 run (timer-alert card already
exists). job-emit still writes per-host jsonl spools, which is what
the green evaluation used. Once the bank + kanban-act chain recover,
the stamped cards drain themselves.

## Verification

- `GET /cards`: 10 closed cards show column:done + 'auto-triage
  backfill' comms; all job-chronic/jobrun-regress cards (any column)
  carry autonomy:t2 + auto_done_when — 0 unstamped remain.
- Review job-health cluster = 26 cards, all verified RED/self-managed
  (15 chronic pins still failing, 4 job-auto-health blobs, 6 red
  regress, 1 converge-digest-fleet).
- converge-digest-fleet sole open converge card; 8 legacy done.
- Review column 141 → 130.

spec_coverage:
  - item: "(4) BACKFILL — auto_done_when stamped retroactively; green job-health cards closed with 'auto-triage backfill' comms"
    status: done
    note: "47 cards stamped via /card-set (2 missed open pins + 45 done cards closing the reopen hole); 10 verified-GREEN jobrun-regress cards closed with 'auto-triage backfill' comms; 16 open cards verified RED and correctly retained"
  - item: "DONE WHEN: review column contains only cards needing human judgment"
    status: partial
    note: "job-health/digest/disk tranches delivered (26 job-health cards all self-close-capable, digests batched, disk in ops-disk lane); ~55 residual machine-alert cards from OTHER producers (cms-auto/timer-alert/runner-auto/watchdogs) remain — out of parent WORK scope, carded as KNB-2839"
  - item: "DONE WHEN: a fresh job failure still files a card"
    status: done
    note: "job-health-sweep filed job-chronic-chaba-cached-videos-idc03 post-merge at 07:24 with stamping; job-run-distill unchanged (this morning's run blocked by mddb-cms wedge — environmental, timer-alert already carded)"
  - item: "DONE WHEN: digests arrive batched"
    status: done
    note: "converge-digest-fleet live in review (updated 07:40); all 8 converge-digest-<host> cards retired to done by retire_legacy_cards()"
  - item: "DONE WHEN: PR merged + producers redeployed via normal sync"
    status: done
    note: "merge 78c45335 on master 12-19 22:56; new code verified on served + all exec checkouts; live stamping + /card-set meta keys exercised successfully"

lessons:
  - "job-health-sweep/job-run-distill stamp auto_done_when ONLY at card create — the done->review reopen path preserves fields but never adds them; cards closed during the merge gap reopen unstamped. Backfill must cover done-column cards too, not just open ones."
  - "kanban-act's job_green reads the MDDB job-runs plane (:11027 CMS bank) — when that bank wedges, auto-close fails closed AND the per-host ~/var/chaba/reports/job-runs.jsonl spool (job-emit dual-write, jsonl leg still lands) is the faithful evaluation source."
  - "chaba-kanban-brief is a 3-step ExecStart chain — kanban-act.py never runs when kanban-brief.py fails; any CMS/LLM outage silently disables the whole auto-close layer (carded KNB-2838)."
  - "board-api /card-set now requires a 'reason' field for audited edits — include it in producer/backfill calls."
  - "claude-lane dispatch failures on tony-omen were ~4s exit=1 provider errors with zero work — environmental, not task-related; devin lane on tony-dell ran clean."
