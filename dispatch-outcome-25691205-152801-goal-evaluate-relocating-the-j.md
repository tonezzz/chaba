# Dispatch outcome — jev-stack-relocation-eval (OPS-1825)

Read-only evaluation of relocating the jev decision stack off memory-pressured idc02 (MEM-1812 follow-up). No host mutations; all probes were curl/systemctl/journalctl reads plus repo/SSOT grep.

## Deliverable

`docs/ssot/jobs/infrastructure/2026-12-05-jev-relocation-eval.yml` — full consumer table, verdicts, failure-mode analysis, and a phased migration plan for the follow-up gated card. Card comms posted with the verdict summary.

## Key findings

- **jevos (:8017)**: production lane classifier consumed fleet-wide — JEV_LANE=1 verified on runner-agents on idc03, idc02, tony-omen, tony-dell, mn01; all default to hardcoded `http://100.123.163.11:8017` (JEVOS_URL env override exists but is unset everywhere). idc03 already runs a healthy jevos (NRestarts=0, up since 04:30) **but bound to 127.0.0.1 only** — the "dual-active" SSOT note is half-true; it is a warm standby invisible to tailnet consumers. **Recommendation: move to idc03** — rebind `--host 100.102.134.91`, dual-run verify with lane-classify-probe, flip JEVOS_URL, soak, then stop idc02 copy. Marginal RAM ≈ 0 (service already resident under 1.6G cap).
- **open-jev (:8777)**: ssot.model-routing.yml's "dormant" label is **wrong**. Live consumers verified in journal + secrets envs: `ADA_COMMAND_LLM_URL=http://100.123.163.11:8777` in idc03 `ada-chaba.env` + `ada-ha-tony.env` and omen `ada-kk-dev.env` (~150 real POSTs/day at ~15min cadence), plus `noul-gate.py` default and `nest-overview.py` heavy-a probe. **Verdict: MOVE, not retire.** Recommended target **con01** (measured 18.7G avail — capacity doc's 6.3G is stale; ~189ms EU RTT fine for queue-time advisory calls). omen:8777 is the identical model but documented-saturated (429s, load 13, broken NVML); idc03 has no headroom for a 3.4G torch service.
- **Failure mode**: jevos down → `classify_lane` falls back to `devin` lane fleet-wide (kw matches still win first) — cost/latency blast radius, not misrouting. open-jev down → degraded command-lane advisory only.
- **Side findings**: `ada-ha-tony.env` `ADA_JEV_URL=http://100.102.134.91:8778` points at a dead port (idc03 jev-student parked); idc02 jevos NRestarts is now 3 (was 1 at MEM-1812 dig time) — flapping continues.

## How to verify

- Report: `docs/ssot/jobs/infrastructure/2026-12-05-jev-relocation-eval.yml`
- Live checks reproduced: `curl http://100.123.163.11:8017/health` (200), `curl http://100.102.134.91:8017/health` (refused — localhost-bound), `curl http://100.123.163.11:8777/health` (200), journalctl POST counts on idc02/omen open-jev units.

lessons:
- ssot "dual-active" claims need a tailnet-curl check, not just `systemctl is-active` — idc03 jevos was healthy but bound to 127.0.0.1, invisible to every consumer.
- "Dormant" labels in ssot.model-routing.yml drifted: idc02 open-jev had live production consumers (ADA_COMMAND_LLM_URL in three secrets env files) — always grep secrets envs + journal POST counts before calling a lane dead.
- JEVOS_URL env override exists but is set in NO unit/drop-in — the hardcoded `100.123.163.11:8017` default in dispatch_repos.py is the real pin; flips need env drop-ins or a code-default change.
- Secrets env files on remote hosts are the consumer map of last resort: `grep -hE "8777|8778|8017" ~/.config/secrets/*.env` per host revealed the true :8777 consumers.
