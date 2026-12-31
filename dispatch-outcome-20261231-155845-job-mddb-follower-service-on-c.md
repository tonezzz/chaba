# Dispatch outcome — job-mddb-follower-con01-bind-addr

## What was found

On `con01`, `mddb-follower.service` is a user-scope Podman quadlet generated from `~/.config/containers/systemd/mddb-follower.container` (canonical repo source: `stacks/con01/mddb-follower/mddb-follower.container`, converged by `ansible/playbooks/container-quadlet-converge.yml` — not `ssot.jobs.yml` / `jobs-units-converge.yml`).

Inspection of `journalctl --user` around `con01` boot (`2026-12-30 00:42:45 +07`) showed:
- `mddb-follower.service` started at `00:43:10` (`After=network-online.target`, which cannot order against system-scope `tailscaled.service`), while `tailscale0` did not acquire `100.72.146.39` until `~00:46:34` (~230s post-boot).
- Attempt 0 spent 2m20s opening `mddb.db` and loading vector indexes, then failed `openListener` at `00:45:37` (`listen tcp 100.72.146.39:11123: bind: cannot assign requested address`).
- Once OS page cache was warm, restarts 1–10 each failed in ~1s (`00:45:37`–`00:45:56`). Because the unit had no `RestartSec=` (default `100ms`), it burned through `StartLimitBurst=5` within `StartLimitIntervalSec=10s` at `00:45:56` (restart counter 11) — 38 seconds before `tailscale0` came up at `00:46:34` (sibling `con01` containers `ollama`, `n8n`, `immich-server`, `tei-rerank-bge` hit the same bind error until `00:46:34` but survived via `RestartSec=5..10`).
- A manual start at `01:11:58` succeeded; as of `2026-12-31 16:00+07`, `mddb-follower.service` is `active (running)` (`NRestarts=0`, `/v1/health` healthy, `/v1/replication/status` `connected=true`, `lag_entries=0`).

## What changed

- `stacks/con01/mddb-follower/mddb-follower.container`: kept the tailnet-only bind (`100.72.146.39:11123/:11124`) instead of binding `0.0.0.0` (since `con01` is a public VPS and `mddb-follower` runs with `MDDB_AUTH_ENABLED=false` and `MDDB_TLS_ENABLED=false`), and added to `[Service]`:
  - `ExecStartPre=/bin/sh -c 'for i in $(seq 1 60); do /usr/bin/ip -4 -o addr show dev tailscale0 up 2>/dev/null | grep -Fq "100.72.146.39/" && exit 0; sleep 5; done; echo "mddb-follower: 100.72.146.39 not present on tailscale0 after 300s" >&2; exit 1'`
  - `RestartSec=10` (prevents `StartLimitBurst=5` exhaustion if `tailscale0` flaps during startup)
  - `TimeoutStartSec=360` (covers the up-to-300s `ExecStartPre` wait plus container startup; default `90s` would kill `ExecStartPre` before `tailscale0` comes up at ~230s)
- `docs/ssot/jobs/infrastructure/2026-12-31-con01-mddb-follower-bind-addr.yml`: recorded diagnosis, decision, and deploy/rollback instructions.

## Verification

- Shell check on `con01`: `/bin/sh -c 'for i in $(seq 1 2); do /usr/bin/ip -4 -o addr show dev tailscale0 up 2>/dev/null | grep -Fq "100.72.146.39/" && echo "PASS" && exit 0; sleep 1; done; ...'` -> `PASS`.
- Quadlet generation + systemd verification on `con01`: `podman-user-generator` against the edited `mddb-follower.container` emitted `ExecStartPre`, `RestartSec=10`, and `TimeoutStartSec=360` into `mddb-follower.service`, and `systemd-analyze --user verify` exited 0 with no warnings.
- SSOT validation: `yaml.safe_load` -> `YAML OK`, `scripts/ssot-prose-smell.py --file docs/ssot/jobs/infrastructure/2026-12-31-con01-mddb-follower-bind-addr.yml` -> `0 flagged value(s)`.
- Live host deploy was NOT run from this dispatch worktree (per dispatch rails; controller is `tony-dell`).

## How to verify after merge & deploy

From `tony-dell` (`~/CascadeProjects/chaba`):
1. `scripts/ansible-run.sh playbooks/container-quadlet-converge.yml --check --diff --limit con01`
2. `scripts/ansible-run.sh playbooks/container-quadlet-converge.yml --limit con01`
3. `ssh con01 'systemctl --user restart mddb-follower.service && systemctl --user show mddb-follower.service -p ExecStartPre -p RestartSec -p TimeoutStartUSec -p ActiveState && curl -sf http://100.72.146.39:11123/v1/health'`

```yaml
spec_coverage:
  - item: "Diagnose mddb-follower.service bind: cannot assign requested address (restart x11) on con01"
    status: done
    note: "Verified from con01 Dec 30 boot journal: tailscale0 took ~230s while default RestartSec=100ms exhausted StartLimitBurst=5 in 10s"
  - item: "Fix quadlet via ExecStartPre wait-for-tailscale/address check (preserving tailnet-only bind)"
    status: done
    note: "Updated stacks/con01/mddb-follower/mddb-follower.container with ExecStartPre (300s poll on tailscale0), RestartSec=10, TimeoutStartSec=360; generator + systemd-analyze verify passed on con01"
  - item: "Deploy updated quadlet to con01 and verify live unit properties"
    status: not-done
    note: "Not deployed from dispatch worktree per rails; requires container-quadlet-converge.yml --limit con01 from tony-dell after merge (card ansible: field currently cites jobs-units-converge.yml)"
```

lessons:
- On `con01` (Contabo VPS), `tailscale0` can take ~4 minutes after boot to receive `100.72.146.39` (because `eth0` subnet routing and `tailscaled` come up late); user units waiting on `tailscale0` need `TimeoutStartSec` > the poll window (default 90s is too short) and `RestartSec=10` so `StartLimitBurst=5` in 10s does not trip.
- `mddb-follower.service` on `con01` is a Podman quadlet (`stacks/con01/mddb-follower/mddb-follower.container`) converged by `ansible/playbooks/container-quadlet-converge.yml`, not a `ssot.jobs.yml` unit converged by `jobs-units-converge.yml`.
- Quadlet `.container` `[Service]` sections pass `ExecStartPre=`, `RestartSec=`, and `TimeoutStartSec=` verbatim through `podman-user-generator` (Podman 4.9.3 on `con01`), verifiable non-destructively via `QUADLET_UNIT_DIRS=<tmp>` + `systemd-analyze --user verify`.

Summary: Root-caused `mddb-follower.service` on `con01` dying with `bind: cannot assign requested address` (restart counter 11) during the `2026-12-30 00:42:45` reboot: `tailscale0` did not carry `100.72.146.39` until ~230s post-boot, and once OS page cache was warm `mddb-follower` had no `RestartSec` (default 100ms) so it exhausted `StartLimitBurst=5` inside 10s at `00:45:56`—38s before `tailscale0` came up. Updated `stacks/con01/mddb-follower/mddb-follower.container` to keep the tailnet-only bind on `con01` (public VPS) and added an `ExecStartPre` poll for `100.72.146.39/` on `tailscale0` (up to 300s), `RestartSec=10`, and `TimeoutStartSec=360`, plus recorded the trail in `docs/ssot/jobs/infrastructure/2026-12-31-con01-mddb-follower-bind-addr.yml`; verified via `podman-user-generator` and `systemd-analyze --user verify` on `con01` (live deploy remains to run via `ansible/playbooks/container-quadlet-converge.yml --limit con01` from `tony-dell` after merge).
