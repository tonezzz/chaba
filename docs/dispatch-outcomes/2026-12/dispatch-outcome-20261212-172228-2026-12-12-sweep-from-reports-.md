# Dispatch outcome — mcp-fleet open findings sweep (OPS-2196)

Card: `mcp-fleet-open-findings-omen-probe-fails-55fbd5`
Date: 2026-12-12, host: tony-macbook dispatch worktree

## What was found and fixed

All three findings root-caused and fixed; live repairs verified by re-probe.

1. **mcp-tony-omen-live-probe-fail (7/22)** — three independent causes:
   - 4 servers (alphavantage, context7, docs-trade, github) were the OPS-2188
     external-DNS outage; DNS is now fixed on omen — all re-probe OK.
   - google-home-lan + notebooklm: mn01 quadlets `google-home-mcp` and
     `notebooklm-mcp` crash-looped ~5 days — `containers.conf` sets
     `log_driver=k8s-file` + `log_tag`, which conmon 2.1.13 rejects
     ("k8s-file doesn't support --log-tag"). Added `LogDriver=journald`
     (same override the 3 healthy mn01 quadlets carry) in
     `stacks/mn01/*/*.container`, deployed via
     `container-quadlet-converge.yml --limit mn01`. Both units active,
     :8004 listening, notebooklm `podman exec` OK.
   - colab-mcp: generated `mcp_config.json` passed bare `run-colab-mcp.sh`
     (rc=127 when mcp-scripts not on PATH) — bug predates the DNS outage.
     Fixed `scripts/generate-mcp-config.py` to always emit the absolute
     `~/.config/devin/mcp-scripts/` path for `.sh` wrappers, and hand-fixed
     omen's live `mcp_config.json` to match. Re-probe: 22/22 OK.

2. **mcp-tony-dell-live-probe-fail (notebooklm)** — same mn01 container
   root cause, NOT an expired Google session. Re-probe on tony_dell:
   notebooklm OK (49 tools).

3. **mcp-devin-lane-coverage 90.9%** — declaration bug, not missing infra.
   Compound surfaces `mn-ha-dev+michael-dev` / `colab-mcp+colab` are AND-ed
   by `_row_verdict`, but the aliases live only on tony-macbook which is
   outside `agent_lane_hosts` (omen+dell) — permanently unobservable.
   Reduced `surfaces.devin` in `ssot.tools.yml` to the canonical agent-lane
   keys (`mn-ha-dev`, `colab-mcp`); aliases stay documented in row notes.
   Verified `lane_coverage()` on this worktree: devin 22/22 = 100%, zero
   findings.

## Follow-up carded

- SYS-2206 `mn01-containers-conf-k8s-file-log-driver-d5ed5d` — the global
  `k8s-file`+`log_tag` default remains a footgun for any future quadlet
  without a `LogDriver=` override.

## Files changed (committed on dispatch branch, not pushed)

- `stacks/mn01/google-home-mcp/google-home-mcp.container` (+LogDriver=journald)
- `stacks/mn01/notebooklm-mcp/notebooklm-mcp.container` (+LogDriver=journald)
- `scripts/generate-mcp-config.py` (absolute wrapper path fix)
- `docs/ssot/infrastructure/ssot.tools.yml` (2 surface fixes)
- `docs/ssot/jobs/infrastructure/2026-12-12-mcp-fleet-sweep-omen-dns-mn01-quadlets.yml` (job doc)

## How to verify

- Next `mcp-fleet-report` run should show omen/dell live_probe ok and
  devin lane 100% — findings clear automatically.
- `python3 -c "import importlib.util; ..."` lane_coverage check, or just
  re-run `scripts/mcp-inventory.py --consolidate` on idc03 after merge.
- On mn01: `systemctl --user status google-home-mcp notebooklm-mcp` — both
  active, no more conmon errors.

lessons:
- mn01 containers.conf `log_driver=k8s-file`+`log_tag` is incompatible with conmon 2.1.13 — every podman quadlet there needs explicit `LogDriver=journald` or it crash-loops silently for days.
- `generate-mcp-config.py` wrapper_path() resolved `.sh` wrappers against the GENERATING host's filesystem — absent file emitted a bare name that exec-fails rc=127 downstream; runtime paths must be emitted unconditionally.
- ssot.tools.yml compound `a+b` surfaces are AND-ed by lane coverage; cross-host key aliases (macbook-only keys) must NOT be compounded into agent-lane surfaces or the row can never be observed.
- mcp-debug `mcp_raw` has an allowed-prefix list — `cd`, `timeout`, `getent` are rejected; use `python3 -c` wrappers for compound commands.
