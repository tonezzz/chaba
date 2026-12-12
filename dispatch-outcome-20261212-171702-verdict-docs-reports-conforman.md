# Dispatch outcome — conformance-devin-desktop-gpu-off-check-mode

Card: `conformance-devin-desktop-gpu-off-check-mode` (DEV-2176)
Branch: `dispatch/20261212-171702-verdict-docs-reports-conforman` — commit `fa33d6602c2`

## What changed

Fix option **(a)** from the card spec: `--check`/`--apply` modes in the
payload script + flag derived from `ansible_check_mode`.

- `ansible/files/devin-argv-pin.py` — argparse `--check`/`--apply`
  (default apply, backward compatible). `--check` prints
  `WOULD-CHANGE`/`IN-SYNC`, never writes and never creates `~/.devin/`.
  `--apply` keeps the timestamped `.bak` + `CHANGED`/`OK` contract.
- `ansible/playbooks/deploy-devin-desktop-gpu-off.yml` —
  - script task: `check_mode: false` + `cmd:` passing
    `--check` when `ansible_check_mode` else `--apply`,
    `executable: python3` (file is 100644, not +x);
    `changed_when` now also matches `WOULD-CHANGE` so `--check`
    reports real deltas; `failed_when` simplified to `rc != 0`
    (ERROR goes to stderr, rc=2).
  - added `stat` task; `slurp` gated on `stat.exists` so check mode
    doesn't fail on a missing argv.json; assert hardened with
    `default('')` fallbacks (still `when: not ansible_check_mode`).
  - report task prints `WOULD-UPDATE` under check mode.
  - **Secondary item done:** `hosts:` narrowed
    `all:!macos:!disabled` → `devin_desktop_hosts`
    (tony-dell, tony-omen, tony-macbook, mn01 — hosts with the
    .deb installed). Headless idc02/idc03/con01 can no longer get a
    stray `~/.devin/argv.json`.

## Adjacent bugs fixed in the same script (documented in job SSOT)

- Missing argv.json used to print `OK` without ever writing — the
  desired content was pre-seeded as `original`, so `updated ==
  original`. Now missing/blank input converges properly.
- Append branch inserted `"key": true,` before `}` unconditionally —
  invalid JSON when the previous entry lacked a trailing comma (VS
  Code's own argv.json style). Now adds the separator comma only when
  needed, emits no trailing comma, skips trailing `//` comment lines.

## Verification

- Script unit cases (fake `$HOME`): missing/drifted/commented/no-key/
  trailing-comment/no-brace/empty/in-sync — all correct, JSON-valid
  output, `--check` never writes.
- `ansible-playbook --check --diff` end-to-end from con01:
  - scratch `argvtest` host (local connection, no `~/.devin`):
    reported `changed`/`WOULD-UPDATE`; `~/.devin` still absent after.
  - tony-dell, tony-omen: `in-sync`, changed=0; dell argv.json
    sha256 identical before/after.
  - **tony-macbook, mn01: `WOULD-UPDATE` — real drift** (pin commented
    out in argv.json); files verified untouched (still commented,
    mtimes Oct/Jun). NOT applied — laptop GUI rendering change is a
    deliberate-run decision; `ansible-playbook
    playbooks/deploy-devin-desktop-gpu-off.yml --limit
    tony-macbook,mn01` converges when wanted.

## Deliverables

- `ansible/files/devin-argv-pin.py`, `ansible/playbooks/deploy-devin-desktop-gpu-off.yml`
- `docs/ssot/jobs/infrastructure/2026-12-12-devin-desktop-gpu-off-check-mode.yml` (job trail)
- Card comms posted with outcome + drift finding.

## How to verify

```
cd ansible
ansible-playbook playbooks/deploy-devin-desktop-gpu-off.yml --check --diff --limit tony-dell   # in-sync, changed=0
ansible-playbook playbooks/deploy-devin-desktop-gpu-off.yml --check --diff --limit tony-macbook,mn01  # WOULD-UPDATE, no writes
HOME=/tmp/fake python3 ../ansible/files/devin-argv-pin.py --check   # WOULD-CHANGE, nothing created
```

lessons:
- `ansible.builtin.script` + `--check` silently converges unless the payload script takes its own mode flag — repo pattern is `check_mode: false` + apply flag derived from `ansible_check_mode`.
- Pre-seeding desired content as the "original" input makes idempotent-compare print OK without ever writing on missing files — treat absent as empty input.
- Text insertion before a closing `}` must add the separator comma conditionally and skip trailing `//` comment lines, or argv.json-style files get corrupted.
