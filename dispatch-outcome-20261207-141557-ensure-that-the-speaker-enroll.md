# Dispatch outcome — nesttools-bypass-speaker-enroll

## What changed

Commit `b6f6de402ac` on `dispatch/20261207-141557-ensure-that-the-speaker-enroll`
(5 files, +25/-13):

- `docs/ssot/infrastructure/ssot.tools.yml` — `speaker.enroll` row
  `policy: confirmed` → `policy: mixed`, notes updated with the verified
  semantics and card reference.
- `evals/nesttools-parity/fixtures.yml` — `speaker-enroll-gate` fixture:
  `gate: confirmed` → `mixed`, ada-voice/ada-dev probe `expect: denied` →
  `handled`, semantics/verifier rewritten to document the reconcile.
- `docs/ssot/generated/tool-surfaces/` — regenerated via
  `scripts/gen-tool-surfaces.py`. Besides the `ada_enroll_speaker`
  decl stub (`confirmed`→`mixed`), the regen also repaired pre-existing
  artifact drift: `ha.control_entity` and `media.cast_to_screen` decls
  (registry already `mixed`) and the tony_omen devin `mcpServers` /
  `mcp-wrappers.expected` artifacts (current `ssot.mcp.yml` BROWSER env
  for the colab provider).

## Why relabel, not tighten

The bypass finding was real but the gate was never in chaba: the confirm
gate for `ada_enroll_speaker` lives only in the ada-voice provider voice
layer (`_CONFIRM_GATED_TOOLS`). `/api/tools/call` has no speaker session,
so `who='speaker'` calls return a handled `speaker identification is not
active` / `not enough speech captured` error — ungated reach that cannot
mutate — and `who='guest'` is ungated by design. Tightening the REST
surface would require an ada-voice `tool_runner` change, which is outside
this repo's scope; the card brief's option B (relabel the registry row)
is the chaba-side reconcile. `mixed` (not `read`) keeps the row inside
`_NONREAD_POLICIES` so policy conformance keeps watching it.

## Verification

- Baseline (before change): live probes via `parity-scorecard._ada_call`
  against ada-voice (idc03:8002) and ada-dev (tony-omen:8005) both
  returned `status=error` → judged `fail` vs `expect: denied` → bypass.
- After change: same live calls judged `pass` under `expect: handled`;
  simulated `policy_conformance()` over the updated catalog+fixtures
  reports `speaker.enroll` verdict=`pass`, `bypasses=[]` — the next
  `--auto-card` run will not re-file this card.
- `python3 -m pytest tests/test_ssot_inventory_parity.py
  tests/ada/test_tools_commands_catalog.py` → 7 passed.
- YAML parse clean on all edited files.

## Deploy note

Not pushed (dispatch rule). After merge-sweep lands the branch on
origin/master, tony-omen's `~/CascadeProjects/chaba` exec checkout
(currently at `ecdeccec059`, clean-ish) picks the change up via
`chaba-repo-sync.timer` — that is the "deploy to tony-omen" path; the
registry is consumed by scorecard runs, not by the ada-dev service
itself, so no service restart is needed.

## lessons:

- speaker.enroll's confirm gate is provider-layer only (`_CONFIRM_GATED_TOOLS`); REST /api/tools/call reach is ungated but inert (no speaker session → handled error). Registry relabel confirmed→mixed is the chaba-side reconcile; a real REST gate needs an ada-voice change.
- `docs/ssot/generated/tool-surfaces/` artifacts drift silently when registry rows change without running `scripts/gen-tool-surfaces.py` — regen also repaired stale ha.control_entity/media.cast_to_screen decls and tony_omen devin drift.
- parity-scorecard policy_conformance keys off the fixture's `expect`/`gate`, not the catalog `policy` directly — clearing a bypass needs BOTH the catalog relabel AND fixture expect/gate updates.
