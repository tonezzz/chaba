# Dispatch outcome — kanban-review-heap-auto-triage (KNB-2760)

Branch `dispatch/25691219-222437-context-verified-2026-12-19-re`, PR
https://github.com/tonezzz/chaba/pull/389 (2 commits ahead of master:
the mid-session compaction commit carrying kanban-act/board-api/
job-health-sweep/job-run-distill edits + the main feat commit).

## What changed

1. **job_green check kind** (`scripts/ada/kanban-act.py`): new bounded
   `auto_done_when` expr `job_green:<job>@<host>[:N]` — last N (default
   3, cap 10) run envelopes on the MDDB job-runs plane
   (`scripts/lib/jobruns.py` fetch_runs/is_failure/_parse_ts) must all
   be non-failure AND the newest run fresh relative to the job's own
   cadence (median inter-run gap; bound min(max(3x median, 2d), 30d)).
   Silence fails closed — a dead job never auto-closes.
2. **board-api write door** (`scripts/board/board-api.py`): `/card`
   create accepts `auto_done_when` (list or scalar, ≤10 exprs ≤160
   chars) + `autonomy` (t1|t2|t3); `/card-set` admits both as meta keys
   on ANY card (no dispatch action needed), applied like spec_verified,
   empty clears.
3. **Producers stamp the contract**:
   - `scripts/ops/job-run-distill.py` — jobrun-regress cards file
     `autonomy:t2` + `auto_done_when:[job_green:<jid>@<host>]`.
   - `scripts/ops/job-health-sweep.py` — chronic pin cards stamp the
     same for real job keys; `unit:`/`sweep:` pseudo-keys keep the
     producer unpin close path (no run envelopes exist for them).
   - `job-auto-health-<host>` blob cards span many jobs — no single
     job_green expresses them; the sweep already auto-closes on
     all-clear (unchanged).
4. **converge-check fleet digest** (`scripts/ops/converge-check.py`):
   per-host `converge-digest-<host>` cards replaced by ONE standing
   `converge-digest-fleet` card. Board writes deferred into an outbox
   flushed after the auto-apply/consult phases (they mutate the pending
   set); host signatures still gate digest re-posts; one fleet
   heartbeat covers "still pending" daily; card closes when the whole
   fleet converges; `retire_legacy_cards()` closes leftover per-host
   cards every run.
5. **ops-disk lane**: `disk-trend-watch.py` + `hw-census-watch.py`
   stamp `tags:[ops-disk]`; `render-board.py` AND `render-board2.py`
   surface `disk-auto-*`/`hw-auto-*`/ops-disk-tagged cards in their own
   "💾 ops-disk (N)" group — open by default, own toggle
   (`board-disk-open`/`b2-disk` localStorage), ahead of the collapsed
   automation box. `AUTO_RE` widened in both renderers to actually
   catch `hw-auto-`, `job-chronic-`, `jobrun-regress-`,
   `deploymap-auto-`, `backup-auto-`, `timer-alert-` prefixes (the old
   regex missed most of the review pile).
6. **Backfill**: 27 open jobrun-regress/job-chronic card YAMLs stamped
   `autonomy:t2` + `auto_done_when:[job_green:…]` (jid/key + host
   parsed from card notes — the producer's own strings, so the check
   arg matches what producers now write). 4 disk/hw cards tagged
   ops-disk. The 8 converge-digest-<host> cards are left for
   `retire_legacy_cards()` — it closes them on the first synced
   converge-check run, after the fleet card exists (no coverage gap).
7. **Docs**: `job_green` vocabulary added to `docs/ssot/templates/
   card.yml` + `ssot.jobs.yml` kanban-act note; trail doc
   `docs/ssot/jobs/board/2026-12-19-review-heap-auto-triage.yml`.

## Verification

- `pytest tests/board/test_kanban_act.py` — 24 pass (new TestJobGreen:
  green/fail/stale/arity paths, stubbed fetch_runs, real
  is_failure/_parse_ts).
- `pytest tests/ops/test_converge_check.py tests/ops/test_job_health_sweep.py
  tests/board/test_board_api_mutations.py tests/board/test_merge_sweep.py`
  — 221 pass.
- `node scripts/test-board-dom.mjs` — 50 pass (updated for ops-disk
  group semantics; run against freshly rendered classic.html).
- Card backfill integrity: comms/id/column/title/updated verified
  unchanged on all 27 files (only fields added).
- Rebase onto origin/master clean (card-union + jobs-union drivers).

## Deploy note (done-when tail)

"PR merged + producers redeployed via normal sync" — merge is pending
on PR #389; after merge, chaba-repo-sync (hourly; 15-min idc03/dell)
delivers the producers, board-api (idc03 served checkout via
kanban-commit), kanban-act, and both renderers. Until then: stamped
cards hold safely (unknown check kind fails closed in kanban-act),
converge-check keeps filing per-host cards, old AUTO_RE still applies.
After sync: kanban-act closes green jobrun-regress/job-chronic cards on
its next pass; converge-check files converge-digest-fleet + retires
the 8 legacy cards; ops-disk group appears on next board render.

spec_coverage:
  - item: "(1) JOB-HEALTH CARDS — producers file auto_done_when so cards auto-close when job green N runs; paired recovery-check/sweep close where inexpressible"
    status: done
    note: "job_green check kind added; job-run-distill + job-health-sweep chronic pins stamp it; job-auto-health blobs already self-close via sweep; unit:/sweep: pseudo-keys documented as producer-close path"
  - item: "(2) DRIFT DIGESTS — per-host converge digest cards batch into ONE digest card listing all hosts"
    status: done
    note: "converge-digest-fleet single standing card, per-host comments prefixed by host, legacy cards auto-retired"
  - item: "(3) DISK/DRIVE ALERTS — dedicated ops-disk tag/lane surfaced separately, not generic review pile"
    status: done
    note: "ops-disk tag on producers + own open-by-default group in both renderers; AUTO_RE widened so the rest of the automation pile actually collapses"
  - item: "(4) BACKFILL — auto_done_when stamped retroactively; green job-health cards closed with 'auto-triage backfill' comms"
    status: partial
    note: "27 jobrun-regress/job-chronic cards stamped via YAML (kanban-act closes the green ones itself on next pass — no manual close needed); 4 disk/hw tagged; converge-digest retirement deferred to producer self-heal; job-auto-health blobs can't express job_green (multi-job) and already self-close"
  - item: "DONE WHEN: review column contains only cards needing human judgment; fresh job failure still files a card; digests arrive batched; PR merged + producers redeployed via normal sync"
    status: partial
    note: "code complete + PR #389 open; merge + repo-sync deploy pending — producers/kanban-act/renderers take effect on next sync cycle after merge"

lessons:
  - "render-board.py (v1/classic) and render-board2.py BOTH carry their own AUTO_RE + automation-group JS — a 'the renderer' change must hit both or the live board and classic diverge; scripts/test-board-dom.mjs mirrors the v1 regexes and must be updated with them."
  - "board-api /card-set is the retroactive stamping door — but it only admits fields the DEPLOYED board-api knows; until merge+sync, backfill card fields via card YAML in the dispatch branch instead (union-merge driver makes it safe)."
  - "kanban-act fails closed on unknown auto_done_when kinds — stamping job_green before kanban-act syncs just holds the card, so producer-side stamping is safe to land ahead of the check implementation."
  - "converge-check auto-apply/consult phases mutate the pending set mid-loop — board writes must be deferred to a post-loop outbox or the card note/comments describe pre-apply state."
  - "disk-auto/hw-auto cards are YAML-file cards (no board-api), so tags/fields backfill belongs in the card files themselves; producers re-stamp on next upsert anyway."
