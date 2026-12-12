# Dispatch outcome — conformance-sweep-20261212 (SSOT conformance analyze)

## What was done

Audited all 5 assigned units against `ssot.ansible-change-procedure.yml`,
`ssot.host-roles.yml`, and `ssot.host-software.yml`. All five verdicts are
**conformant**:

| unit | verdict | key verification |
|---|---|---|
| ansible/playbooks/devin-desktop-update.yml | conformant | `devin_desktop_hosts` group == `ubuntu_desktops` set; preflight both ends; layered rollback (local debs -> gdrive pool -> `--allow-downgrades` -> version assert); pool layout identical to cli-update + snapshot-ctl |
| ansible/playbooks/devin-session-prune-now.yml | conformant | hardcoded `tony-dell,tony-omen` exactly matches the two declared ssot.jobs prune/hide jobs; defaults (`--days 14`, `--hide-finished`) match the units; canonical exec-checkout script path |
| ansible/playbooks/devin-snapshot-ctl.yml | conformant | pool naming/keep-count byte-identical to both update playbooks; become:false with become:true only on root-owned/apt steps; action/kind/version validation; restore is verify-backed |
| ansible/playbooks/disk-dig.yml | conformant | read-only probe contract (check_mode:no + changed_when/failed_when:false); SKIP_FS/SKIP_MT identical to disk-headroom; --limit-safe delegate_to:localhost aggregation; artifacts under reports/ansible-benchmark/ |
| ansible/playbooks/disk-headroom.yml | conformant | thresholds verified vs disk-trend-watch.py (CRIT 90, MIN_FREE 15) and mddb-backup.sh (15 GiB); root ceiling read live from ssot.audit.hosts.yml via parity-gated ssot_key_map; trend-feed record shape + probed-only sampling match the python watcher; board_notify digest path matches ansible-audit-board.sh |

## Verification performed

- `ansible-playbook --syntax-check` — clean on all 5.
- `ansible-lint` — warnings only (jinja spacing, name[template],
  risky-shell-pipe, intentional `check_mode: no` truthy), corpus-consistent.
- Cross-checked inventory groups, ssot.jobs.yml declarations, template files,
  pool paths, and threshold constants against the referenced SSOT/scripts.

## Deliverables

- 5 verdict JSONs: `docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json`
  (committed on this branch, b68fd5e4347).
- Frontier records: `conformance-frontier.py record` for all 5 units —
  remote `cv|` comms posted to the `conformance-frontier` card.
- Follow-up card filed: **DEV-2239** `conformance-devin-desktop-capability`
  — ssot.host-software.yml declares `devin_cli` but no `devin_desktop`
  capability, so the desktop package lane is never probed by the weekly
  host-ready-check (asymmetric with the CLI lane).
- Card comms posted on `conformance-sweep-20261212`.

No drift or debt verdicts → no mandatory drift cards; the one coverage gap
found was filed as DEV-2239.

lessons:
- conformance-frontier `record` works even when the unit isn't yet in the
  local frontier.json (setdefault -> pending -> verdict); `next` only reads
  existing entries, it does not scan — don't expect your assigned units to
  appear in `next` output on a fresh synced checkout.
- The 5-unit ansible playbook batch shares one rubric set; verifying pool
  path/naming parity across devin-cli-update/devin-desktop-update/
  devin-snapshot-ctl in one pass was the highest-value check.
- ansible-lint on this corpus emits ~65 style warnings per batch (jinja
  spacing, name[template], risky-shell-pipe, intentional check_mode:no) —
  treat as noise, syntax-check + semantic cross-checks carry the verdict.
