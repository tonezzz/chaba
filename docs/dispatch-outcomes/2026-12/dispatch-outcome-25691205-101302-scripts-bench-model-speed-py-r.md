# Dispatch outcome — model-speed-parents-path-fix

Card: `model-speed-parents-path-fix` (ref BEN-1784)
Branch: `dispatch/25691205-101302-scripts-bench-model-speed-py-r`
Commit: `8ec4b4e5238`

## What changed

`scripts/bench/model-speed.py` resolved its default report dir with
`Path(__file__).resolve().parents[2] / "reports" / "model-bench"` — a
fixed-depth index that assumes the script always sits at
`<root>/scripts/bench/`. From a shallow copy or unexpected layout it
resolved to the wrong root (or raised `IndexError` when the resolved
path had fewer than 3 ancestors) — the SYS-1749 crash.

Replaced with `_repo_root()`: walks up from the script's directory
looking for checkout markers (`.git` — a file in linked worktrees —
`reports/`, `docs/ssot`), then falls back to the canonical
`<x>/scripts/bench` layout (`parent.parent`), then `cwd`. No fixed
depth anywhere; every path operation is bounded.

Applied the identical fix to `scripts/bench/ollama-parallel-probe.py`,
which had the same `parents[2]` line for the same `reports/model-bench`
target — same latent crash, same one-helper fix.

## Verification (DONE WHEN)

- (a) repo root: `REPO_REPORTS` → `<worktree>/reports/model-bench` —
  byte-identical to the old `parents[2]` result.
- (b) nested subdir (`docs/ssot`): same resolution — `__file__`-based,
  cwd-independent.
- (c) shallow copies without `.git`, all under `mktemp -d`:
  - lone file `/tmp/x/model-speed.py` → `<cwd>/reports/model-bench`
    (old code: `parents[2]` → `/` or IndexError at depth <3)
  - `x/scripts/bench/model-speed.py` layout only → `x/reports/model-bench`
  - copy with `reports/` present → marker hit → `x/reports/model-bench`
- End-to-end smoke: `--provider openai --base-url http://127.0.0.1:9
  --runs 1 --out /tmp/...` ran the full pipeline (probe, sampler,
  per-prompt errors, result JSON + `meta.model-bench.yml` written).
- `ollama-parallel-probe.py` resolves identically in-repo.

"PR merged": left to the dispatch close-out (`kanban-dispatch.py`
finish → `dispatch_repos.close_out` pushes the session branch and
merges `--no-ff` into the default branch with the repo test gate).
Nothing pushed from this session per dispatch rails.

## Notes / follow-ups

- Same fragile pattern still exists in `scripts/bench/dispatch-triage/label.py`
  (`parents[3]`) and `scripts/bench/kkmac-classes/score.py` (`parents[2]`,
  `_DEVNEST` path) — not carded; flag if they ever run outside a full
  checkout.
- No `pipeline: ci` on the card; merge gate's fixed pytest list does
  not cover `scripts/bench/` — verified manually as above.

lessons:
- `Path(__file__).resolve().parents[N]` is a depth assumption, not a
  repo-root lookup — it silently resolves wrong (not just IndexError)
  whenever the file sits at an unexpected depth. Walk up for markers
  (.git works as a file in linked worktrees) with a layout/cwd fallback.
- chaba bench scripts are standalone (no shared imports) — path helpers
  must be duplicated per file, since lone-file copies are a real use
  case for these tools.
