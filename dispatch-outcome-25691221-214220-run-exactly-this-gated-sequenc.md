# Dispatch outcome — remote-access-xrdp-tailscale-hardening-apply

Card: `remote-access-xrdp-tailscale-hardening-apply` (OPS-2947)
Dispatch: `25691221-214220-run-exactly-this-gated-sequenc` on tony-dell
Playbook: `ansible/playbooks/remote-access-xrdp-tailscale.yml` @ git_rev 81d3e7ae11f (contains required commit f196a89a8b5 / PR #395)
Gate card_id used in runs: `phone-remote-access-tailscale-rdp`

## Result: APPLIED and verified

Ran the exact gated sequence, no improvisation:

1. **Probe** `scripts/ansible-run.sh playbooks/remote-access-xrdp-tailscale.yml --limit tony-dell`
   — rc=0, ok=11 changed=0. Posture: tailscale_ip=100.68.142.13; xrdp + xrdp-sesman loaded/active/running/enabled; listener `*:3389` (xrdp pid 5377); broad rules `['ufw allow 3389/tcp']`; tailnet rules `[]`.
2. **Plan** same + `--check --diff -e remote_access_apply=true -e card_id=phone-remote-access-tailscale-rdp`
   — rc=0, changed=2, failed=0. Expected changes only: add tailscale0-scoped 3389 allow + delete broad `ufw allow 3389/tcp`; systemd tasks no-change.
3. **Apply** `--limit tony-dell -e remote_access_apply=true -e card_id=phone-remote-access-tailscale-rdp`
   — rc=0, ok=19 changed=2 failed=0. In-play assert passed (0 broad / >0 tailnet 3389 rules). Ledger: `apply=true check=false board_notified=true` 21:43:54+07.

## Producer proof after apply (independent re-check via ansible ad-hoc)

- `systemctl is-enabled xrdp.service xrdp-sesman.service` → `enabled enabled`
- `systemctl is-active xrdp.service xrdp-sesman.service` → `active active`
- `tailscale ip -4` → `100.68.142.13`
- `ufw status verbose` → `Status: active`, `Default: deny (incoming), allow (outgoing), deny (routed)`
- 3389 in `ufw status`: only `3389/tcp on tailscale0 ALLOW IN Anywhere` (v4) and `3389/tcp (v6) on tailscale0 ALLOW IN Anywhere (v6)` — **no broad 3389/tcp allow remains**
- `ss -ltnp` → `LISTEN *:3389 users:(("xrdp",pid=5377,fd=13))` still present
- No active-session disconnect test performed (per spec — host proof only)

## Exact `ufw show added` delta

Before → after (full lists identical except two lines):

- REMOVED: `ufw allow 3389/tcp`
- ADDED: `ufw allow in on tailscale0 to any port 3389 proto tcp`
- Unchanged (kept): `ufw allow in on tailscale0 comment 'Tailscale mesh network'` (pre-existing iface-wide rule), all other allow/deny/limit rules.

## Rollback command

```
scripts/ansible-run.sh playbooks/remote-access-xrdp-tailscale.yml \
  --limit tony-dell -e remote_access_apply=true \
  -e card_id=phone-remote-access-tailscale-rdp -e xrdp_tailnet_only=false
```

## Evidence trail

- Job SSOT: `docs/ssot/jobs/infrastructure/2026-12-21-xrdp-tailnet-only-tony-dell.yml`
- Run ledger: `~/.local/state/chaba/ansible-runs.jsonl` (probe/plan/apply entries, git_rev 81d3e7ae11f)
- No repo code changes required; deliverable is the host mutation + this trail.

spec_coverage:
  - item: "1) Probe only: scripts/ansible-run.sh playbooks/remote-access-xrdp-tailscale.yml --limit tony-dell"
    status: done
    note: "rc=0 ok=11 changed=0; posture captured (broad 3389/tcp rule present, no tailnet rule)"
  - item: "2) Plan: same plus --check --diff -e remote_access_apply=true -e card_id=phone-remote-access-tailscale-rdp"
    status: done
    note: "rc=0 changed=2 — only the two expected UFW tasks; systemd no-change"
  - item: "3) Apply iff probe+plan succeed with expected changes only: --limit tony-dell -e remote_access_apply=true -e card_id=phone-remote-access-tailscale-rdp"
    status: done
    note: "both gates green -> applied; rc=0 changed=2 failed=0; in-play verify assert passed"
  - item: "Constraints: sudo via Ansible approved; no package installs, edge/DNS changes, unrelated restarts, improvisation; stop after probe/plan failure"
    status: done
    note: "only the 2 declared UFW tasks changed; no installs/DNS/restarts; no improvisation"
  - item: "Verify producer proof: xrdp+xrdp-sesman enabled/active, tailscale IPv4, UFW active deny(incoming), no broad 3389/tcp allow, tailscale0-specific 3389 allow, listener present"
    status: done
    note: "all six checks re-verified independently post-apply (see above)"
  - item: "Record exact before/after ufw show added lines and rollback command (-e xrdp_tailnet_only=false)"
    status: done
    note: "delta + full context in outcome doc and job SSOT; rollback cmd recorded verbatim"
  - item: "Do not test by disconnecting active user session; report host proof only"
    status: done
    note: "no session disruption; host-level proof only"

lessons:
  - "community.general.ufw in --check mode reports 'changed' without a diff — read task names + recap, not diff output, to confirm expected delta."
  - "ansible-run.sh ledger posts gated-apply comms to the -e card_id (phone-remote-access-tailscale-rdp), NOT the processing card — don't expect the comment on your own card."
  - "Pre-existing 'ufw allow in on tailscale0' iface-wide rule coexists with the new port-scoped 3389 rule; classifier regex keys on '^ufw allow in on tailscale0' + port, so both shapes are handled — but don't 'clean up' the iface-wide rule as improvisation."
