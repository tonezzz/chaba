# Dispatch outcome — nestcode-p0-followup-tails (20261230-041504)

Follow-up to `nestcode-p0-followup-reps-ref-tests`: finish the omen
stage-1 screen + weak stage-2 arms, heldout-score, update
report + ssot.nest-bench.yml.

## What changed

- `evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md` —
  weak-stage-2 section filled in (gemma31b complete + heldout delta),
  omen screen marked host-blocked, caveats/follow-ups updated.
- `docs/ssot/infrastructure/ssot.nest-bench.yml` — nestcode status
  comment updated with tails-dispatch results.
- Recovered parent partials: the 20261230-021630 worktree was gone,
  but its gitignored `results-*.jsonl` had been snapshotted to
  `tony-dell:~/nestcode-eval-results/` — pulled all 5 files back into
  this worktree and resumed from there (dedup keys made it exact).

## Results

**p2 weak stage-2 `or-free-gemma31b` — COMPLETE 44/44**
(`results-rust-p2-gemma31b.jsonl`, direct+pct × 11 tasks × reps=2,
stage-1 = gemini-3.5-flash-lite-free):

| arm | 1st-pass | final (self) | fix_mean | tokens in+out |
|-----|----------|--------------|----------|----------------|
| direct | 41% | 68% | 1.27 | 77k+72k |
| pct    | 45% | 77% | 1.14 | 90k+67k |

Held-out scoring (`results-rust-p2-gemma31b-heldout.jsonl`, model
tests stripped + `heldout_ref` appended, cargo test on tony-dell):

| arm | self final | heldout | delta |
|-----|-----------|---------|-------|
| direct | 68% | 68% | 0pp |
| pct    | 77% | 64% | **−13pp** |

Verdict on "does the artifact edge hold when stage-2 is weaker?":
**pct's +9pp self-grade edge inverts to −4pp on hidden tests** —
~13pp of pct's weak-stage-2 gain is self-grade inflation (its own
tests flatter its implementation; direct shows zero inflation).
Combined with the p1 result (pct ≈ neutral vs pc under strong
stage-2), the tests-carrying artifact does not robustly help — the
ALGORITHM (pc) remains the only arm that beat direct, and even that
is untested under weak stage-2 (p2/p3 spec'd direct-vs-pct only).

**omen stage-1 screen — HOST-BLOCKED, 3/110 cells**
(`results-stage1-screen-omen.jsonl`): spec gate was omen load <~10.
Observed: loadavg 47-66/12 cores through the session, then the host
went fully unreachable ~04:55 (tailscale ping + ssh + ollama all
timeout from mn01 AND tony-dell — box wedged, 26/30GB RAM),
recovered ~05:00 at loadavg ~350. Never approached the gate.
Existing cells: hermes3:8b/pc 3/3 parse=True (parent dispatch).

**p3 weak stage-2 `llama3.2:3b @ omen` — BLOCKED, 0/44**: same host
dependency; never started. Resume is trivial — rerun the spec
command, dedup appends missing (task,arm,rep) rows. NOTE: add
`--store-raw` (already in the resumed p2 command; needed for
heldout scoring).

All result files snapshotted to `tony-dell:~/nestcode-eval-results/`
(p1 99+99, p2 44+44-heldout, screen-litellm 22, screen-omen 3).

## How to verify

- Report: `evals/nestcode/reports/2026-12-30-p0-followup-reps-ref-tests.md` §3-4
- SSOT: `docs/ssot/infrastructure/ssot.nest-bench.yml` nestcode.status
- Summarize: `python3 evals/nestcode/summarize.py evals/nestcode/results-rust-p2-gemma31b.jsonl`
- Heldout file: `evals/nestcode/results-rust-p2-gemma31b-heldout.jsonl` (gitignored; canonical copy on tony-dell)
- Omen watcher log: `evals/nestcode/scratch/omen-watch.log`

spec_coverage:
  - item: "1. Stage-1 screen omen (5 models x pc/pct, record stage1_parse_ok)"
    status: partial
    note: "3/110 cells (hermes3:8b/pc all parse=True); tony-omen wedged ~04:55 then load ~350 — documented host-blocker per DONE WHEN; resume command in report Follow-ups"
  - item: "2. Weak stage-2 gemma31b rerun (direct,pct x reps2)"
    status: done
    note: "results-rust-p2-gemma31b.jsonl 44/44 rows complete + summarized in report §4"
  - item: "3. Weak stage-2 llama3.2:3b @ omen (direct,pct x reps2)"
    status: not-done
    note: "0/44 — tony-omen unreachable/overloaded all session; dedup-idempotent resume documented"
  - item: "4. Heldout-score completed p2/p3 rows"
    status: done
    note: "p2: all 44 rows scored -> results-rust-p2-gemma31b-heldout.jsonl (heldout 29/44); p3 has no rows to score"
  - item: "5. Update report + ssot.nest-bench.yml with weak-stage-2 verdict"
    status: done
    note: "report §3/§4/caveats/follow-ups + ssot nestcode.status updated; verdict: pct edge does NOT survive hidden tests under weak stage-2"

lessons:
  - "gitignored evals/nestcode/results-*.jsonl die with the dispatch worktree — parent snapshotted to tony-dell:~/nestcode-eval-results/ which is what made this resume possible; keep mirroring results off-host"
  - "tony-omen can wedge hard enough to drop off tailnet entirely (ssh+ollama+ping all timeout) under sustained load>50/12core, then return at loadavg ~350 — check reachability AND load before dispatching omen legs"
  - "litellm or-free-* congestion is bursty on ~30-60min cycles: a stalled arm can finish 16 rows in <10min once the window opens — keep the nohup running, don't restart"
  - "pct arm's self-grade inflation grows as stage-2 weakens (0pp direct vs −13pp pct under gemma31b) — self-consistency alone overstates artifact benefit; always heldout-score weak-stage-2 arms"
  - "spec'd weak-stage-2 arms ran direct-vs-pct, not pc — the actual 'does pc edge hold' question needs a pc arm added to a rerun"
