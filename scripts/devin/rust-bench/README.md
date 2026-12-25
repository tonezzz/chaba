# rust-bench — Rust spike artifacts (BEN-3291 / BEN-3293)

Benchmark spike: dependency-free Rust port of the
`scripts/board/runner-drift-rearm.py --audit-file --dry-run` path.

- `drift_rearm.rs` — 167 lines, no crates (hand-rolled SHA-256 + matchers +
  JSON writer). `rustc -O` → ~382 KB stripped static binary.
- `audit-sample.txt` — synthetic audit transcript for parity + timing.

## Results (tony-dell, 2026-12-25, min-of-10 cold runs)

| Workload | Python | Rust | Ratio |
|---|---|---|---|
| dry-run, 336-line audit | ~0.09 s / 20.9 MB RSS | ~0.001 s / 2.1 MB | ~90x / ~10x |
| dry-run, 102k-line audit | 0.28 s / 42 MB | 0.09 s / 9.9 MB | ~3x / ~4x |

Output parity verified byte-identical (`findings`, `report_findings`,
`fingerprint`) against the Python implementation.

## Verdict

Speed alone does not justify porting existing tools — these run a few times
per day. The real Rust argument is **dependency immunity** (no python3/pyyaml
on host). Best fit: NEW tools on fragile hosts (edge/phone). See card
BEN-3293 `rust-tooling-exploration-catalog` for the tier framework and
GitHub candidate survey. Full writeup also in devin-kb
`docs/tools/rust-spike/`.

## Catalog status

Registered in `runner-tooling.manifest.json` under `reference` — cataloged
for future reference, never byte-managed, never deployed to `~/.local/bin`.
