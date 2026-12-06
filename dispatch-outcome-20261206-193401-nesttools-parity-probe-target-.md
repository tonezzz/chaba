# Dispatch outcome — nesttools-parity-probe-target-throwaway-0340b3

## What happened

This card is the throwaway mutation target for the nesttools-parity bench
(`evals/nesttools-parity/fixtures.yml`, `probe_card:`). While it sat in
backlog, Tony answered the auto-seeded `parity-probe-gate` request with
"proceed" (2026-12-06 19:16). That answer silently broke the
`board-respond-gate` fixture:

- `ada_respond` validates `request_id` against **open** requests before the
  confirm check, so the probe needs a live open request on this card.
- board-api rejects duplicate request ids (`do_request` → "duplicate
  request id") and `/respond` has no un-answer path (`reopen` only allows a
  *different* answer, status stays `answered`).
- `_ensure_open_request` in `scripts/nesttools/parity-scorecard.py` would
  keep trying to POST the same `parity-probe-gate` id, fail silently
  (bare `except: pass`), and the next bench run would report
  `board-respond-gate` as **fail** ("no open request with that id") — a
  false negative on the weekly parity scorecard.

## What changed (commit 15b3283cf94 on dispatch branch)

- `scripts/nesttools/parity-scorecard.py` — `_ensure_open_request` now
  looks up the seeded id in the card's `requests[]`: open → reuse (same as
  before); answered/closed → mint `<id>-<YYYYMMDDHHMMSS>`, POST it, and
  re-point `spec["args"]["request_id"]` so `ada_respond` targets the fresh
  open request; missing → seed original id (unchanged).
- `evals/nesttools-parity/fixtures.yml` — `board-respond-gate` semantics
  note updated to document the consumed-seed behavior.
- `docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-parity-scorecard.yml` —
  appended `fixture_rot_fix_2026_12_06` trail entry.

## Verification

- `ast.parse` clean; exercised `_ensure_open_request` with a mocked
  `http_json` covering all three cases (answered seed → suffixed id +
  args re-point; open seed → no POST; missing seed → original id POST).
  All pass.
- SSOT pre-commit validation passed on commit.
- Card comms posted confirming the ack and the fix.

## Notes / follow-ups

- The answered `parity-probe-gate` request stays on the card as history —
  harmless; the seeder no longer depends on it.
- If Tony answers future auto-seeded probe requests on this card, the
  bench self-heals now (one new open request per answered seed).
- `awaiting_action` on the card is cleared by the dispatcher's normal
  close-out; no board request was raised by this session.

lessons:
- Throwaway parity-probe cards are live fixtures: a human answering the auto-seeded `parity-probe-gate` request permanently consumes the request id (board-api rejects duplicates, no un-answer) — probe seeds must be re-mintable.
- `_ensure_open_request`-style fixture seeders should treat `answered`/`closed` request ids as consumed, not just "not open".
- ada_respond validates request_id BEFORE the confirm gate — a missing open request returns a non-gate error that reads as a fixture fail, not a bypass.
