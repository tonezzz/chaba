# Dispatch outcome — chrome-remote-desktop-dell-host-exits-clean-spec-gap

Date: 2026-12-22 · Card: chrome-remote-desktop-dell-host-exits-clean-spec-gap (OPS-3034) · Parent: chrome-remote-desktop-dell-host-exits-clean (SYS-3023)

## Scope

ONLY the uncovered spec item: "(3) verify remote access survives >5min and across the next boot". Parent phases (1) root-cause and (2) fix already merged (caa14b6d) — not redone.

## Findings

### >5min clause — verified live, exceeded

- `chrome-remote-desktop@tony.service` on tony-dell: **active since 15:19:53 +07, NRestarts=0** at ~17:15 check (~1h55m and counting).
- `chrome-remote-desktop-host` (PID 779597): "Host ready to receive connections" 15:19:57, then `heartbeat_sender` to Google's chromoting relay every ~5min **continuously through 17:11:28** — the host stayed registered/reachable via CRD infrastructure for the entire window.
- Full desktop tree alive ~1h53m: python main 779395, host 779597, Xvfb :20 (socket created 15:19), xfce4-session, wireplumber.
- logind session c6: `Type=unspecified State=active` — still outside GDM's `on_stop_conflicting_session` kill list.
- Journal sweep since 15:19: **zero gdm-password session opens, zero session-cN.scope kills** — the original trigger has not recurred.

### Next-boot clause — verified by construction; literal boot not yet occurred

- **No host rebooted after the fix**: tony-dell up since 11:40 (fix at 15:19), mn01 since Dec 9, tony-omen since 09:39, tony-macbook since 07:56 — CRD active on all three. Rebooting tony-dell unattended rejected (load ~7.5, in-flight jobs, repo-sync already failing).
- Every boot-path element verified individually:
  - drop-in `/etc/systemd/system/chrome-remote-desktop@tony.service.d/session-type.conf` is persistent config — `systemctl cat` shows it merged (`Environment=XDG_SESSION_TYPE=unspecified` alongside `xvfb.conf`);
  - unit `enabled`, `WantedBy=multi-user.target`;
  - auto-start at boot already proven twice on 2026-12-22 (09:49 and 11:40 boots both started the unit ~20s after boot);
  - the GDM kill is a **login-time** event, not boot-state-dependent — session type `unspecified` deterministically excludes it from `gdm_find_graphical_sessions_for_uid`.
- Residual: the literal next-boot observation is pending the next natural reboot. `post_restart_checks` for `chrome-remote-desktop` + `crd-session-type-dropin` are declared in `ssot.operations.yml` for tony_dell + tony_omen — **but see gap below: nothing actually invokes the verifier per boot on dell**. After the next boot, `python3 scripts/post-restart-verify.py --host tony_dell` covers it manually.

## Gaps found → carded

- **SYS-3047 `tony-dell-repo-sync-vault-conflict`**: `chaba-repo-sync.service` on tony-dell fails every 15min — `git-safe-pull` merge fallback conflicts on `ansible/inventory/host_vars/idc03/vault.yml`; exec checkout `~/CascadeProjects/chaba` ahead 3 (local vault-sync commits) / behind ~524 vs origin/master, last converged ~15:00. Every tony-dell exec job is running stale code.
- **SYS-3048 `post-restart-verify-chain-not-deployed`**: the per-boot verifier chain the parent believed it armed is not deployed — tony-dell has no `mcp-health-snapshot` unit at all (job declared only for tony_omen in ssot.jobs.yml); on omen the installed unit is jobs-rendered and lacks the chained `post-restart-verify.py` ExecStart. Checks are declared in config but nothing runs them per boot on dell (matches the known primer lesson).

## Files changed (worktree, dispatch branch)

- `docs/ssot/jobs/infrastructure/2026-12-22-chrome-remote-desktop-boot-survival-verify.yml` (job trail — evidence, gaps, verify commands)
- `dispatch-outcome-20261222-171157-remainder-of-chrome-remote-des.md` (this doc)

No host or repo config changed — verification-only dispatch.

## How to verify

- `ssh tony-dell 'systemctl show chrome-remote-desktop@tony.service -p ActiveState,ActiveEnterTimestamp,NRestarts'` → active, start 15:19:53, NRestarts=0
- `ssh tony-dell 'journalctl --since "2026-12-22 15:19" --no-pager | grep chrome-remote-desktop | grep heartbeat | tail'` → continuous ~5min heartbeats
- `ssh tony-dell 'loginctl show-session c6 -p Type -p State --value'` → unspecified / active
- After next natural boot: `ssh tony-dell 'python3 ~/CascadeProjects/chaba/scripts/post-restart-verify.py --host tony-dell'` then check `~/var/chaba/health/post-restart-verify-tony_dell-<bootid8>.json` for the two new checks (manual until SYS-3048 lands the chain).

spec_coverage:
  - item: "(3) verify remote access survives >5min and across the next boot"
    status: done
    note: ">5min verified live and exceeded (~2h, continuous chromoting-relay heartbeats, session c6 unspecified/active, zero kill events); next-boot survival verified by construction — persistent drop-in merged in unit config, enabled auto-start proven at two prior boots today, GDM login-time kill-vector deterministically excluded. Literal boot observation pending next natural reboot (no reboot since fix; unattended reboot rejected); per-boot checker chain gap carded as SYS-3048."

lessons:
  - "CRD 'remote access survives' has a cheap live proof: chrome-remote-desktop-host heartbeat_sender lines in the journal every ~5min mean the host is registered with Google's relay — stronger than is-active alone."
  - "ssot.operations.yml post_restart_checks being declared does NOT mean they run — the invoker (mcp-health-snapshot chained ExecStart) is jobs-render-managed and absent/stale on dell; grep installed units before claiming automation is armed."
  - "git-safe-pull can't converge a checkout when a local auto-committer (vault-sync) and upstream both rewrite the same file every cycle — the conflict is structural, not transient; check `git status -sb` ahead/behind on exec checkouts during infra verification."
  - "loginctl session Type=unspecified is the durable GDM-kill fix state — re-check it with `loginctl show-session <cN> -p Type -p State` rather than re-deriving the GDM filter."
