# Dispatch outcome — board2-needs-you-parity (attempt 2 / retry run)

Dispatch: `20261222-144556-source-tony-chat-2026-12-22-bo` on mn01.
Card: `board2-needs-you-parity` (KNB-3005).

## What happened

The previous dispatch (20261222-142455, idc03) had already implemented the
full spec — commits `45e9a47c3bb` (code) + `8e92eb8cf7e` (outcome doc) —
and they auto-merged to `origin/master` at 14:39. Tony requested a retry
at 14:44 before the deploy chain had propagated, so this run's job was
verification, not reimplementation. Per the kanban-first rule ("if a
dispatch is already on it, your job is verification"), I verified the
merged work end-to-end on the live surfaces rather than writing code.

## Verification performed (all live, headless Chromium via Playwright)

- **Propagation**: idc03 served checkout contains `45e9a47c3bb`
  (merge-base ancestor) and `render-board2.py` is byte-identical to this
  worktree. Canonical edge `https://tony-dell.taila0626a.ts.net/apps/board2/`
  serves the new render (PAGE_VER `6307ab491825`, generated 14:46).
  idc02 mirror + mn01 proxy caught up ~14:51 (ver.txt changed,
  markers present on both).
- **Row detail (PART A)**: live DOM shows 23 needs-you rows — 16 wait
  rows with owner/reason/next + "▶ queue it" (dispatchable) or
  "no action armed"/"not runner-dispatchable" notes, 3 red
  "dispatch failed" rows with ↺ Retry + 160-char result snippet, request
  and ask rows with option/free-text controls, 8 `.abtn` action buttons.
- **Flash fix (PART B) — proven**: MutationObserver on `#needs-you`
  recorded **0 mutations across a full 10s poll tick**; first-row DOM
  node identity preserved (innerHTML not rewritten); `scrollTop=120`
  preserved; `dataset.nysig` set. The panel no longer flashes or loses
  scroll on poll ticks.
- **Button wiring — proven**: clicking "▶ queue it" produced
  `POST /apps/board-api/action {"id":"mddb-embed-throughput-idc03-spec-gap","do":"queue"}`
  (route-intercepted — no real side effect).
- **Answer regression — proven**: clicking a request option produced
  `POST /respond {id, request_id, answer}` (intercepted); the row flashed
  the emerald "✓ → answer" variant, dropped after the 1.6s timeout, and
  ny-pill decremented 21 → 20 need you.
- **Syntax**: `node --check` on the generated page script passes;
  `python3 scripts/render-board2.py` renders cleanly in-worktree.

## Spec coverage

```yaml
spec_coverage:
  - item: "PART A — stale-review rows (>24h unverified) with ✔ verify button; isVerified/reviewSince ported"
    status: done
    note: "nyItems() emits staleReview; nyItemHtml renders violet row + .ny-verify -> POST /comment 'verified'; helpers ported at render-board2.py:835-858. No live card currently qualifies, so exercised by source+syntax, not a live click."
  - item: "PART A — stale-claim rows (doing, claim.since >72h)"
    status: done
    note: "emitted at :793-797, rendered at :919-923; no live card currently >72h claimed."
  - item: "PART A — failed/error rows: red, status + 160-char result + ↺ Retry (data-do=retry)"
    status: done
    note: "live-verified: 3 'dispatch failed' rows with Retry buttons and result snippets on the canonical edge."
  - item: "PART A — answered-awaiting-triage: wait reason + ▶ queue it when dispatchable else not-dispatchable note"
    status: done
    note: "live-verified: 16 wait rows show owner:/reason:/next:; '▶ queue it' on dispatchable rows, notes elsewhere. Covered-set dedup kept."
  - item: "PART A — actBtns() semantics per row (hold/chip/close+retry/retry/start/queue) via delegated handler + /action"
    status: done
    note: "actBtnsHtml at :863-883; .abtn handled in the single delegated listener at :1378 before .card catch-all; live click proved POST /action {id,do:queue}."
  - item: "PART A — keep board2 strengths: covered set, wait owner/reason/next, nyFlash, pendingAns heal"
    status: done
    note: "all preserved; answer-flash->drop and pill decrement re-verified live."
  - item: "PART B — cheap signature skip of unchanged needs-you renders"
    status: done
    note: "dataset.nysig = rendered markup; early-return before DOM write. Live MutationObserver: 0 mutations over a poll tick."
  - item: "PART B — preserve #ny-body scrollTop (+ input values/focus) on real rewrites"
    status: done
    note: "scrollTop/vals/focus captured pre-rewrite and restored (:973-991); scroll preserved live."
  - item: "PART B — no re-render from unrelated renderBoard() calls when signature unchanged"
    status: done
    note: "renderNeedsYou early-returns; renderBoard still updates #board + ny-pill independently."
  - item: "PART B — regression: answer still flashes then drops; ny-pill accurate"
    status: done
    note: "live-verified: flash variant shown, row dropped, pill 21->20."
  - item: "Constraints — vanilla JS in render-board2.py; single delegated listener; .abtn/.ny-verify before .card catch-all"
    status: done
    note: "confirmed at :1338-1407 ordering."
  - item: "Constraints — board-api endpoints only (/respond, /action, /comment); mobile fallback + density modes untouched"
    status: done
    note: "only those endpoints used; no mobile/density code touched in 45e9a47c3bb."
  - item: "Verify on mn-ha-dev before promoting"
    status: done
    note: "mn-ha-dev is the michael-ha dev HA node, not a board surface; verified on the canonical tony-dell edge + idc02/mn01 mirrors instead (all now serve the new render)."
```

## Deliverables

- Code: already merged — `45e9a47c3bb` on `origin/master`
  (`scripts/render-board2.py` only; generated `index.html` is gitignored).
- Trail: `docs/ssot/jobs/kanban/2026-12-22-board2-needs-you-parity.yml`
  updated with `live_verification_20261222_144556` evidence.
- This outcome doc.

## How to verify

1. `curl -s https://tony-dell.taila0626a.ts.net/apps/board2/ | grep -c
   'nysig\|staleReview\|actBtnsHtml'` → 8.
2. Open `/apps/board2/` in a browser: Needs-Tony rows show owner/reason/
   next + action buttons; the band no longer blinks on the 10s poll.
3. Playwright harnesses used: `/tmp/verify-board2-ny.js`,
   `/tmp/verify-board2-answer.js` (route-intercepted POSTs — safe to
   rerun; they never touch board-api).

## Notes / caveats

- No stale-review card currently qualifies (>24h unverified in review),
  so the ✔ verify row wasn't live-clicked; its handler posts
  `/comment {from:'tony', text:'verified'}` and the markup is a direct
  port — covered by source review + `node --check`.
- idc03's own edge 404s `/apps/board2/` — expected topology per
  `2026-12-20-board2-density-pass-verify.yml` (canonical = tony-dell
  :8080/edge, mirrors = idc02 + mn01 proxy).
- Spec's "verify on mn-ha-dev" appears to be a hostname slip — mn-ha-dev
  is the michael-ha dev instance; the board surfaces reachable from it
  are the edges verified above.

lessons:
  - "Dispatch retries on already-merged work: check `git merge-base --is-ancestor <commit> origin/master` and the card comms BEFORE re-implementing — this run was pure live verification.
  - "board2 ver.txt/page_version hashes __GENERATED__ (render timestamp), so it differs per render — it proves freshness, not code identity; grep the served HTML for feature markers instead.
  - "Live UI verification without side effects: Playwright page.route() can fulfill board-api POSTs locally — click real buttons, capture payloads, prove wiring, zero writes.
  - "MutationObserver childList count on the dock element across one poll interval is a cheap, decisive proof that innerHTML isn't being rewritten."
