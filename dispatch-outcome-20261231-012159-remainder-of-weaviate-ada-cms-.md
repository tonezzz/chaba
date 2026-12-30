# Dispatch outcome — weaviate-ada-cms-pages-coverage-dual-sto-5c5a49 spec-gap (gen=1)

Date: 2026-12-31 · host: con01 · card: weaviate-ada-cms-pages-coverage-dual-sto-5c5a49-spec-gap

## What this dispatch found

Both uncovered spec items were already resolved upstream — no new
implementation was needed or dispatched (per the spec-gap pitfall: check
for dedicated follow-up cards before re-doing the work).

1. **DECISION NEEDED: confirm (c) ordering or pick (a)/(b) now — DONE.**
   Tony already answered the parent card's board request
   `dual-store-decision-for-weaviate-ada-cms-5f6034` on 2026-12-30 03:11
   (+07): **(c) confirm bench-first** — MEM-3691 runs the cms-pages bench
   arm, a/b decided on numbers. The decision doc
   `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`
   still read `status: decided-pending-confirm`; this dispatch flipped it
   to `decided-confirmed` and appended the confirmation + gate-lift
   evidence to its followups.

2. **After KNB-3664 ships, extend fixtures/bench-retrieval with a cms-pages
   weaviate arm → bench → build sync job (a) or close (b) — OWNED
   ELSEWHERE, gate verified lifted.** This is exactly the scope of card
   `weaviate-cms-pages-bench-arm-mddb-export` (MEM-3691, backlog→queued,
   executor=claude, task_class=verify_only), filed by the parent dispatch
   on 2026-12-30 03:11. Its spec pre-registers the a/b decision rule and
   carries the full 5-step procedure (mddb export → CMSPage class →
   chunk/embed → bench fixture extension → bench → verdict).

   Gate check (the spec's "GATE FIRST" clause): KNB-3664
   (`weaviate-ssotdocument-corpus-expansion-i-72f11d`) is `column: done`
   since 2026-12-30 14:17 — first incremental run finished: 14,576 docs /
   ~173k chunks, 0 failures, reconcile clean. Verified live from this
   host: `Aggregate SSOTDocument meta.count = 173,532` on
   `http://100.123.163.11:8084` (matches the reported final count — index
   is stable, not moving). Schema classes: TradingVerdict, GeminiTest,
   InstrumentImpulse, SSOTDocument, YomiMessage — no CMS class yet, as
   expected (MEM-3691 creates it).

   MEM-3691 had one failed attempt on tony-omen (2026-12-31 00:15,
   exit=1 in ~6.7s — infrastructure/CLI-class failure, not the gate; the
   gate wasn't even checkable in 7s). Its auto-retry is queued
   (attempt 2/2 backoff, then manual re-arm if needed). No action taken
   here — duplicating a queued card's 5-step ingest+bench job would race
   it.

## Changes made

- `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`:
  `status: decided-pending-confirm` → `decided-confirmed`; added
  CONFIRMED followup line citing Tony's 2026-12-30 03:11 board answer,
  MEM-3691 ownership, and the KNB-3664 gate-lift evidence.
- Card comms posted on the spec-gap card summarizing the verification.

## spec_coverage

spec_coverage:
  - item: "DECISION NEEDED: confirm (c) ordering or pick (a)/(b) now"
    status: done
    note: "Tony answered parent-card request dual-store-decision-for-weaviate-ada-cms-5f6034 = (c) bench-first on 2026-12-30 03:11; decision doc status flipped to decided-confirmed in this commit."
  - item: "After KNB-3664 ships, extend fixtures/bench-retrieval with a cms-pages weaviate arm → bench → build sync job (a) or close (b)"
    status: not-done
    note: "Owned by live card weaviate-cms-pages-bench-arm-mddb-export (MEM-3691, queued, executor=claude) — full spec with pre-registered a/b decision rule already filed; this dispatch verified its KNB-3664 gate is lifted (SSOTDocument Aggregate=173,532 stable) and did not duplicate the work. Remainder is tracked on MEM-3691, not lost."

## How to verify

- `git show` this branch: decision doc status + CONFIRMED followup line.
- Parent card `weaviate-ada-cms-pages-coverage-dual-sto-5c5a49` → requests
  block: `dual-store-decision-for-weaviate-ada-cms-5f6034` status=answered,
  answer=(c).
- `docs/ssot/kanban/cards/weaviate-cms-pages-bench-arm-mddb-export.yml`:
  column/action.status=queued; watch for its bench report
  `docs/reports/bench-retrieval-cms-pages-<date>.md` which carries the
  a/b verdict.
- Live: `curl http://100.123.163.11:8084/v1/graphql -d '{"query":"{Aggregate{SSOTDocument{meta{count}}}}"}'`
  → 173,532 (stable post-KNB-3664).

lessons:
  - "Spec-gap remainder items phrased as 'DECISION NEEDED' are often already answered on the parent card's requests block — check `requests[].status/answer` before raising a new request or re-deciding."
  - "A spec-gap remainder whose work is 'extend bench X with arm Y' should be checked against cards the parent dispatch already filed (grep cards/ for the item's keywords) — MEM-3691 owned this entire item; re-implementing would have raced a queued dispatch."
  - "Job-doc `status:` fields like `decided-pending-confirm` go stale after the board answer lands — cheap to reconcile during a verify pass, and it keeps SSOT truthful."
