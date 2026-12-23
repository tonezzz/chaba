# Dispatch outcome — ollama-fleet-tune-bench-ansible (BEN-1734)

Date: 2026-12-04 · Branch: `dispatch/20261204-150207-goal-tune-the-local-ollama-fle` · Commit: `23eaccbc99e` (37 files, +6029/-32)

## What changed

**New gated Ansible convergence** — `ansible/playbooks/ollama-tune.yml` owns all `OLLAMA_*` env across the new `ollama_hosts` inventory group (tony-dell, tony-omen, idc02, idc03; kk-mac deliberately excluded). Modes `snapshot|apply|verify`; apply hard-gated on `-e ollama_tune_approved=true -e card_id=...`; per-host kinds (idc02/idc03 rootless quadlet `Environment=` lines, tony-dell system drop-in, tony-omen user drop-in); change-detection so ollama only restarts when config actually changed; backups to `~/.local/share/chaba-backups/ollama-tune/<ts>/`; verify asserts env via `podman exec printenv` for quadlets (systemctl doesn't show container env) plus `/api/version` + `/api/ps`.

**Applied + verified fleet-wide.** idc02 was a config no-op (live already matched desired — no restart of the busy embed lane). idc03, tony-dell, tony-omen converged and restarted cleanly. Verify green on all 4 hosts. KV-quant flag stayed off (not bench-gated this run); `ollama_tune_upgrade` stayed false (idc03 remains 0.35.1 — separate decision).

**Bench tooling** — `scripts/bench/ollama-parallel-probe.py` (N-way concurrent `/api/generate` sweep + `/api/embed` probe, ssh transport, JSON out) and `model-speed.py` gained ollama-over-ssh transport, `--label`, `rss_ssh`, and a fixed remote VmHWM probe (`llama-server` pattern — `"ollama runner"` matched nothing).

**Drift fix** — `stacks/idc02/ollama/ollama.container` now declares `KEEP_ALIVE=-1` + `MAX_LOADED_MODELS=2` to match live (MEM-1576 embed-residency pin).

**Docs/SSOT** — runbook `docs/kb/ollama-tune.md` (env table, per-host values, bench commands, rollback); report `docs/reports/ollama-tune-2026-12-04.md` + 25 durable bench JSONs under `docs/reports/ollama-tune-bench-2026-12-04/`; jobs SSOT `docs/ssot/jobs/bench/2026-12-04-ollama-fleet-tune.yml`; `ssot.llm-gateway.yml` provider notes now point at the playbook; tony-dell/kk-mac lane KB pointers updated.

## Measured results (before → after)

| Host | Finding |
|---|---|
| idc03 | N=2 aggregate **0.89 → 1.44 tok/s (+62%)** — the NUM_PARALLEL=2 effect. N=4 still saturates/timeouts both sides. Decode roughly unchanged (contention-bound). |
| tony-omen | decode 0.52 → 27.32 t/s — **GPU offload surfaced after restart** (`offloaded 25/25 layers`), infrastructure recovery not env effect; parallel after: N=1 24.3, N=2 35.3, N=4 26.0 t/s aggregate. |
| tony-dell | generate probes timed out before AND after (lane starved — needs CPU headroom/smaller model, not env vars); embed improved 8805ms → 5004ms median. |
| idc02 (control) | no env change, no restart — embed walls swung ~10x between windows (bge-m3 995→12147ms) on production traffic alone. Proves embed wall-time is traffic-bound. |

Post-apply runner RSS VmHWM sums captured per host (before-RSS unavailable — documented gap): dell ~3.97GB/2 runners, idc03 ~2.99GB/2, omen ~1.96GB/2, idc02 ~2.25GB/5.

## Open item

Board request `tony-omen-ollama-keep-alive-card-safe-se-4db225` still unanswered at closeout: omen's `OLLAMA_KEEP_ALIVE=-1` embed pin vs card's 30m default. `-1` was kept live (matches pre-change state); report documents the request as open. No answer arrived in `answers.jsonl`.

## How to verify

- `ansible-playbook ansible/playbooks/ollama-tune.yml -e ollama_tune_mode=verify` → green on all 4 hosts.
- `git show 23eaccbc99e --stat`; report at `docs/reports/ollama-tune-2026-12-04.md`.
- Live env spot-check: `ssh tony-dell systemctl show ollama -p Environment`, `ssh tony-omen systemctl --user show ollama -p Environment`, `ssh idc02 'podman exec ollama printenv | grep OLLAMA'` (same for idc03).

## Notes for merger

Worktree is ~239 commits behind origin/master (pre-commit warned). Per dispatch rules I did not push/rebase — the dispatcher merge flow handles it. Pre-commit gates all passed: ansible-lint, SSOT YAML validation, SSOT optimization (had to compress `ssot.llm-gateway.yml` additions to stay ≤350 lines — checker counts wc+1).

lessons:
- ssot-optimize gate counts file lines as `split('\n')` length — a file at `wc -l`=350 reports 351 and fails the 350 threshold; keep SSOT edits net-neutral or compress.
- `systemctl show -p Environment` does NOT reflect quadlet container env — verify rootless podman ollama via `podman exec ollama printenv`.
- `"ollama runner"` process-name grep matches nothing on ollama ≥0.40 — remote VmHWM probes must target `llama-server`.
- Non-stream `/api/generate` probe must POST to `/api/generate`, not the base URL (405 surfaces as misleading JSON parse errors on saturated hosts).
- Changing an env var that unblocks GPU offload (omen restart) can dwarf the env effect itself — attribute before/after deltas carefully in reports.
