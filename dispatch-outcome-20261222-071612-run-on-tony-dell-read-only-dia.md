# Dispatch outcome — xrdp-consumer-failure-readonly-diagnosis

Read-only diagnosis of the xrdp consumer failure on tony-dell, window since
OPS-2947 apply (~2026-12-21 21:43 +07) plus Tony's later reconnect attempt.
All evidence gathered via SSH from tony-omen as user `tony` (adm group); no
mutations, no restarts, no sudo.

## Verdict

**The UFW tailnet-only hardening is exonerated. The failure is an intermittent
xrdp child-process SIGSEGV during RDP session-reconnect negotiation — a bug
class that predates the firewall change.** Recommendation: **(a) targeted
repair path — retry-first, then an approved xrdp restart if it persists; do
NOT roll back `xrdp_tailnet_only`.**

## Evidence

### Services / listener (producer proof — healthy)
- `xrdp.service`, `xrdp-sesman.service`: active + enabled.
- Listener `*:3389` present (pid 5377).
- `/etc/ufw/user.rules` + `user6.rules` mtime = 2026-12-21 21:43 (the apply).

### Live session state — desktop is NOT broken
- Session `:10` alive 17h25m: `xrdp-sesexec` pid 46997, `Xorg :10` pid 47002,
  `xrdp-chansrv`, `lxqt-session`, `openbox`, `pcmanfm-qt`, `lxqt-panel` all
  running as tony. Created 13:51 12-21 (pre-hardening), survived the apply.
- `KillDisconnected=false` in sesman.ini — disconnected sessions persist by design.
- Sockets: X0, X10, X99 in /tmp/.X11-unix (X99 unrelated/pre-existing).
- `~/.xsession-errors` tail clean (last write 13:51 at session start).
- `.xorgxrdp.10.log` last client disconnect ~17:54 12-21 (g_sck_recv failed).

### Failure signature — reaches auth/session setup, then child SIGSEGV
Client = `100.92.65.6` (chaba-phone tailnet) via aFreeRDP (`aFreeRDP-f2ae25`).

Timeline (`/var/log/xrdp.log`, `/var/log/xrdp-sesman.log`):

| when (+07) | event |
|---|---|
| 12-21 13:51 | session :10 created, login OK |
| 12-21 17:34:21→25 | reconnect attempt → `dynamic_monitor_open_response: error`, `xrdp_channel_process failed`, **SIGSEGV** (child 602513); apport `/var/crash/_usr_sbin_xrdp.0.crash` written 17:34 |
| 12-21 17:37:31 | retry → same two ERROR lines, but login succeeded, `++ reconnected session ... display :10.0`, connected to Xorg pid 47002; stayed up until client drop 17:40:52 |
| 12-21 17:53:05 | another reconnect → same ERROR lines, succeeded, reconnected :10; client drop 17:54:31 |
| 12-22 07:07:52 | conn 1: TLS+login screen OK, idle ~26s, `SSL_read: I/O error` (client-side abort) |
| 12-22 07:08:24→30 | conn 2: TLS OK, `login request for tony`, sesman `logged in`, then `dynamic_monitor_open_response: error` → `xrdp_channel_process failed` → **SIGSEGV** (child 2223950) before session-create request reached sesman |

Key points:
- The identical `dynamic_monitor_open_response: error` + `xrdp_channel_process
  failed` pair appears on BOTH crashing (17:34, 07:08) and succeeding (17:37,
  17:53) attempts — it is a flaky race in the dynamic-monitor/DRDYNVC channel
  during reconnect, not deterministic.
- **The 17:34 SIGSEGV is ~4h before the OPS-2947 UFW apply (21:43).** UFW only
  gates new TCP flows; it cannot cause a userspace SIGSEGV inside an
  established TLS session, and post-apply connections demonstrably reach
  authentication and session setup (login for tony succeeded at 07:08:30).
- xrdp 0.10.1-4.1ubuntu0.1 (Ubuntu package).

### UFW posture — partially verified (read-only limit)
- Cannot run `ufw status`/`nft`/`iptables` — no NOPASSWD sudo for those;
  `/etc/ufw/user.rules` is root:root 640.
- Best available evidence: apply-card verified `deny(incoming)`, only
  `3389/tcp on tailscale0 ALLOW` at 21:47; rule files untouched since 21:43;
  connections from tailscale IP 100.92.65.6 arrive and complete TLS+auth —
  consistent with tailnet-only posture working as intended.
- Residual: cannot independently re-confirm "no broad LAN 3389 rule" from this
  account; needs one `sudo ufw status | grep 3389` (read-only) if wanted.

### Rollback readiness (identified, NOT executed)
- Documented: `scripts/ansible-run.sh playbooks/remote-access-xrdp-tailscale.yml
  --limit tony-dell -e remote_access_apply=true
  -e card_id=phone-remote-access-tailscale-rdp -e xrdp_tailnet_only=false`
  (docs/ssot/jobs/infrastructure/2026-12-21-xrdp-tailnet-only-tony-dell.yml).
- Evidence says rollback is NOT indicated — reverting UFW would not fix a
  SIGSEGV and would re-open LAN RDP for no benefit.

## Recommendation

**(a) targeted repair — retry first, approved restart only if it persists.**
1. Have Tony retry the RDP connection from the phone — the crash is
   intermittent (17:34 crash → 17:37 retry succeeded; same signature today).
2. If it crashes again on retry: restart `xrdp.service` + `xrdp-sesman.service`
   on tony-dell (kills nothing — sesman restart leaves session :10's processes
   but orphans the X session; safer window needed) — requires an approved
   follow-up since this card is read-only.
3. If crashes continue after restart: treat as xrdp 0.10.1 bug (upstream has
   dynamic-monitor/DRDYNVC fixes post-0.10.1); card for version bump or
   channel workaround (e.g. disable gfx/egfx in client or `xrdp.ini`).

Do NOT roll back `xrdp_tailnet_only` — the firewall delta is causally
inconsistent with the observed failure.

## Follow-up filed
- Card `xrdp-sigsegv-reconnect-tony-dell` (see card comms) — tracks the
  intermittent SIGSEGV with this evidence.

spec_coverage:
  - item: "xrdp/xrdp-sesman service state and recent journal errors/warnings"
    status: done
    note: "both active+enabled; journal + /var/log/xrdp*.log captured; SIGSEGVs at 12-21 17:34 and 12-22 07:08"
  - item: "active/inactive xrdp sessions, displays, processes, stale/duplicate sessions"
    status: done
    note: "session :10 healthy 17h (Xorg/lxqt/chansrv up); no duplicates; X0/X99 unrelated"
  - item: "relevant /var/log/xrdp*.log, ~/.xsession-errors*, LXQt/openbox/session logs"
    status: done
    note: "xrdp.log + xrdp-sesman.log (+rotated .1.gz) read via adm group; .xsession-errors clean; .xorgxrdp.10.log checked"
  - item: "confirm connection reaches auth/session setup then drops or spawns broken desktop"
    status: done
    note: "reaches TLS+PAM login OK then xrdp child SIGSEGVs in reconnect negotiation; existing :10 desktop intact"
  - item: "confirm UFW posture tailscale0-only for 3389, broad LAN rule absent, read-only"
    status: partial
    note: "no NOPASSWD sudo to run ufw/nft; rule-file mtimes + apply-card verify + successful tailnet conns are consistent; needs one sudo ufw status to fully confirm"
  - item: "identify exact rollback evidence readiness, DO NOT execute"
    status: done
    note: "rollback command documented in outcome + job trail; not executed; evidence says not indicated"
  - item: "test hypothesis vs assume — reconnect/new-session vs firewall delta"
    status: done
    note: "SIGSEGV at 17:34 predates 21:43 apply; identical errors on successful reconnects; UFW cannot cause userspace SIGSEGV"
  - item: "return concise evidence + recommendation (a)/(b)/(c), no improvisation"
    status: done
    note: "recommendation (a) retry-first/approved-restart; no rollback; no mutations performed"

lessons:
  - xrdp SIGSEGV signature on tony-dell: `dynamic_monitor_open_response: error` + `xrdp_channel_process failed` then child SIGSEGV — flaky, appears on both failed AND successful reconnects; do not treat the ERROR lines alone as fatal.
  - tony-dell SSH user tony has adm group → /var/log/xrdp*.log and xrdp-sesman.log readable without sudo; /etc/ufw/* and `ufw status` still need root (no NOPASSWD).
  - `sudo -n -l` on tony-dell shows broad `(ALL) ALL` but password-required; NOPASSWD only for network-restart/journalctl/renice helpers — plan read-only checks accordingly.
  - Journal `-u xrdp.service` catches child-process logs (xrdp forks per connection); grep for `terminated unexpectedly with signal` to find crashes fast.
