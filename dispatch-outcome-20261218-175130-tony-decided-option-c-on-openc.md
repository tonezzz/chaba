# Dispatch outcome — opencode-lane-s3-promotion-execute (attempt 2, con01)

## What I did

Verified the gate machinery and recorded real evidence; did **not** advance
lane stages — a concurrent climb was live on idc02 and poisoned mid-session.

- **(a) review path sanity — PASS.** Snapshotted idc02's
  `~/.local/state/opencode-lane/{stage.json,metrics.jsonl}` to
  `/tmp/oc-lane-snap` and ran `OPENCODE_LANE_STATE=/tmp/oc-lane-snap
  python3 scripts/devnest/lane_gate.py review` from this worktree. No
  FileNotFoundError (the `resolve_independent_reviews` repair holds);
  decision=`hold`, reason `jobs 1 < required 5`. Committed the dated pair
  `evals/opencode-lane/reports/2026-12-18-promotion-review.{json,md}`.
  Zero writes touched idc02's live lane state (append-only ledger kept
  safe).
- **(e) fleet map — resolved: idc02 only.** `STAGED_LANE_HOST="idc02"`
  (dispatch_repos.py) pins every staged envelope's target_host, and
  `prepare_profile_dispatch` hard-refuses `HOST != "idc02"`. tony-dell has
  no `~/.local/state/opencode-lane/stage.json` at all; other hosts defer
  on unstaged envelopes but could never admit one.
- **Guardrails verified.** `admit` on `p1-ops-readonly-idc02.yaml` vs the
  snapshot denied correctly (wrong_stage / wrong_host / denied_path /
  stale_heartbeat). `pytest tests/devnest/test_lane_gate.py` (64+9) and
  `tests/board/test_lane_envelope_staging.py` (58) all pass — staging
  still refuses non-staged profiles, so branch_code envelopes cannot be
  staged; S3 admits only read_only/report classes.
- **Live observation.** While working, epoch-7 of today's re-pilot ran on
  idc02 (10:52–10:55Z, launched via `sshd tony@notty`) and **poisoned**:
  missing_artifact ×3 across `gemini-3.5-flash-lite`,
  `or-free-nemotron-ultra`, and the new `ollama-qwen38b-kkmac`. That is
  the 7th failed epoch today (6 prior requalifications + this one); two
  earlier S0→S1→S2 climbs also rolled back. Stage remains S0,
  `jobs_completed {S0: 4}`, `runner-agent.timer` quiesced.

## Result

Commit `8b3080cd30e` on `dispatch/20261218-175130-...` adds the review
pair + `docs/ssot/jobs/devnest/2026-12-18-opencode-lane-s3-promotion-execute-dispatch.yml`.
Card comms carry the evidence; board request `7-qualification-epochs-...`
asks Tony how to proceed (recommended: hold — he is actively driving the
re-pilot on idc02).

## How to verify

- `git show 8b3080cd30e --stat`
- `python3 -c "import json;d=json.load(open('evals/opencode-lane/reports/2026-12-18-promotion-review.json'));print(d['decision'],d['reasons'])"`
- On idc02: `python3 -c "import json;print(json.load(open('$HOME/.local/state/opencode-lane/stage.json'))['current_stage'])"`

## Blockers for done-when

- S1 promote gate requires recorded human watch on every canary —
  unattended dispatch cannot self-attest.
- Free-tier models keep failing S0 fixtures (missing_artifact/tool_denial);
  needs a model/fixture-contract decision.
- `runner-agent.timer` on idc02 is quiesced — staged cards can't claim
  even after promotion until re-armed.

lessons:
- Lane stage/ledger is host-local and append-only: snapshot idc02 state to a local dir and use `OPENCODE_LANE_STATE=<copy>` to run `lane_gate.py review`/`admit` safely from any checkout — never run gate commands against the live dir from a foreign host session.
- `lane_gate.py review` writes `{date}-promotion-review.{json,md}` into the CALLING checkout's `evals/opencode-lane/reports/` — run it from the dispatch worktree so evidence lands in the branch.
- free_lane/opencode staged dispatch is idc02-only by construction (STAGED_LANE_HOST + prepare_profile_dispatch HOST check) — "repeat per host" collapses to one host until that pin is widened.
- S1 canary requires a human-watched run (`human_minutes>0` on every row, no self-attestation) — unattended dispatches structurally cannot complete S0→S1→S2→S3 alone.
- Prior tony-omen attempts died exit=1 in ~4s with zero work — infra failure, not task failure; con01 run worked fine.
