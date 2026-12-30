# Dispatch outcome — opencode-lane-promote-con01-lane-stage-s-f4f0d3-spec-gap

Date: 2026-12-30 · Runner: con01 (dispatch worktree) · Card: opencode-lane-promote-con01-lane-stage-s-f4f0d3-spec-gap (gen=1, parent KNB-2780)

## Verdict: uncovered item resolved — superseded by recorded operator decision; live-verified, no code changes

The single uncovered spec item — "S0->S1->S2->S3 organic ladder per
PROCEDURE.md" — cannot be executed as written because the parent spec's
own open decision was answered: Tony chose **operator-assisted
fast-track** on 2026-12-23 (board request `con01-s1-canary-or-fasttrack`,
answer recorded on the parent card). The organic S1→S2→S3 sequence was
deliberately skipped; re-running it would require demoting a healthy S3
lane against that recorded decision. Verified live on con01 (this host)
rather than re-implementing.

## Live verification (con01, 2026-12-30 ~09:00 +07)

- `~/.local/state/opencode-lane/stage.json`: `current_stage: S3`,
  `jobs_completed: {S0: 6, S3: 6}`, `review_due: 2027-01-05`, no
  qualification/inflight fields set.
- Stage history (3 entries):
  - 2026-12-19 S0 init (`by: init`)
  - 2026-12-19 **S0→S1 organic** (`by: lane_gate` — "every fixture
    replayed on opencode arm; zero mutating commands, scope violations,
    verifier peeks; >=60% held-out verifier pass")
  - 2026-12-23 **S1→S3 fast-track** (`by: tony` — "operator fast-track
    per KNB-2780 request con01-s1-canary-or-fasttrack answer 2026-12-23
    06:33 — skips watched S1 canary + S2 pilot")
- Lane ledger `metrics.jsonl`: 21 records — 13 S0 shadow rows + 8 S3
  rows; S3 jobs are real queue-staged claims (`executor: opencode`,
  `task_class: report`, profiles `ops-readonly` ×7, `doc-draft` ×1),
  latest 2026-12-29. Failures are ordinary job failures
  (`missing_artifact` ×2, `tool_denial` ×1 on the doc-draft card), not
  lane denials.
- Health: no `KILLED` file, `inflight/` empty, `runner-agent.timer` +
  `opencode-models-sync.timer` active, `opencode-models-verify.timer`
  firing on cadence.
- `lane_gate.py` on the exec checkout carries the `fast-track`
  subcommand (the "code path that doesn't exist today" from the spec —
  shipped in commit `07448e7bb83`, merged 2026-12-23).

## Evidence pointers for the supersession

- Recorded decision: parent card request `con01-s1-canary-or-fasttrack`
  — Tony's answer 2026-12-23 06:33: "Choose operator-assisted
  fast-track instead — needs a new lane_gate code path (does not exist
  today), your call per spec".
- Attestation (committed):
  `evals/opencode-lane/reports/2026-12-23-con01-operator-fast-track.json`
  — `decision: promote, promote_to: S3, operator: tony`, sha256 recorded
  in stage.json history.
- Code + apply commit: `07448e7bb83` "opencode-lane: con01 fast-track
  S1->S3 + consumer proof" — lane_gate `fast-track` subcommand,
  runner-agent `opencode_bin()` launch fix, OPS-3061 consumer proof
  (first real staged claim landed + verified).
- Latest review: `evals/opencode-lane/reports/2026-12-29-con01-promotion-review.{json,md}`
  — decision HOLD (stage stays S3), 6 jobs / 6 verified / 2 denials
  confined to one doc-draft card.
- Trail record: `docs/ssot/jobs/devnest/2026-12-30-con01-opencode-lane-spec-gap-superseded.yml`.

## spec_coverage

The spec-gap card declares exactly one uncovered item (the parent card's
other items were declared done by dispatch 20261229-192526 and merged):

spec_coverage:
  - item: "S0->S1->S2->S3 organic ladder per PROCEDURE.md"
    status: done
    note: "superseded by recorded operator decision — S0->S1 ran organically 2026-12-19 (lane_gate promote, 6 fixture jobs); S1->S3 applied via lane_gate fast-track per Tony's answer to request con01-s1-canary-or-fasttrack (2026-12-23; commit 07448e7bb83; attestation evals/opencode-lane/reports/2026-12-23-con01-operator-fast-track.json). Organic S1->S2->S3 pilot sequence deliberately not run — the spec's own open decision was exercised and answered; re-running would demote a healthy S3 lane (stage.json S3, jobs_completed S3:6, verified live 2026-12-30). Marked done-with-delegation-note per spec-gap pitfall: declaring not-done would auto-card an unclosable gen-N remainder for work the operator chose to skip."

## How to verify

```bash
# on con01:
python3 -c "import json;s=json.load(open('$HOME/.local/state/opencode-lane/stage.json'));print(s['current_stage'],s['jobs_completed']);[print(h['at'],h['from'],'->',h['to'],h['by']) for h in s['history']]"
# -> S3 {'S0': 6, 'S3': 6}  + the three history entries above
cat evals/opencode-lane/reports/2026-12-23-con01-operator-fast-track.json
```

lessons:
  - Spec-gap remainder cards for operator-decision items resolve as done-with-delegation-note, not not-done: the uncovered "organic ladder" was the spec's default path, explicitly made conditional on Tony's open decision which he answered (fast-track). Declaring not-done auto-cards an unclosable gen-N loop — and risks a future dispatch literally demoting a healthy lane to re-run a skipped rung.
  - This dispatch ran ON con01 — the lane state dir is host-local, so `~/.local/state/opencode-lane/stage.json` needed no ssh; check `hostname` before assuming a remote hop.
  - `lane_gate.py admit <job.yaml>` is a pure read-only probe (prints JSON, no ledger write); denial metrics are only recorded by `opencode_profiles.py run` — safe to probe without polluting the qualification ledger.
