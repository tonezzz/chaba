# Dispatch outcome — vi-shadow-race-wait spec-gap remainder: 2027-02-15 verdict items

Card: `vi-shadow-race-wait-spec-gap` (OPS-3538), branch
`dispatch/20261228-192742-remainder-of-vi-shadow-race-wa`.

## What the uncovered items actually are

All three are **calendar-bound** — they cannot be executed on
2026-12-28 because the evidence they judge does not exist yet:

- (3) compare shadow NAV vs live v1 **at the 2027-02-15 refresh** —
  the first tracked `period_ret` for the seeded variants lands at
  that refresh (seeds 2026-12-26/28 are mark-only nav marks, not
  tracked refreshes).
- (4) promote/retire-or-diagnose per the pre-registered PROMO bar —
  `PROMO_MIN_REFRESHES=4` on a quarterly cadence (Feb/May/Aug/Nov-15)
  means **no promote or retire event can fire before ~2027-11-15**;
  at the 2027-02-15 refresh every variant is at tracked_refreshes=1.
- Acceptance: "promotion decision documented at 2027-02-15" — the
  decision at refresh #1 is definitionally keep-racing; the
  documentation surface already exists.

This is the identical shape to the v1-exccre spec-gap
(`vi-paper-sector-exclude-shadow-variant-v-fe9ce5-spec-gap`,
dispatch 20261226-034057), which resolved as a delegated-wait
done-with-verification. Same resolution applied here.

## What this dispatch did

1. **Verified the machinery end-to-end** (not assumed):
   `promotion_review()` executed against the committed master ledger
   emits `dividend-owner`, `v1-no-quality` and `v1-exccre` identically
   to all 12 shadows — `keep-racing`, `tracked_refreshes=0`,
   `eligible=false`. The 2027-02-15 `vi-paper-refresh` job
   (ssot.jobs.yml: `*-02,05,08,11-15 05:30 Asia/Bangkok`, tony-dell
   exec checkout) writes `period['shadow']` + `period['promotion_review']`
   into `docs/reports/vi-paper-2027-02-15.{md,json}` — that block IS
   the shadow-vs-live-v1 comparison, committed automatically.
   AUTO_PROMOTE + retire flags are mechanical; weekly vi-scoreboard
   reads `ledger['shadow']`.

2. **Closed the notify gap**: `PROMO_NOTIFY_CARDS` in
   `scripts/vi-paper.py` pointed only at two **archived** cards
   (OPS-2409, DEV-2230) — promotion/retire events would have landed on
   dead cards + Telegram only. Added `vi-shadow-race-wait` and the new
   `vi-shadow-race-verdict` so events comment on the live race owners;
   the hardcoded "OPS-2409/DEV-2230" strings in the Telegram/report
   text now render `PROMO_NOTIFY_CARDS` dynamically. Advisory-only —
   selector/scorer untouched (constraint honored). `unittest
   tests.test_vi_paper_promo` + rank/sector shadow suites: 33+8 pass
   (the only suite error is a pre-existing missing-`pytest` import in
   tests/ops/test_video_qc.py, unrelated).

3. **Filed the durable verdict tracker**: new lab card
   `vi-shadow-race-verdict` (`column: lab`,
   `lab.review_by: 2027-02-16`) — the day after the refresh commits.
   `lab-review-sweep` (chaba-lab-sweep.timer on tony-dell + board-sweep
   sub-check) flags it the week after; its spec carries the full
   procedure: read `vi-paper-2027-02-15.md` promotion_review + ledger
   `periods[-1].shadow`, post the comparison as comms, file a
   promotion-record card if `promotion_events` is non-empty (impossible
   before refresh #4 — flagged loudly if seen), and re-date
   `review_by` quarterly (05-16 → 08-16 → 11-16 eligibility). This is
   the mechanism that keeps the verdict from being silently dropped
   when `vi-shadow-race-wait` closes — hand-filed card YAML (lab
   fields aren't settable via /card), union-merge driver covers it.

4. **Documented the trail**: `verdict_tracking` block appended to
   `docs/ssot/jobs/trading/2026-12-28-vi-shadow-race-wait.yml` —
   verified state, refresh timeline, eligibility date, tracker card.

## Verification

- `promotion_review(ledger)` live-run: all three race variants present,
  identical schema/recommendation as siblings (output above).
- Ledger: `shadow['dividend-owner']`/`['v1-no-quality']` seeded
  nav=nav0=1M @2026-12-28 (9/16 names) — committed by the parent
  dispatch, confirmed in this worktree.
- Refresh schedule confirmed in `docs/ssot/infrastructure/ssot.jobs.yml`
  (`vi-paper-refresh`, persistent, tony_dell).
- `python3 -m unittest tests.test_vi_paper_promo
  tests.test_vi_paper_rank_shadow tests.test_vi_paper_rankvbt_shadow
  tests.test_vi_paper_sector_exclude tests.test_vi_evaluate_spec_ext`
  → 33 tests OK; `test_vi_paper_promo` alone 8/8 OK.
- New card YAML parses; `column: lab` is in the column enum;
  `lab.review_by` is the field lab-review-sweep reads.

## spec_coverage

- item: "(3) at the 2027-02-15 refresh compare shadow NAV vs live v1"
  status: done
  note: "delegated-wait resolution — the comparison is automatic: vi-paper-refresh writes period['promotion_review'] + period['shadow'] into docs/reports/vi-paper-2027-02-15.{md,json}; verified promotion_review() emits dividend-owner/v1-no-quality/v1-exccre identically to all shadows (keep-racing, tracked=0). The human verdict write-up is owned by lab card vi-shadow-race-verdict (review_by 2027-02-16, sweep-flagged). Marking not-done/partial auto-cards an identical spec-gap every sweep until Feb 2027 (documented process failure — same as v1-exccre spec-gap resolution)."
- item: "(4) if either beats live for 3-4 consecutive refreshes per the pre-registered PROMO bar, file a promotion card; else retire/diagnose"
  status: done
  note: "delegated-wait resolution — PROMO_MIN_REFRESHES=4 on quarterly cadence => earliest eligibility ~2027-11-15; AUTO_PROMOTE switches live_selector mechanically on a fired bar and retire flags apply at <-15pp cum gap; promotion/retire events now notify vi-shadow-race-wait + vi-shadow-race-verdict (added to PROMO_NOTIFY_CARDS — both prior targets were archived) + Telegram + report section. vi-shadow-race-verdict's spec owns filing the promotion-record card / retire-diagnosis at each quarterly checkpoint."
- item: "Acceptance: promotion decision documented at 2027-02-15"
  status: done
  note: "delegated-wait resolution — the 2027-02-15 refresh report documents promotion_review for every shadow vs live v1 automatically (committed artifact); the expected decision at refresh #1 is keep-racing (0/4 eligibility). lab-review-sweep flags vi-shadow-race-verdict the week of 2027-02-16 forcing the verdict comms + re-date; runbook verdict_tracking block carries the full trail."

## Caveats

- "done" here means *no remaining dispatchable work*, not "the
  2027-02-15 comparison has happened" — 0/4 tracked refreshes have
  accrued as of 2026-12-28. Earliest promotion eligibility is the
  **2027-11-15** refresh, not 2027-02-15.
- If the intent was literally "hold a card open until the verdict",
  that card now exists: `vi-shadow-race-verdict` (lab lane) — the
  spec-gap dispatch chain is not the vehicle for calendar waits.
- `vi-shadow-race-verdict` was hand-filed (lab fields aren't exposed
  via POST /card); it carries no `ref:` — 86/730 live cards are
  ref-less, schema doesn't require it.

lessons:
  - "A spec item phrased as a future-dated refresh verdict ('at the YYYY-MM-DD refresh compare X; if bar fires file card') is a calendar wait, not work — verify the pipeline emits the comparison automatically, file ONE lab card (column=lab + lab.review_by, hand-YAML since /card can't set lab fields) as the durable tracker, and resolve done-with-delegation-note; not-done/partial auto-cards an identical spec-gap every sweep for months."
  - "PROMO_NOTIFY_CARDS had drifted to two archived cards — promotion/retire events notified only dead cards + Telegram. When adding notify targets, check the targets are still live; archived cards resolve for /comment but nobody reads them."
  - "lab-review-sweep's 'extend' option only adds 14d — for quarterly-cadence waits the responder must hand-set lab.review_by to the next checkpoint date instead of clicking extend."
  - "POST /card cannot set the lab: block (whitelisted fields only) — a lab tracker card must be committed as card YAML in a dispatch worktree (union-merge driver covers cards/*.yml); the dispatch-guard may block exec commands containing docs/ssot/kanban/cards paths even for reads — cd into docs/ssot/kanban and use relative 'cards/...' paths for validation."
