# Dispatch outcome — edge-exhaust-signal-geometry (PROGRAM parent)

Card: `edge-exhaust-signal-geometry` (OPS-2573), branch
`dispatch/25691219-044612-program-parent-gate-order-iden`.

## What I found

The program's discovery phase was already ~complete when this dispatch
ran: 7 of the spec's screen children were done (spectral, determinism,
TDA, plus three extra children carded the same day — causality,
intraday, lyapunov, ordinal-grammar — that's 8 screens total counting
extras). The one named child never carded was **cross-recurrence
lead-lag**.

Verdicts across the program (details in the ledger):

- **No standalone directional signal survived** any screen — consistent
  with the card's honest prior.
- Survivors are features/regime overlays: `det` (RQA determinism)
  predicts MAI 63d returns (IC +0.21-0.22, t≈3); vg_h/vg_deg and pe
  PASS-leaning/weak on MAI; spectral band energy, det/vg vol legs, and
  ordinal rv20 states are vol/regime features; TE global→Thai channel
  (dxy→thb 0.034 bits) is a next-day information lead.
- One phenomenon survived the full local gate stack: **ord100-flat**
  on the PIT small-cap basket (+182%/SR0.80 @1x cost) — in-sample
  same-regime transfer, needs forward paper accumulation.

## What I did

1. **Created + queued 4 cards via board-api** (write-path rule — no
   card YAML edits):
   - `signal-geom-cross-recurrence` → **OPS-1714** — the missing named
     child (CRQA lead-lag, nonlinear complement to the TE screen).
   - `signal-geom-mai-det-basket` → **OPS-1715** — gate-advance for the
     det/vg_h/pe MAI return features through PIT basket + costs.
   - `signal-geom-regime-overlay` → **OPS-1716** — integration pass:
     all surviving features as conditioning overlays on sector-mom12 /
     MAI dual-mom / gold MTF / vi-paper.
   - `edge-exhaust-mai-ord100-paper` → **OPS-1717** — JOB card:
     register `mai-ord100-flat` (status=candidate) + forward paper
     ledger + ssot.jobs.yml install evidence (spec carries the
     job-card done-when contract).
2. **Wrote the program ledger**:
   `docs/reports/edge-exhaust/signal-geometry-program-2026-12-19.md` —
   child scoreboard, gate-advance map, program-level conclusions.
   Committed as `d3948414e9b` on the dispatch branch.
3. Posted progress + this summary to the parent card via board-api.

## Verification

- `curl POST /card` returned `ok:true, status:queued` for all four.
- Ledger committed; `git status` clean apart from the outcome doc.
- No code changed; no deploy; no push (dispatch close-out merges).

## Caveats / notes

- **Ref collision**: board-api minted OPS-1714/1715/1716 which duplicate
  refs already on archived/live cards (idc03 `.ref-seq` is stale vs the
  ~OPS-2600+ board). Card ids are unique and dispatch keys on id, so
  functionally fine — but comms citing "OPS-1714" etc. are ambiguous
  with the older timer-alert cards. Worth a `.ref-seq` resync on the
  served checkout (not mine to touch from a worktree).
- OPS-2629 (lyapunov AAFT/GARCH surrogate loophole-closer) remains in
  backlog at low priority — optional, already carded.
- The ord100 card is a job card: merge-sweep/kanban-act will hold it in
  review until timer install evidence lands, per the job-card rails.

lessons:
- board-api `/card` auto-refs come from the served checkout's
  `.ref-seq`, which can lag the board's real max ref — auto-minted refs
  collided with existing OPS-17xx cards. Pass an explicit `ref` (the
  door accepts it and `note_ref` bumps the counter) when minting cards
  from a dispatch.
- `auto_done_when`/`autonomy`/`done_note` are NOT settable via POST
  /card (only program/blocked_by/review_kind/auto_done_when-as-string);
  job-card install contracts belong in `spec:` prose — the
  nightly-report-ledger precedent.
- PROGRAM-parent dispatches settle into: audit children → card the
  missing/gap follow-ups via /card → write a dated ledger under
  docs/reports/<program>/ → commit. Screens themselves stay child-card
  work; don't run them in the parent session.
