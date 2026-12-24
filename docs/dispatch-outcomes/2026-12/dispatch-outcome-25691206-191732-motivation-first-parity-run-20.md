# dispatch outcome — nesttools-policy-conformance-fixtures (attempt 2)

## What happened

Attempt 1 (dispatch 20261206-173556) completed the full implementation but
merge-sweep held the branch on an `ssot.jobs.yml` conflict; Tony re-queued
the card after the jobs-union merge driver landed on master. This run
re-applied the work onto current master and closed the two coverage gaps
the first pass missed.

## What changed (commit 3c84be2ab9c, 5 files, +1027/-18)

- `evals/nesttools-parity/fixtures.yml` — 338 → 1046 lines, 38 fixtures.
  Policy-conformance section: one fixture per `ssot.tools.yml` row with
  policy `confirmed`/`owner_only`/`mixed`, each with per-lane probes
  (`expect: gate|ok|handled|denied`) using only safe probes
  (nonexistent-entity, invalid-arg, dry-run, unconfirmed two-call).
  **Attempt-2 additions:** `hotmail-owner` (comms.hotmail, owner_only —
  `whoami` positive probe on ada-voice/ada-dev) and `envelope-stage-gate`
  (board.envelope_stage, confirmed — unconfirmed `ada_envelope_stage`
  preview on the throwaway probe card; `mutations_performed=[]` by
  construction). Verified live: hotmail whoami `ok` on ada-voice;
  envelope-stage returned preview + `confirmed=true` warning (gate_hit).
- `scripts/nesttools/parity-scorecard.py` — `policy_conformance()` maps
  every non-read catalog row to pass/bypass/drift/fail/unprobed per lane
  (only catalog-declared `agents` count in-scope), renders a
  "Policy conformance" section in Reports:NestTools-Parity (md + wiki),
  and `--auto-card` files one `nesttools-bypass-<row>` card per bypassed
  row (recurrence = comment).
- `docs/ssot/infrastructure/ssot.jobs.yml` — weekly
  `nesttools-parity-scorecard` job now runs `parity-scorecard.py run
  --auto-card` before publish; note documents the policy-conformance
  section and merges cleanly with master's parity-delta consumer note
  (hand-resolved — union driver doesn't cover note text).
- `docs/ssot/infrastructure/ssot.tools.yml` — `ha.control_entity`
  policy `confirmed` → `mixed` (danger-scoped confirm is deliberate;
  the blanket label was the drift — verdict recorded on the fixture).
- `docs/kb/agent-tool-federation.md` — registry semantics note for
  conditional (per-entity/per-action) gates.

## Result / verdicts

- Coverage: **29/29 confirmed+owner_only rows + the only mixed tool row
  (ha.control_entity) have fixtures; 100% of non-read tool rows.**
  Provider `mixed` rows (mcp.*) carry per-tool policy inside the server
  and surface as `unprobed` in the report — honest, by design.
- control_entity reconciliation: **registry fixed, gate kept.** Live
  `_check_control_allowed` requires `confirmed=true` only for
  memory-safety-`dangerous` entities (prefix inheritance, guest
  deny-patterns); ordinary actuations pass under ACL + rate limits.
  Blanket-confirming every toggle would break voice UX. Catalog now says
  `mixed`; fixture `ha-write-gate` records the verdict.
- First-run verdicts (attempt 1, already on the board): 7 genuine
  POLICY BYPASSes auto-carded (`nesttools-bypass-media-tv-action`,
  `-cast-to-screen`, `-cctv-wall`, `-gev-command`, `-camera-snapshot`,
  `-adobe-stock-qc`, `-speaker-enroll` on ada-voice/ada-dev), 4 drifts.
- New finding this run: catalog declares `comms.hotmail` on ada-dev but
  live `/api/tools` returns "Unknown tool: hotmail_mail" — declared_not_live
  drift; fixture probe records it as `fail` with an explanatory note
  (registry-drift lane owns the fix, not this card).

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('evals/nesttools-parity/fixtures.yml'))"` — 38 fixtures.
- Coverage check: every `ssot.tools.yml` row with policy in
  (confirmed, owner_only) appears in some fixture's `canonical:`.
- `python3 scripts/nesttools/parity-scorecard.py report` renders the
  Policy conformance section (needs lane reach for full probes; render
  path smoke-tested with empty parity).
- Live probes for the two new fixtures were run directly via the
  scorecard's `_ada_call`/`_ada_mcp_call` — results above.

lessons:
- ssot.jobs.yml note text is NOT covered by the jobs-union merge driver — only job entries union; hand-merge note paragraphs when both sides edit the same `note:`.
- ada_mcp two-call gates validate the card BEFORE the confirm check (ada_envelope_stage find_card first) — gate probes need a real card id; use the throwaway probe card and never pass confirmed=true.
- hotmail_mail `whoami` is the zero-content positive probe for owner_only mail access; invalid-action also returns handled errors.
- Catalog `surfaces:` can drift from live `/api/tools` (comms.hotmail missing on ada-dev) — a declared-but-absent tool surfaces as fixture `fail`, which is drift signal, not a gate verdict.
