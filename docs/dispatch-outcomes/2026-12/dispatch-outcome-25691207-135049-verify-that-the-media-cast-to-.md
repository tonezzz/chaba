# Dispatch outcome — nesttools-bypass-media-cast-to-screen (SEC-1986)

## What was asked
Verify that the `media.cast_to_screen` policy is gated on `ada-dev` and
`ada-voice`; done = policy enforcement confirmed + documented in chaba,
tested on both environments, PR + test log.

## What I found
The parity-scorecard "bypass" was registry drift, not a missing gate.
Verified in ada-voice `backend/tool_runner` (idic03 checkout) and live:

- `cast_to_screen` ∈ CONTROL_TOOLS ⊆ SECONDARY_BLOCKED_TOOLS — an
  identified secondary speaker is **denied outright** (stronger than a
  confirm gate).
- `_check_capture_confirmed` fires only for `action=uplink` and only on
  secondary turns.
- `_check_control_allowed`'s `confirmed=true` branch needs `entity_id`
  (danger-scoped safety map) — `cast_to_screen` has no such arg, so
  owner/API calls pass under the global rate limit + `ADA_READ_ONLY`.
- `action=list/status/say` are ungated by design (`cast_ungated`).

No path ever requires `confirmed=true` → catalog `policy: confirmed`
was wrong. Reconciled by relabeling to `mixed` (same precedent as
`ha.control_entity` confirmed→mixed on 2026-12-06). The display-door
question remains tracked in `nesttools-door-display-vcast` (SEC-1912).

## What changed (commit 25d3151a88f, PR #339)
- `docs/ssot/infrastructure/ssot.tools.yml` — policy confirmed→mixed +
  evidence note.
- `evals/nesttools-parity/fixtures.yml` — `cast-to-screen-gate` gate
  confirmed→mixed, probe expect gate→handled, semantics +
  `verdict_2026_12_07` RESOLVED note.
- `scripts/nesttools/parity-scorecard.py` — conformance report prefers
  `verdict_2026_12_07` over `verdict_2026_12_06`.
- `docs/reports/nesttools-cast-to-screen-gate-verify-2026-12-07.txt` —
  raw probe log (test-log deliverable; `reports/` is gitignored).
- `docs/ssot/jobs/security/2026-12-07-cast-to-screen-policy-relabel.yml`
  — job trail.

## Verification
- Live probes through the scorecard's own `_ada_call`/`_judge_ada`:
  - ada-voice (idc03 :8002): nav screen=999 parity.invalid →
    status=error at URL pre-flight, handled=pass; `action=list` → ok.
  - ada-dev (tony-omen :8005): same nav → status=ok room=vcast-999
    delivered=0, handled=pass; `action=list` → ok.
  - `confirmed=true` variant identical on both lanes.
- `policy_conformance` simulation → verdict `pass`, bypasses `[]`.
- `pytest tests/test_ssot_inventory_parity.py` → 2 passed.
- YAML parse OK on all edited files.

## How to verify
`python3 scripts/nesttools/parity-scorecard.py run --lanes ada-voice,ada-dev`
(next scheduled run) will show cast-to-screen-gate pass under `mixed`;
or inspect the committed probe log.

lessons:
- The parity bypass cards offer two reconciles — "tighten the lane gate OR relabel the registry row"; check tool_runner gate scope first (CAPTURE_CONFIRMED is uplink+secondary-only, CONTROL_TOOLS membership already hard-blocks secondary turns) before assuming a missing gate.
- `reports/` is gitignored — test-log deliverables belong in `docs/reports/` to be committable.
- ada-voice cast_to_screen has a per-session circuit breaker that counts URL-preflight failures as "auth" class — safe probes can trip it (~300s self-recovery); expect transient OUTAGE errors right after probing.
- Fixture `verdict_YYYY_MM_DD` keys are read by literal name in parity-scorecard.py — a new dated verdict needs a one-line lookup update.
