# Dispatch outcome — rust-tooling-exploration-catalog (BEN-3293 direction card)

Date: 2026-12-30 · Host: mn01 · Branch: dispatch/20261230-105220-direction-card-from-ben-3291-r
Prior failures: 2x on tony-omen 2026-12-29 (exit=1 in ~4s wall — executor infra
failure on the claude route, not task work; this run fell back to devin and ran clean).

## What this run did

Verify-and-record closeout. The card's DONE-WHEN was already satisfied by the
2026-12-25 spike dispatch (PR #439); this run verified each item live in the
tree and filled the two gaps the truncated comms left:

1. Verified spike permanence: `scripts/devin/rust-bench/{drift_rearm.rs,
   audit-sample.txt,README.md}` on master + manifest
   `reference.rust_drift_rearm_bench` (class=catalog-only, delivery=manual,
   scope=bench, update_policy=none — inert to deploy consumers).
2. Verified log-shipper profile exists in comms (idc03, 2026-12-25: 3.79s CPU
   per ~2min wall for 763 docs — I/O-bound).
3. Posted consolidated TIER-2 GO/NO-GO comms (the 12-25 verdict post truncated
   mid-sentence at "TIER-2 GO/NO"): log-shipper.py all lanes NO-GO
   (I/O-bound), host-logs-drain.py NO-GO (low-frequency admin tool),
   Vector/logsender/witness stay watch-list (trigger unmet + Vector lacks
   MDDB sink).
4. Did the _rs inventory the 12-25 comms flagged as next exploration:
   rust/board-scan ships 4 sha256-pinned Rust bins (cards-dump,
   report-ledger-rs, board-invariants-rs, ref-dup-audit-rs) with Python shims —
   the production pattern is "port CPU-bound scan half, keep thin Python door".
5. Wrote durable decision record:
   `docs/ssot/jobs/infrastructure/2026-12-30-rust-tooling-tier2-verdict.yml`.

## Result

Direction card fully satisfied — no further spikes warranted now. Tier-1
(new tools on fragile hosts → Rust from day one) stands as policy; tier-2
produced NO-GO across all host-logs producers; tier-3 untouched. uv
evaluation already lives in card `uv-fleet-python-tooling-standard`
(OPS-3296). Rust CLI arsenal adoption left as Tony decision (preserved in
card spec + verdict file).

## How to verify

- `ls scripts/devin/rust-bench/` and `python3 -c "import json;print(json.load(open('scripts/devin/runner-tooling.manifest.json'))['reference'])"`
- Card comms 2026-12-30: TIER-2 GO/NO-GO + _RS INVENTORY posts.
- `docs/ssot/jobs/infrastructure/2026-12-30-rust-tooling-tier2-verdict.yml`
- `rust/board-scan/src/bin/` for the four shipped Rust binaries.

spec_coverage:
  - item: "direction carded (this)"
    status: done
    note: "card rust-tooling-exploration-catalog exists; this dispatch is its closeout"
  - item: "spike in repo+manifest"
    status: done
    note: "verified live: scripts/devin/rust-bench/ + manifest reference.rust_drift_rearm_bench (PR #439 merged 2026-12-25)"
  - item: "log-shipper profile measured"
    status: done
    note: "2026-12-25 idc03 measurement in card comms: I/O-bound, 3.79s CPU/~2min wall"
  - item: "go/no-go per tier-2 candidate recorded in comms"
    status: done
    note: "consolidated verdicts posted 2026-12-30 (log-shipper NO-GO, host-logs-drain NO-GO, Vector/logsender/witness watch-list)"
  - item: "NEXT ACTION (a) land spike in-repo + manifest entry"
    status: done
    note: "landed via PR #439 2026-12-25; re-verified in tree this run"
  - item: "NEXT ACTION (b) measure log-shipper CPU profile on idc03"
    status: done
    note: "done inline 2026-12-25; I/O-bound verdict recorded"
  - item: "NEXT ACTION (c) evaluate uv as pip/pipx replacement — separate card if pursued"
    status: done
    note: "already carded: uv-fleet-python-tooling-standard (OPS-3296, backlog) — no duplicate filed"

lessons:
  - Card comms storage truncates long posts (~560 chars) — split verdict/comms into multiple short posts or the tail is silently lost.
  - Verify-only dispatches on satisfied cards: check card comms + live tree first; the real remaining work was recording truncated verdicts and doing the flagged _rs inventory inline.
  - tony-omen claude executor failed 2x in ~4s (infra, not task) — fallback to devin lane on mn01 ran clean; executor-route failures burn attempts, not work.
  - rust/board-scan is the established Rust-port template: CPU-bound scan half in Rust + sha256-pinned manifest leaf + Python shim keeps the interface.
