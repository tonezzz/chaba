# Dispatch outcome — xrdp-consumer-failure-readonly-diagnosis-spec-gap

Spec-coverage remainder: the single uncovered item was "confirm UFW
posture tailscale0-only for 3389, broad LAN rule absent, read-only".
The prior dispatch (20261222-071612, merged 92fd6b5f) lacked privilege to
run ufw/nft as user `tony` and declared it partial. This run obtained a
LIVE, kernel-level, read-only confirmation via ansible ad-hoc become
(same sudo.ws+vault path the OPS-2947 apply used).

## Result: CONFIRMED

`ufw status verbose` on tony-dell (live, 2026-12-22 ~07:5x +07):

- `Status: active`, `Logging: on (medium)`,
  `Default: deny (incoming), allow (outgoing), deny (routed)`
- The ONLY 3389 rules are:
  - `[23] 3389/tcp on tailscale0     ALLOW IN    Anywhere`
  - `[45] 3389/tcp (v6) on tailscale0 ALLOW IN   Anywhere (v6)`
- **No broad `3389/tcp ALLOW IN Anywhere` rule. No LAN-scoped 3389 allow.**
  The only LAN rule is `80/tcp -> 192.168.2.0/24` (chaba-web, unrelated).
- Pre-existing iface-wide `Anywhere on tailscale0 ALLOW IN Anywhere`
  remains — documented as intentionally kept in the OPS-2947 job trail.

Kernel-level cross-check (ruleset, not just ufw's file view):

- `nft list ruleset`: only `iifname "tailscale0" tcp dport 3389 accept`
  (v4 + v6). No other 3389 accept anywhere.
- `iptables-save`: single line
  `-A ufw-user-input -i tailscale0 -p tcp --dport 3389 -j ACCEPT`.
- The port-3389 rule counters read 0 because tailnet 3389 traffic matches
  the earlier iface-wide tailscale0 accept first — rule order, not drift.

## Conclusion

UFW posture is confirmed tailscale0-only for 3389 with the broad LAN rule
absent — at both the ufw layer and the live kernel ruleset. Together with
the prior dispatch's causal evidence (xrdp child SIGSEGV at 12-21 17:34
predates the 21:43 apply; identical error signature on successful
reconnects), the firewall delta stays exonerated and rollback of
`xrdp_tailnet_only` remains NOT indicated. Active follow-up lives on card
`xrdp-sigsegv-reconnect-tony-dell`.

Trail: `docs/ssot/jobs/infrastructure/2026-12-22-xrdp-ufw-posture-verify.yml`
(carries the verbatim ufw/nft/iptables evidence).

All checks were read-only (`ufw status`, `nft list ruleset`,
`iptables-save`, `ufw status numbered`) — no mutations, no restarts.

spec_coverage:
  - item: "xrdp/xrdp-sesman service state and recent journal errors/warnings"
    status: done
    note: "covered by prior dispatch — see dispatch-outcome-20261222-071612-run-on-tony-dell-read-only-dia.md"
  - item: "active/inactive xrdp sessions, displays, processes, stale/duplicate sessions"
    status: done
    note: "covered by prior dispatch — session :10 healthy, no duplicates"
  - item: "relevant /var/log/xrdp*.log, ~/.xsession-errors*, LXQt/openbox/session logs"
    status: done
    note: "covered by prior dispatch — logs read via adm group"
  - item: "confirm connection reaches auth/session setup then drops or spawns broken desktop"
    status: done
    note: "covered by prior dispatch — TLS+PAM OK then xrdp child SIGSEGV; :10 desktop intact"
  - item: "confirm UFW posture tailscale0-only for 3389, broad LAN rule absent, read-only"
    status: done
    note: "LIVE confirmed this dispatch: ufw status verbose shows only tailscale0 3389 rules [23]/[45]; nft+iptables-save show single iifname tailscale0 dport 3389 accept; no broad/LAN 3389 rule"
  - item: "identify exact rollback evidence readiness, DO NOT execute"
    status: done
    note: "covered by prior dispatch — rollback command documented; not executed; evidence says not indicated"
  - item: "test hypothesis vs assume — reconnect/new-session vs firewall delta"
    status: done
    note: "covered by prior dispatch — SIGSEGV predates apply; UFW cannot cause userspace SIGSEGV"
  - item: "return concise evidence + recommendation (a)/(b)/(c), no improvisation"
    status: done
    note: "prior recommendation (a) stands; this dispatch adds the missing live UFW confirmation only"

lessons:
  - Read-only root checks on fleet hosts are available without NOPASSWD sudo: `scripts/ansible-run.sh ad <host> -m command -a "<read-only cmd>"` becomes via sudo.ws+vault — use it for `ufw status`, `nft list ruleset`, `iptables-save` when user-level sudo is insufficient.
  - `ufw status` parses ufw's rule files; for definitive posture also check the kernel ruleset (`nft list ruleset` / `iptables-save`) to rule out hand-added rules ufw doesn't know about.
  - A 0 packet counter on a ufw rule can just mean an earlier broader rule matches first (e.g. iface-wide tailscale0 accept precedes the port-3389 rule) — check rule order before suspecting drift.
