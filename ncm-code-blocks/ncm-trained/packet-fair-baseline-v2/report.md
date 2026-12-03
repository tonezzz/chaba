# packet-fair-baseline-v2 — scaffold, not run

Created honestly as a missing-packet scaffold. **No provider calls, no paid spend, no source edits to existing tools, no retune, no adoption, no routing, no promotion.**

Not a valid V2 artifact yet:

- no pinned unseen heldout with `>=312` scored cells;
- no recorded local + frontier `live.json` outputs;
- no `live.json` hash / corpus hash / block-list hash / code revision pin;
- no provider-free replay `mismatches=0`, `providers_called=0` proof;
- `frontier_non_degeneracy=false`;
- **P0-ROBUSTNESS-V2 NOT RUN; current P0 NOT PASSED; P1 NOT STARTED.**

To make this a real `packet-fair-baseline-v2`, record outputs under unchanged protocol on a pre-pinned unseen heldout, then recompute provider-free replay with `mismatches=0` and `providers_called=0`. Provider recording needs separate explicit approval; paid provider needs explicit cap.
