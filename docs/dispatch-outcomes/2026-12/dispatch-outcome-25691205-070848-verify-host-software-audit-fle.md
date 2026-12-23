# Dispatch outcome — ssot-audit-hosts-yml-catch-up-expected-s-8826b4

Card: sync `docs/ssot/infrastructure/ssot.audit.hosts.yml` with deltas from the
2026-12-02 verify-host-software + audit-fleet-services run.

## What changed

All edits are in `docs/ssot/infrastructure/ssot.audit.hosts.yml`
(`last_updated` bumped 2026-11-27 → 2026-12-05). Earlier-session edits were
captured by worktree commit `47b17927699`; the remainder is committed on top.

### REMOVE stale expectations
- **idc02** `timer-health-converge.timer` — removed from `expected_services`,
  added to `expected_absent` ("drift copy removed 2026-12-02 — canonical
  job:timer-health-converge is tony_dell only"). Verified `host: tony_dell`
  in ssot.jobs.yml.
- **idc03** `chaba-review-digest.timer` — removed from `expected_services`,
  added to `expected_absent` ("RETIRED 2026-12-02 — review-digest sweep merged
  into board-janitor (job:board-janitor, idc03); standalone unit deleted
  fleet-wide"). tony-dell already carried it in `expected_absent`.

### ADD missing expectations (all live-verified via ssh/systemctl)
- **tony-dell**: `timer-health-converge.timer` (daily 07:30),
  `config-drift-audit.timer` (daily 06:47), `opencode-models-sync.timer`
  (hourly :41) in `expected_services`.
- **tony-dell** `expected_absent`: `ansible-disk-headroom.timer` +
  `ansible-fleet-services.timer` — card spec was stale here: both jobs were
  RETIRED 2026-12-04 (`enabled:false` in ssot.jobs.yml, units deleted as
  duplicates of the idc02 ansible-audit-board lane), so they were declared
  absent rather than expected.
- **idc03**: `nlm-queue-watch.timer` (daily 06:20) +
  `opencode-models-sync.timer` (hourly :43).
- **con01**: `opencode-models-sync.timer` (hourly :47).
- **macbook**: `kk-external-backup.timer` — verified enabled+active
  (next Sun 2026-12-06 06:12, last 2026-12-01 08:39; OPS-1554,
  ansible/playbooks/kk-external-backup.yml).
- **tony-omen** (beyond card spec, same delta class): `opencode-models-sync.timer`
  — job declares a tony_omen leg (:49) and the timer is enabled+active hourly.

### FIX declared-state mismatches
- **idc03 `jevos.service`**: was `expected_state: inactive` ("do not restart —
  OPS-1511 swap"). Verified running again since 2026-12-05 04:30 +07 (clean
  stop+start, unit enabled, :8017 listening, Result=success) AND active on
  idc02 since 2026-12-04 20:53 — dual-active. Flipped to `expected_state:
  active` with a note flagging the dual placement for review.
- **con01 `caddy-edge.service`**: was `expected_state: inactive` ("warm standby
  — start gated on Tony"). Verified the podman quadlet
  `~/.config/containers/systemd/caddy-edge.container` running since
  2026-12-02 ~13:00. Flipped to `expected_state: active` with activation note.

### VERIFY gh-radar on omen — resolved, no change needed
`gh-radar.service` is already `type: oneshot` (commit `d6abdfb1b40`,
2026-12-04) so audit-hosts.py checks unit-file existence, not running state;
`gh-radar.timer` is declared active. Semantics already correct.

## Found beyond card scope — carded
- **omen `opencode-models-sync.service` fails hourly** (exit 1): the omen leg
  was added 2026-12-02 but `~/.config/opencode/opencode.json`'s litellm
  provider block lacks `baseURL`, so `--write` refuses
  (`opencode_map_unwritable`); the `--alert` inbox post also 400s. Filed
  **OPS-1762** (`omen-opencode-models-sync-fails-hourly-o-01898b`) and added a
  `known_failed` cover on omen pointing at it — removes the hourly
  "Unexpected failed user service" delta until the config is fixed.

## How to verify
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.audit.hosts.yml'))"` — parses.
- `git diff HEAD~1 -- docs/ssot/infrastructure/ssot.audit.hosts.yml` (or vs
  the merge base) — all census deltas above.
- Live spot-checks already run: `systemctl --user list-timers` /
  `is-active` / `is-enabled` on idc03, idc02, con01, macbook, tony-omen.

lessons:
- ssot.audit.hosts.yml mixes literal `\u2014` escape text and real em-dashes inside quoted notes — anchor edits on ASCII-only substrings or use python, not the edit tool.
- Card specs age fast: ansible-disk-headroom/ansible-fleet-services were listed as "add" but had been retired in ssot.jobs.yml two days earlier — always re-check ssot.jobs.yml `host:`/`enabled:` before declaring a timer expected.
- `type: oneshot` + `expected_state: active` in expected_services verifies unit-file existence only — the right shape for timer-fired oneshots; failed-state noise still needs `known_failed`.
- Dispatch worktree auto-commits on compaction ("Compaction summary" commits) — check `git show HEAD -- <file>` before assuming prior edits are uncommitted.
