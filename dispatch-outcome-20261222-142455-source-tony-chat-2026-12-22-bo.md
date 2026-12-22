# Dispatch outcome — board2-needs-you-parity

Attempt 2 (attempt 1 produced zero commits). Deliverable landed on
`dispatch/20261222-142455-source-tony-chat-2026-12-22-bo` as commit
`45e9a47c3bb` — 3 files, +229/−14.

## What changed

`scripts/render-board2.py` (the PAGE template that generates the
gitignored `stacks/web/public/apps/board2/index.html`):

**PART A — richer needs-you rows (classic parity).** Ported from
`render-board.py`'s classic.html (`needsYou()`/`nyItemHtml()`/`actBtns()`):

- New helpers: `TRUST_RE`, `isVerified()`, `REVIEW_RE`, `tsOf()`,
  `reviewSince()`, and `actBtnsHtml()` (queued→⏳ cancel/do=hold,
  running-family→status chip, done→Close+retry,
  failed|error|stalled→↺ Retry, action.type→Start, backlog-ish→▶ Queue).
- `nyItems()` now also emits: `stale-review` (review column, unverified,
  >24h since review entry), `stale-claim` (doing, claim.since >72h), and
  `failed` (action.status failed|error). They are independent of the
  `covered` set, matching classic — they are different signals, not
  duplicate asks.
- `nyItemHtml()` renders all kinds: stale-review gets a `ny-verify`
  button (POST /comment 'verified' — clears via the TRUST_RE heuristic,
  same as classic); the awaiting-action wait row keeps
  owner/reason/next and gains `▶ queue it` when dispatchable
  (waitInfoAct kind=triage + armed action.type + not queued/running),
  else a 'not runner-dispatchable'/'no action armed' note; failed rows
  are red with status + 160-char result snippet + Retry; request/ask
  rows keep their answer controls and now also carry the per-row action
  buttons.
- Click wiring stays in the single delegated document listener:
  `.act` widened to `.act,.abtn` (same `/action` POST as drag-move),
  `.ny-verify` added — both before the `.card` catch-all. board-api
  endpoints only: /action (queue|close|retry|hold), /comment.
- Kept board2 strengths: covered set (one standing ask per card),
  wait rows with owner/reason/next, nyFlash '✓ answered' + pendingAns
  heal, mobile rail fallback, density modes untouched.

**PART B — stop the flashing.** `renderNeedsYou()` now builds the full
row markup first and stores it in `el.dataset.nysig`; an identical
string returns before touching the DOM (same trick as
`renderTicker`'s `dataset.sig` — the markup itself is the signature, so
ids/statuses/answers/open-request counts are all covered). On a real
rewrite it preserves `#ny-body` scrollTop in addition to the existing
input-value/focus preservation. `el.className` still updates when the
collapsed state differs so dock toggles can't go stale.

Also: `.gitignore` gained `stacks/web/public/apps/board2/ver.txt` (the
renderer's ~40-byte build stamp was the one generated file left
untracked-noise after every render).

Trail doc: `docs/ssot/jobs/kanban/2026-12-22-board2-needs-you-parity.yml`.

## Verification

- `python3 scripts/render-board2.py` → wrote index.html + cards.json
  (1093 cards, v4cf689f73a0a); `node --check` on the extracted `<script>`
  passes.
- DOM-shim harness (node, /tmp/b2test): **28/28 assertions pass** —
  every item kind emits with correct exclusions (fresh/verified review,
  fresh claim, done card all absent); verify/retry/queue-it/hold buttons
  present; result snippet capped; **signature skip = 0 innerHTML writes
  on unchanged polls**; flash row appears→stable→drops; scrollTop=42
  preserved across a forced rewrite; pill count consistent.
- Real-corpus dry run against the freshly rendered cards.json: ~19
  needs-you rows total (4 open requests, 12 awaiting-action waits, 3
  failed dispatches, 0 currently-stale review/claim) — the new kinds add
  signal, not noise.
- Live path post-merge: idc03 served checkout's `chaba-board-render.timer`
  (`--if-changed`) regenerates index.html; `page_version`/`ver.txt`
  bump makes open clients reload once. mn-ha-dev sees it on next load —
  dispatch mode forbids deploying, so live verification is the
  post-merge render, same flow as the 2026-12-20 density pass.

## Caveats

- Slim poll caps comms at a 3-entry tail, so `isVerified`'s comms
  heuristic and `reviewSince`'s '→ review' scan see only recent comms;
  `action.verified` (merge-guard) stays authoritative. A stale tail can
  false-positive a stale-review row — the ✔ verify button clears it on
  the next poll. Same approximation the detail panel already lives with.
- `stalled`/`error` map to ↺ Retry in `actBtnsHtml` (board2 states
  classic doesn't model; `cpEscalate` already documents do=retry as the
  stalled recovery).

spec_coverage:
  - item: "PART A — port classic needsYou() item kinds (stale-review,
    stale-claim, failed/error, answered-awaiting-triage) into board2"
    status: done
    note: "nyItems() emits all four kinds; verified via DOM-shim harness
    + real-corpus dry run (counts above)"
  - item: "PART A — '✔ verify' button on stale-review (isVerified/
    reviewSince ported)"
    status: done
    note: "helpers ported verbatim; ny-verify posts /comment 'verified'
    via delegated listener"
  - item: "PART A — failed/error red row with status + 160-char result
    snippet + '↺ Retry' (data-do=retry)"
    status: done
    note: "implemented; snippet capped at 160 chars; Retry via .abtn→
    /action"
  - item: "PART A — awaiting_action rows show wait reason + '▶ queue it'
    when dispatchable else 'not runner-dispatchable'"
    status: done
    note: "wait row keeps owner/reason/next; queue-it gated on
    waitInfoAct kind=triage + armed action.type"
  - item: "PART A — actBtns() semantics per row wired through delegated
    handler + /action"
    status: done
    note: "actBtnsHtml covers queued/running/done/failed/type/queue;
    .act,.abtn share the existing /action branch"
  - item: "PART A — keep board2 strengths (covered set, wait
    owner/reason/next, nyFlash, pendingAns heal)"
    status: done
    note: "untouched; covered suppression kept for wait rows only"
  - item: "PART B — signature-gated renderNeedsYou (skip unchanged
    innerHTML rewrite)"
    status: done
    note: "dataset.nysig = rendered markup; identical → early return;
    harness shows 0 writes on repeat renders"
  - item: "PART B — preserve #ny-body scrollTop on rewrite + keep
    input/focus preservation"
    status: done
    note: "scrollTop captured/restored alongside existing .rq-in/.ask-in
    restore; harness asserts scrollTop=42 survives"
  - item: "PART B — no regression: answer flashes then drops; ny-pill
    count accurate"
    status: done
    note: "harness: flash row appears→stable→drops; pill count =
    non-flashed items, consistent with renderBoard"
  - item: "Constraints — single delegated listener, .abtn/.ny-verify
    before .card catch-all; board-api endpoints only; mobile fallback +
    density untouched"
    status: done
    note: "handlers added inside existing listener before .card;
    /action + /comment only; no CSS/density changes"
  - item: "Verify on mn-ha-dev before promoting"
    status: partial
    note: "cannot deploy from dispatch worktree; verified via render +
    node --check + 28-assertion DOM-shim harness + real-corpus count.
    Live verification happens automatically post-merge via
    chaba-board-render.timer (same flow as board2-density-pass)"

lessons:
  - "render-board2.py's PAGE is a raw string (no .format) — port JS from
    render-board.py with SINGLE braces; classic.html's doubled {{}} are
    f-string escapes, not JS."
  - "dataset.sig on the container element survives innerHTML swaps —
    store the signature on #needs-you itself, not a child."
  - "YAML jobs-trail files choke on 'key:' patterns and '#word' inside
    plain list scalars — quote list items containing colons or leading-#
    tokens; the pre-commit SSOT validator catches it but costs a cycle."
  - "board2's slim poll caps comms at tail=3 — any logic scanning comm
    history (isVerified, reviewSince) is approximate live; action.*
    fields are the reliable signal."
