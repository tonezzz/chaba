# chaba/ansible — host baseline management

Ansible scaffold for the chaba fleet. Companion to (not a replacement for)
`scripts/audit-hosts.py` + `docs/ssot/infrastructure/ssot.audit.hosts.yml`
— the audit runner *observes* drift; Ansible *converges* declared state.

Canonical agent/ad-hoc entrypoint: `scripts/ansible-run.sh` (pins
`ansible.cfg`, enforces core >= 2.20, and appends every run to the JSONL
ledger `~/.local/state/chaba/ansible-runs.jsonl` — gated applies also post
a board-api comment to `card_id`; see
`docs/ssot/infrastructure/ssot.ansible-change-procedure.yml#run_ledger`).

## Layout

```
ansible.cfg               # inventory + become defaults
inventory/hosts.yml       # all hosts, groups, tailscale IPs (SSOT-linked)
inventory/group_vars/all.yml   # common_packages, unattended-upgrades policy
inventory/host_vars/<host>.yml  # per-host opt-ins (e.g. docker_enabled)
inventory/group_vars/ocb_pane.yml   # declared ada-ocb pane contract (pins, units, edge)
playbooks/site.yml        # baseline: packages, security updates, docker check
playbooks/os-update.yml   # fleet apt dist-upgrade (maintenance window; all:!macos:!disabled)
playbooks/fleet-repo-sync.yml    # orchestrate git-safe-pull.sh + tool self-heal fleet-wide
playbooks/host-load-guard.yml    # CPU-job wrapper, slice, thermal gate, alarms, HA telemetry
playbooks/netdata-alarm-tuning.yml  # hysteresis/duration override for flapping stock netdata alarms (OPS-2224)
playbooks/netdata-streaming.yml     # per-host stream.conf send-charts-matching (idc03 filtered, rest *)
playbooks/idc03-gmail-netdata-hygiene.yml  # gmail-netdata-hygiene script+user units on idc03
playbooks/board-api-devin-cap.yml   # chaba-board-api devin-cap.conf drop-in (cap=host_var, DEV-0096)
playbooks/ha-dashboard-deploy.yml  # idempotent chaba-admin Hosts view promotion
playbooks/ada-ocb-audit.yml   # read-only pane surface probe + durable artifact
playbooks/ada-ocb-verify.yml  # contract gate (producer + consumer), nonzero on drift
playbooks/ada-ocb-upgrade.yml # approval-gated write path (starts the host's update unit)
playbooks/vars/ada-ocb-upgrade.yml  # safety defaults: ocb_change_approved=false
playbooks/opencode-upgrade.yml     # upgrade ~/.opencode/bin/opencode on opencode_hosts (target: pinned ver or 'latest')
playbooks/openchamber-update.yml   # gated wrapper: starts each host's openchamber-update.service
                               # (npm + fail-loud patch re-apply + restart); apply needs
                               # openchamber_update_apply+card_id/card_ref+--limit
playbooks/tool-versions-probe.yml  # read-only fleet software-version probe -> reports + MDDB digest (daily via ansible-audit-board)
playbooks/software-update.yml      # umbrella actuator: resolves latest, imports policy:auto playbooks
playbooks/verify-host-software.yml # read-only R7 capability audit vs ssot.host-software.yml
playbooks/network-drift-audit.yml  # read-only LAN drift audit — default route,
                                   # 192.168.x addrs, wifi SSID vs network_drift
                                   # expectations (daily via ansible-audit-board)
playbooks/unit-lifecycle.yml   # gated start/stop/restart/enable/disable/mask/unmask of one
                               # systemd unit (user|system); probe by default,
                               # apply needs unit_lifecycle_apply+card_id+--limit
playbooks/remote-access-xrdp-tailscale.yml # governed Tailscale-only xrdp exposure;
                               # probe by default, apply needs remote_access_apply+card_id+--limit
playbooks/xrdp-disable-dynamic-resizing.yml # governed xrdp.ini enable_dynamic_resizing=false
                               # apply (reconnect SIGSEGV workaround, OPS-2968);
                               # probe by default, apply needs xrdp_resize_apply+card_id+--limit
playbooks/openchamber-rdp-launcher.yml # governed RDP-safe OpenChamber desktop launcher;
                               # isolated per-display Chrome profile, probe by default,
                               # apply/rollback need openchamber_rdp_apply+card_id+--limit
playbooks/phone-watchdog-deploy.yml # governed idc03 phone-watchdog script deploy;
                               # backup+restart+verify, probe by default,
                               # apply needs phone_watchdog_deploy_apply+card_id+--limit
playbooks/env-key-set.yml      # gated surgical set/unset of one KEY= line in a
                               # ~/.config/secrets env file + optional consumer
                               # restart; for fully-declared slots prefer
                               # secrets-converge.yml instead
                                   # (on-demand deep audit — the scheduled
                                   # alerter is scripts/host-ready-check.py,
                                   # weekly on idc03; split documented in the
                                   # ssot.host-software.yml header, DEV-1567)
playbooks/tasks/ada-ocb-{probe,edge-probe,assert}.yml  # shared probes + shared gate
playbooks/templates/ada-ocb-audit.j2       # audit report renderer
playbooks/litellm-idc02-migration.yml  # MEM-1879/OPS-1931 converge: idc02 gateway
                                    # stack + idc03 edge/upstream forwarders +
                                    # kk-mac leg units; retires idc03 litellm units
playbooks/deploy-litellm-gateway.yml  # FROZEN-ROLLBACK-DO-NOT-CONVERGE: idc03
                                    # rollback deploy only, ack-gated
                                    # (-e litellm_frozen_ack=true); pushes the
                                    # STALE stacks/idc03 config if run — never
                                    # a converge path (MEM-1879)
playbooks/verify-litellm-gateway.yml  # read-only OPS-1363 invariant gate (idc02)
playbooks/ollama-models.yml           # read-only per-host Ollama /api/tags vs ssot.ollama-models.yml
                                      # + idc02 LiteLLM leg check; gated apply needs
                                      # ollama_models_apply=true+card_id/card_ref+--limit
playbooks/cloudflare-dns-converge.yml # CF zone DNS desired-state converge (surf-thailand.com;
                                    # report-only default, cf_dns_apply+card_id to mutate,
                                    # never deletes — see inventory/cloudflare/)
playbooks/audit-cloudflare-tokens.yml # read-only CF token capability audit per host
                                    # (zone_read + workers probes; dead-token alert)
playbooks/search-index-audit.yml   # read-only freshness audit of every declared
                                    # search index (docs/ssot/infrastructure/
                                    # ssot.search-indexes.yml) — tony-dell file
                                    # plane + controller http/gdrive probes,
                                    # artifact reports/ansible-benchmark/
                                    # search-index-audit/<ts>/, nonzero on stale
playbooks/search-index-converge.yml # converge search-index producer substrate
                                    # on tony-dell (work dirs, bank-harvest
                                    # venv, rclone remote + secret-slot
                                    # presence checks); OPS-1843 phase B
playbooks/jobs-units-converge.yml # fleet converge of committed
                                # systemd/generated/<host>/ manifests into
                                # ~/.config/systemd/user (copy+daemon-reload
                                # ungated/inert, enable/start rendered
                                # .timers apply-gated on jobs_units_apply,
                                # orphan prune opt-in via jobs_units_prune);
                                # THE job-unit install path — render-jobs.py
                                # --install deprecated — new units
                                # auto-apply via converge-check — OPS-2079
playbooks/secrets-converge.yml  # audit + converge every declared
                                # secrets_slots entry — ~/.config/secrets env/raw
                                # slots AND tool-dir files via slot keys
                                # dest/src_host/src_path (e.g. rclone.conf);
                                # apply gated on secrets_apply + --limit
playbooks/fleet-restic.yml       # daily fleet restic backup client converge
                                # (restic_backup group): installs missing
                                # restic binary (pinned static release),
                                # rclone pkg for rclone: repos, script +
                                # user units + env lines; apply = restic_apply
playbooks/wiki-webroot.yml      # FTP bridge to the ReadyIDC/Plesk MediaWiki
                                # webroot (fetch/push/converge/list via
                                # scripts/wiki/wiki-ftp.py; converge manages
                                # LocalSettings.h3-hardening.php — runbook
                                # docs/kb/wiki-webroot-ftp.md)
playbooks/emergency-brake.yml   # MANUAL-ONLY panic lever (never scheduled,
                                # never in converge-check): stops units by
                                # ssot.systemd-governance.yml class —
                                # brake-batch|brake-inference|brake-full|
                                # cleanup via -e brake_mode; dry-run default,
                                # -e brake_apply=true to mutate
playbooks/ubuntu_desktop.yml   # workstation provisioning (roles/*) — opt-in
playbooks/ubuntu_server.yml    # generic server provisioning — opt-in
playbooks/windows_setup.yml    # Windows/Chocolatey provisioning — opt-in
roles/                        # provisioning roles ported from ans-fleet (OPS-1573)
```

## LiteLLM gateway (idc02 primary; idc03 frozen rollback)

Post-MEM-1879 (2026-12-06) the gateway serves fleet-wide from **idc02**;
consumers still hit `100.102.134.91:4000` via the idc03 `litellm-fwd`
forwarder. Canonical route truth is `stacks/idc02/litellm/config.yaml`.

```bash
# converge the live gateway + idc03 forwarders (file convergence, no restarts)
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/litellm-idc02-migration.yml --check --diff
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/litellm-idc02-migration.yml --limit idc02
# read-only invariant gate (config drift, cache set, key budget contract)
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/verify-litellm-gateway.yml --limit idc02
```

`deploy-litellm-gateway.yml` is **FROZEN-ROLLBACK-DO-NOT-CONVERGE**: it is
idc03-only, pushes the *stale* pre-migration `stacks/idc03/litellm/`
snapshot, and refuses to run without `-e litellm_frozen_ack=true`. Its
only valid use is a deliberate gateway rollback — see the playbook header
and `stacks/idc03/litellm/stack.yml` `status_note` for the contract.

## ada-ocb pane audit + verify (read-only)

The OpenChamber pane already has its own upgrade executor on idc02
(`openchamber-update.service` + monthly timer — npm install, fail-loud
`models.status` patch re-apply, restart). Ansible does **not** duplicate that
installer. These two playbooks make the declared state inspectable and gateable:

```bash
cd ansible
ansible-playbook playbooks/ada-ocb-audit.yml              # probe both pane hosts + public edge
ansible-playbook playbooks/ada-ocb-audit.yml --limit idc02
ansible-playbook playbooks/ada-ocb-verify.yml             # gate: exit 2 on drift
ansible-playbook playbooks/ada-ocb-verify.yml --limit idc02
```

- `ocb_pane` group = **idc02 (primary)** + **tony-dell (soak fallback)**.
  Only `primary` is held to the declared version pins + models.status patch;
  the pre-migration fallback's drift is reported as INFO, not a gate failure.
- Pins live in `inventory/group_vars/ocb_pane.yml` **and** are cross-checked
  against `ssot.audit.hosts.yml` at runtime — a stale pin fails the gate rather
  than blessing the wrong version.
- Both playbooks are read-only on every target; probes carry `check_mode: no`
  so `--check` still yields genuine evidence. Artifacts land in
  `reports/ada-ocb/<host>.yml` (gitignored).
- **Producer proof** (unit/timer active, loopback bind, local 200, patch marker,
  startup.env 600, litellm drop-in) and **consumer proof** (public edge 200 +
  CSP `frame-ancestors`) are both required — a healthy service behind a broken
  edge is a failure.
- No secrets are read into Ansible; the probe only checks that `startup.env`
  is mode 600 and that the drop-in references `litellm-ada.env`.
### Ada-OCB upgrade (approval-gated — built, not yet executed on prod)

`ada-ocb-upgrade.yml` is the write path, but it is inert by default:

```bash
cd ansible
ansible-playbook playbooks/ada-ocb-upgrade.yml --check --diff   # preview; no write
ansible-playbook playbooks/ada-ocb-upgrade.yml                  # still no write (default)
# only after explicit SAME-SESSION approval:
ansible-playbook playbooks/ada-ocb-upgrade.yml -e ocb_change_approved=true
```

- Ansible does **not** implement the upgrade — it starts idc02's existing
  `openchamber-update.service` (oneshot: npm install → fail-loud patch
  re-apply → restart). `--check` is a genuine simulation because the shell
  write is guarded by `not ansible_check_mode`, so even
  `-e ocb_change_approved=true --check` starts nothing.
- Rollback (restore the Caddy route line + reload) is printed on the
  controller **before** the write task. A failed unit exits nonzero and the
  play stops; no half-applied state.
- Post-upgrade reuses `tasks/ada-ocb-assert.yml` — the *exact* gate
  `ada-ocb-verify.yml` runs — so the write cannot be declared good without
  producer + consumer proof.
- The `systemd` module cannot reach the user bus over SSH on idc02
  (`Failed to connect to bus`), hence the guarded `systemctl --user` shell
  path. Do not "improve" it back to the module without re-testing check mode.
- The host unit pins `@openchamber/web@2.7.3` but installs `@opencode/cli`
  bare. On 2026-11-24 the live upgrade moved CLI 2.3.2 → 2.4.1 and Tony
  **accepted 2.4.1** (DEV-0020) rather than changing the host unit. The
  declared pin in `group_vars/ocb_pane.yml` and SSOT now tracks 2.4.1; the
  playbook never edits host units. Expect CLI to float on future updates —
  if the pane breaks, this pin is the first thing to re-check.

## Install ansible (once, on the controller — any tailnet host)

```bash
sudo apt install ansible        # Ubuntu 24.04+: ansible-core 2.x
# or: pipx install ansible / pip install ansible-core
```

## Usage

```bash
cd ansible

# Connectivity check (safe)
ansible baseline -m ping

# Dry run — shows what would change, touches nothing
ansible-playbook playbooks/site.yml --check --diff

# Apply baseline to workstations + vps
ansible-playbook playbooks/site.yml

# Single host
ansible-playbook playbooks/site.yml --limit tony-dell

# Portable laptops — always explicit (they sleep / leave the tailnet)
ansible-playbook playbooks/site.yml --limit mn01

# kk-mac is macOS — not in `baseline`; manage separately when needed
ansible kk-mac -m ping

# Fleet disk-headroom audit (read-only; also feeds disk-trend history)
ansible-playbook playbooks/disk-headroom.yml --check --diff   # real dry-run
ansible-playbook playbooks/disk-headroom.yml                  # probe + write
ansible-playbook playbooks/disk-headroom.yml --limit tony-dell

# Fleet disk whale-hunt dig (read-only diagnosis — where is the space,
# is it safe to touch; OPS-2013 part A)
ansible-playbook playbooks/disk-dig.yml --limit idc02
ansible-playbook playbooks/disk-dig.yml                       # whole fleet
ansible-playbook playbooks/disk-dig.yml --check               # probes, no writes

# Fleet hardware + drive-health census (read-only; SMART/NVMe per disk)
ansible-playbook playbooks/hardware-census.yml --limit tony-dell
ansible-playbook playbooks/hardware-census.yml                # whole fleet

# Verified archive-offload — rclone copy -> check -> delete (OPS-2013 B)
# --limit is mandatory; without -e offload_apply=true it dry-runs.
ansible-playbook playbooks/archive-offload.yml --limit idc02 \
  -e offload_src=/home/tony/big-dir \
  -e offload_dst=gdrive:Chaba-Archive/big-dir-20261206
ansible-playbook playbooks/archive-offload.yml --limit idc02 \
  -e offload_apply=true -e offload_card=OPS-XXXX \
  -e offload_prune=/path/to/subdir-only   # optional; default = src

# Fleet LAN network-drift audit (read-only; probes workstations+portable)
ansible-playbook playbooks/network-drift-audit.yml --check --diff
ansible-playbook playbooks/network-drift-audit.yml
ansible-playbook playbooks/network-drift-audit.yml --limit tony-omen

# network-drift-audit specifics:
#   - Detects the 2026-12-28 Archer-AP drift class: stale 192.168.0.x/1.x
#     leases alongside the home net, wrong/unreachable default gateway,
#     off-home-net always-on hosts, non-home wifi SSIDs.
#   - Expectations: playbooks/vars/network-drift-defaults.yml
#     (expected_cidr/gateway/anchors/home_ssids/always_on); per-host
#     overrides via host_vars `<host>/vars.yml` `network_drift:` map
#     (tony-dell + tony-omen set always_on: true).
#   - Deltas are DRIFT: (board alert) or NOTE: (portable off-net,
#     transient anchor loss); artifacts land in
#     reports/ansible-benchmark/network-drift/<host>.yml.
#   - Board notify dedupes on fp=<host:count> like audit-fleet-services;
#     card id ansible-network-drift.

# Fleet MCP verification audit (read-only; tailnet/MCP config required on host)
ansible-playbook playbooks/audit-mcp-verify.yml --check --diff
ansible-playbook playbooks/audit-mcp-verify.yml
ansible-playbook playbooks/audit-mcp-verify.yml --limit tony-dell
```

`disk-headroom.yml` specifics:

- **Controller self-detect** — the playbook matches the machine it runs on
  against the inventory (`ansible_host` IP ∈ local addresses, or inventory
  name == hostname/fqdn) and probes that host with
  `ansible_connection=local`. SSH-to-self over the tailnet IP has no key
  path (OPS-0019). If detection picks wrong, override:
  `-e self_host=idc02`.
- **`--check --diff` is a real dry-run** — the df probe is read-only and
  runs anyway (`check_mode: no`), so verdicts and diffs are genuine;
  file writes (verdict reports, history append) are skipped.
- **Feeds the trend** — each probed host's mounts are appended to
  `DISK_TREND_HISTORY` (default `~/var/chaba/health/disk-trend.jsonl`),
  the same jsonl `scripts/ada/disk-trend-watch.py` writes, keyed by the
  `ssot.audit.hosts.yml` host name (`tony-macbook`→`macbook`). Hosts
  skipped by `--limit` write nothing — a skipped laptop must not record
  a false `unreachable` sample. Disable with `-e disk_trend_feed=false`.
- Verdict reports land in `reports/ansible-benchmark/disk/<host>.yml`.

`disk-dig.yml` specifics:

- **Read-only end to end** — every probe is `check_mode: no` +
  `changed_when: false`, so `--check` still produces a genuine report
  while file writes are skipped.
- **One python probe per host** — df mounts (same SKIP_FS/SKIP_MT
  filters as disk-headroom) + `du -x -d1` of the worst mount and $HOME
  (top 12, live-annotated via /proc cmdline match) + `~/.cache/
  nest-worker` subdir breakdown + files >1 GiB modified in 14d.
  du/find timeouts degrade the report, never fail the play.
- Reports land in `reports/ansible-benchmark/disk-dig/<ts>/<host>.json`
  + `summary.yml` (state crit at >=90% or / <15 GiB free — same
  yardsticks as disk-headroom).
- `live: true` on a top dir means a process cmdline references the
  path — treat as untouchable (the nest-worker-gc rule).

`hardware-census.yml` specifics:

- **Read-only, but `become` on the probe only** — smartctl and
  dmidecode need root, so the single python probe runs with
  `become: true`; controller-side artifact writes stay unprivileged
  on localhost. Hosts that cannot elevate yield no report and land
  as `unreachable` in the summary — not a play failure.
- **One python probe per host** — system (kernel/OS/CPU/RAM/uptime +
  dmidecode chassis), `lsblk -J` flat block list, per-disk SMART via
  `smartctl -a` (auto → `-d sat` → `-d nvme`, `nvme smart-log` fallback),
  `sensors -j` temps, lspci GPUs, lsusb bridges. Virtual disks
  (zram/loop/dm/md/nbd/sr) are skipped.
- **Drive verdicts** — per-disk `health: ok|warn|crit|unknown` +
  `flags`: crit on SMART FAILED / pending-or-uncorrectable sectors /
  NVMe media errors / critical warning; warn on reallocated sectors,
  UDMA CRC (interface, not media), NVMe wear ≥90%, low spare, ≥55°C.
  Host state = worst drive. `unknown` = SMART unreadable (QEMU virtio,
  Apple NAND — expected, not a defect).
- Reports land in `reports/ansible-benchmark/hardware-census/<ts>/`
  (gitignored — point-in-time probes; distilled state goes to
  `docs/ssot/infrastructure/ssot.hardware.yml` §Fleet Drive Health).
- **Trend feed** — each run appends one compact JSON line per drive
  to `hw-census-trend.jsonl` on `census_trend_host` (default
  `tony-dell`, `~/var/chaba/health/` next to disk-trend.jsonl;
  override `-e census_trend_host=` / env `HW_CENSUS_TREND_HISTORY`).
  Delegated explicitly so history stays canonical regardless of
  controller. Disable with `-e census_trend_feed=false`.
- Runbook: `docs/kb/hardware-census.md`.

`archive-offload.yml` specifics:

- **Three gates before any delete**: `--limit` required, `offload_apply=true`
  required (default run is a dry-run report), and `offload_card=<id>`
  required for apply runs (the card is the audit trail).
- **`offload_dst` is the full rclone destination** including remote
  (`gdrive:Chaba-Archive/foo`); the remote name is derived for the
  reachability probe. `offload_prune` optionally narrows the delete to
  a subdir while archiving a parent (e.g. archive `frigate/`, delete
  only `frigate/storage/`).
- **Delete only after `rclone check --one-way` reports clean** — a
  failed or dirty check aborts with the remote copy left in place and
  nothing deleted. The remote copy IS the rollback (rclone copy back).
- Post-delete remainder is measured and reported as `PARTIAL` —
  root-owned leftovers (e.g. files written by real-root containers)
  surface honestly instead of claiming success.
- Evidence: `reports/ansible-benchmark/archive-offload/<ts>/<host>.json`
  + a `/comment` on the bound card. rclone logs land in
  `/tmp/archive-offload-*.log` on the target host.

`audit-mcp-verify.yml` specifics:

- **Read-only probe** — runs `scripts/verify-all-mcp-servers.py --json` from
  each host's `~/CascadeProjects/chaba` checkout (override with
  `-e chaba_repo_path=...`). Hosts without a checkout or MCP config are
  reported as `skipped`, not failed.
- **Controller self-detect** — same as `disk-headroom.yml`: the controller
  probes itself via `ansible_connection=local` to avoid ssh-to-self key
  issues. Override with `-e self_host=<name>`.
- **`--check --diff` is a real dry-run** — the probe is read-only and runs
  anyway (`check_mode: no`); report writes are skipped.
- Verdict reports land in `reports/ansible-benchmark/mcp/<host>.yml`.

## SSH known_hosts (host_key_checking)

`ansible.cfg` keeps `host_key_checking = True` — no `StrictHostKeyChecking
-no` shortcuts. Because `ansible_host` values are **Tailscale IPs**, ssh
checks the key against the *IP*, so each controller needs the IP in
`~/.ssh/known_hosts`. Existing hashed entries made by ssh'ing a hostname
do **not** match (`|1|…` hashes are keyed on the exact name/IP asked for).

Seed all inventory IPs once per controller with the bootstrap playbook
(replaces the old hand-written `ssh-keyscan` snippet):

```bash
cd ansible
ansible-playbook playbooks/ssh-bootstrap.yml --check --diff  # preview
ansible-playbook playbooks/ssh-bootstrap.yml                 # seed hashed IPs
```

It uses `ansible.builtin.known_hosts` with `hash_host: true` — hashed IPs
still match and known_hosts stays non-enumerable. Primary tailnet IPs are
gated; declared LAN aliases (`tony-dell-lan`) are best-effort so an off-LAN
box does not fail a bootstrap. Retired idc01 is never scanned. The
controller's own host key is not needed: self is probed via
`ansible_connection=local`, not ssh.

## SSH access contract (read-only verifier)

`playbooks/ssh-mesh-verify.yml` gates the declared SSH access contract in
`inventory/hosts.yml` + `group_vars/all.yml` (`ssh_user`, `ssh_port`,
`ssh_identity_file`, `ssh_network`, `ssh_enabled`, `ssh_push_chaba`,
`ssh_push_repo_path`) against the live mesh. (`ssh_push_repo_path` is a
verifier-specific path so it can stay in `~` form — unlike `chaba_repo_path`,
which `session_capture.yml` renders verbatim into systemd units.) The
verifier never writes: `ssh-mesh-sync.sh` remains the writer of
`authorized_keys`, while `ssh-bootstrap.yml` owns controller `known_hosts`.
No private key is read into Ansible — only the pubkey path named by
`ssh_identity_file`.

Generate the controller's aliases from the same declarations:

```bash
cd ansible
ansible-playbook playbooks/ssh-config-render.yml              # read-only block + sha256
ansible-playbook playbooks/ssh-config-generate.yml --check --diff  # preview
ansible-playbook playbooks/ssh-config-generate.yml            # write (keeps a .bak-*)
```

`blockinfile` owns one marked block at the top of `~/.ssh/config`; all other
stanzas (github-*, camwall-*, operator additions) are preserved byte-for-byte
and the file is tightened to mode 0600. The rendered block is a pure inventory
function (literal `~` identity paths), so it is byte-identical on every
controller — verified from tony-omen, tony-dell and idc02 at SHA
`c126240bd94e41182015417520594b840da724e4631a0b7e40c35bada6a37e14`. idc01 is
excluded via the `disabled` group; kk-mac is generated (fixing its old missing
`User`) while staying out of the reachability gate via `ssh_enabled: false`.

```bash
cd ansible
ansible-playbook playbooks/ssh-mesh-verify.yml              # gate: exit 2 on drift
ansible-playbook playbooks/ssh-mesh-verify.yml --limit vps  # one group
ansible-playbook playbooks/ssh-mesh-verify.yml --limit mn01 # off-net laptop only
ansible-playbook playbooks/ssh-mesh-verify.yml -e ssh_strict=false  # survey, no gate
```

Four legs are asserted: BatchMode reachability, this controller's declared
identity in the host's `authorized_keys`, a live `git push --dry-run` for
every host declaring `ssh_push_chaba`, and `ssh_user` == effective
`ansible_user`. A fifth check — `ssh -G <alias>` user vs declared user — is
reported; after running `ssh-config-generate.yml` it reads `MATCH` for kk-mac,
which had no `User` line before generation. Pass creds
were probed 2026-11-24 on idc02, idc03, tony-omen, tony-dell and mn01 before
declaring them. Retired hosts (`ssh_enabled: false`, i.e. idc01) are always
excluded. Use `--limit` for sleeping laptops; `ssh_strict=false` downgrades
asserts to warnings for a broad survey.

## Inventory notes

- `ansible_host` uses **Tailscale IPs** — works from any tailnet node.
- `idc01` is under `disabled:` (retired 2026-11-14) — never target it.
- SSH auth relies on `~/.ssh/config` keys already working; no vault needed
  for the baseline playbook.

## Workstation provisioning (ported from ans-fleet, OPS-1573)

The ans-fleet repo was merged into this tree and archived. Its roles
(`common`, `desktop`, `dev_tools`, `chrome`, `windsurf`, `devin_kb`,
`git_credentials`, `server`, `windows`) live in `roles/`; its playbooks are
`ubuntu_desktop.yml`, `ubuntu_server.yml`, `windows_setup.yml`.

These are **opt-in converge playbooks for new/rebuilt machines**, targeting
the top-level groups `ubuntu_desktops` (tony-dell, tony-omen, tony-macbook,
mn01), `ubuntu_servers` (intentionally empty — the `server` role enables
UFW default-deny, unsafe on the production vps hosts), and `windows`
(empty — needs `chocolatey.chocolatey`, now in requirements.yml). They are
NOT part of `baseline` and nothing runs until invoked:

```bash
ansible-playbook playbooks/ubuntu_desktop.yml --check --diff --limit tony-omen
ansible-playbook playbooks/ubuntu_desktop.yml --limit tony-omen
```

### Per-OS & Portable Host Strategy (OPS-1574)

- **`portable` (`mn01`, `tony-macbook`)**: Excluded from `baseline` because laptops sleep/leave the tailnet.
  - Ad-hoc / targeted runs **must** pass `--limit mn01` (or `--limit tony-macbook`) so an offline laptop does not fail other hosts noisily.
  - Scheduled fleet audits (`disk-headroom.yml`, `verify-host-software.yml`) and `deploy-runner-agent.yml` use `ignore_unreachable: true` (or a separate `portable:!disabled` play) to tolerate sleeping hosts. `audit-mcp-verify.yml` is manual-only since 2026-12-07 (the scheduled MCP verdict moved to job `mcp-fleet-report` — see `ssot.mcp.yml` `fleet_observation.verdict_ownership`).
- **`macos` (`kk-mac`)**: Excluded from Linux `baseline` and systemd/apt plays via `!macos`.
  - Uses `inventory/group_vars/macos.yml` (minimal `ansible_gather_subset`, `launchd` instead of systemd, Homebrew instead of `apt`, `common_packages: []`).
  - `kk-mac` currently has `ssh_enabled: false` (member device, pending KK sign-off).
- **`windows` (`windows` group, empty)**: Kept in the **single** `inventory/hosts.yml` (no separate inventory) using **WinRM** (`inventory/group_vars/windows.yml`: `ansible_connection: winrm`, port `5986`, NTLM) and `chocolatey.chocolatey` via `playbooks/windows_setup.yml` + `roles/windows`. Add `pywinrm` on the controller when the first Windows host is onboarded.

## Conventions

- Keep `site.yml` safe: no dist-upgrades, no firewall changes, no service
  restarts beyond the declared handlers.
- New host → add to `inventory/hosts.yml` + a `inventory/host_vars/<host>.yml`, and
  update `ssot.host-roles.yml` / `ssot.audit.hosts.yml` so the audit
  contract and the playbook stay in sync.
- Mutating/approval-gated runs go through `scripts/ansible-run.sh`; bare
  `ansible-playbook` is only for read-only `--check`/`--diff`/probe runs.
- A change that alters expected state updates the declaring SSOT file
  (`ssot.audit.hosts.yml` / `ssot.jobs.yml` / `ssot.host-software.yml`) and
  the mirrored inventory group in the same commit, or the next audit
  re-flags it as drift.
- After running, `python3 scripts/audit-hosts.py --host <h>` should show
  no unexpected drift.

## Runner tool convergence (all pinned tools)

`deploy-runner-agent.yml` only covered `runner-agent`; the other pinned tools
in `scripts/devin/runner-tooling.manifest.json` drifted because they were
repaired ad-hoc (`scp`). The canonical path is now:

```bash
cd ansible
ansible-playbook playbooks/deploy-runner-tools.yml --check --diff   # read-only
ansible-playbook playbooks/deploy-runner-tools.yml                  # apply
ansible-playbook playbooks/audit-runner-tools.yml                   # re-audit
```

`deploy-runner-tools.yml` copies every pinned tool, verifies the installed
sha256 against the manifest, uses `serial: 1` and a non-blocking restart
handler, and is safe to call from cron. `scripts/devin/runner-tools-converge.sh`
wraps check → apply → audit → board re-arm → re-audit. The daily user timer
units are rendered from `ssot.jobs.yml` and installed by
`jobs-units-converge.yml`; `install-runner-tools-converge.yml` is now the
script-copy-only bootstrap path (gated apply) that lands the converge
script itself — it no longer writes unit files. Drift found by `audit-runner-tools.yml` is turned into a board card by
`scripts/board/runner-drift-rearm.py` (use `--dry-run` to parse without
writing); `--verify` comments the re-audit result and closes the card when
clean.

Scope (OPS-1478, 2026-11-27): each host's timer converges **only itself** —
every playbook call carries `--limit <inventory_hostname>` (the host's
`hostname -s`, verified equal to the inventory name fleet-wide). Hosts
without `ansible-playbook` on PATH exit 0 with a skip note instead of
failing the unit. The fleet-wide pass runs only on the controller
(`tony-dell`, or `RUNNER_CONVERGE_FLEET=1` for a manual run elsewhere): it
probes `ansible -m ping` first and converges just the reachable managed
hosts, so a sleeping portable host can't fail the run. Ansible-less hosts
(idc03, mn01, tony-omen, con01) are still repaired by that fleet pass and
by `sync-runner-tools.sh` on every repo-sync tick; the read-only fleet
drift view is the `ansible-runner-tool-guard` job (07:10 on tony-dell).

### Fleet-wide checkout convergence

`fleet-repo-sync.yml` runs each host's own `scripts/git-safe-pull.sh` — the
script that resolves untracked blockers, autostashes local edits, handles
generated-path conflicts, and refreshes `~/.local/bin` via
`sync-runner-tools.sh` at its tail. The playbook adds fleet gates (`serial: 1`,
`any_errors_fatal: false`, explicit `--limit`) and a real `--check` mode:

```bash
cd ansible
ansible-playbook playbooks/fleet-repo-sync.yml --check --diff --limit idc03
ansible-playbook playbooks/fleet-repo-sync.yml --limit idc03
ansible-playbook playbooks/fleet-repo-sync.yml \
  --extra-vars 'repo_sync_skip=[idc02]'   # preserve deliberate local work
```

The task is unchanged when the script reports `upstream already in HEAD`;
a non-zero exit (fetch failure or manual merge needed) is reported per host
without stopping the rest of the fleet. Nothing is reset and no local change
is discarded — dirty checkouts fail visibly for a human to resolve. macOS
hosts are excluded, and sleeping laptops simply converge on their next tick.

## HA temperature telemetry + dashboard (tony-omen)

Two playbooks own the per-zone temperature history shown on the `chaba-admin`
Hosts view. Both are tony-omen-only and tagged `ha` so they can be converged
together. Always pass an explicit `--limit`:

```bash
cd ansible
# wrapper, CPU slice, thermal policy, alarms, and the HA telemetry mirror
ansible-playbook playbooks/host-load-guard.yml --check --diff --limit tony-omen --tags ha
ansible-playbook playbooks/host-load-guard.yml --limit tony-omen --tags ha

# stage snapshot + helper, probe, back up, promote only the `hosts` view,
# then verify the entities over HA's REST API
ansible-playbook playbooks/ha-dashboard-deploy.yml --check --diff --limit tony-omen --tags ha
ansible-playbook playbooks/ha-dashboard-deploy.yml --limit tony-omen --tags ha
```

- `host-load-guard.yml` also carries `thermal`, `wrapper`, `slice` and
  `alarms` tags. `playbooks/vars/thermal.yml` is the single place to change
  admission thresholds; re-run the `thermal` slice to push them.
- The telemetry script publishes numeric per-zone sensors
  (`sensor.<dev>_temp_<zone>`). Its user timer runs every 5 minutes and picks
  up a new script on the next tick — no service restart is needed.
- `ha-dashboard-deploy.yml` treats
  `docs/home-assistant/dashboards/chaba-admin-current.json` as the source of
  truth for the `hosts` view only; the other prod views are preserved. It
  backs up `.storage/lovelace.chaba_admin` only before an actual write, and
  `--check` previews staged file diffs while skipping all websocket/API tasks.
- The HA token stays in a 0600 host-side secret file — never in play vars or
  command arguments. `promote-views.py` prints `already current` when the view
  matches, which keeps the promote task idempotent (`changed=0`).

## Secrets slot compliance (read-only pilot)

`playbooks/secrets-compliance.yml` checks the credential → slot → consumer map
in `docs/ssot/infrastructure/ssot.secrets.yml` without reading any secret
value. Slots are classified: raw secret files and `VAR=` env files require
0600/0400; systemd unit overrides/quadlets expect 0600/0644 (deviation is INFO,
key probed as `Environment=VAR=`); credential helper scripts expect 0700/0755.
Only file/env slots can raise a bad-mode ERROR. Retired/archived/optional slots
and hosts absent from inventory are skipped by default.

```bash
cd /home/tony/CascadeProjects/chaba   # pass -i: ansible.cfg lives in ansible/
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/secrets-compliance.yml --check --diff
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/secrets-compliance.yml -e '{"compliance_host_limit":["idc03"]}'
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/secrets-compliance.yml -e compliance_fail_on_drift=true
```

Report-only by default; `-e compliance_fail_on_drift=true` makes ERROR findings
fail the play. Drift usually means the manifest is stale, not that a live secret
is gone — verify on-host names/hashes before editing any credential. Rotation
stays the Secrets Console's job.

Approved write paths (both inert by default, both require an explicit flag):
`remediate-secret-file-modes.yml` (`-e secret_mode_change_approved=true`,
private timestamped content backups) and `remediate-secret-dir-modes.yml`
(`-e secret_dir_mode_change_approved=true`, mode-only with recorded rollback).
`remediate-secret-modes-batch.yml` (`-e secret_mode_batch_approved=true`) is the
one-shot batch for multi-host approved findings, with per-host target maps and
private backups. The rotator pin gate is `deploy-rotate-or-key.yml`. Evidence
lives under `docs/ssot/jobs/security/2026-11-26-*`.

## Secrets live catalog + unified security plan (read-only)

`playbooks/secrets-catalog.yml` builds a live, metadata-only catalog of
secret-shaped files across all in-scope hosts (SSOT-manifest-derived eligible
set). ONE batched probe per host walks `~/.config` and `~/.local/share`,
filters secret-ish names remotely (excluding browser/app-profile, venv, cache,
log and dist noise), `stat`s modes and `grep -oE`-extracts env key **names
only** (never values) locally on the target; only compact
`mode<TAB>path<TAB>KEY,KEY` lines return. It reconciles the discovered set
against declared slots and reports undeclared secret files (warn; error when an
undeclared file under `~/.config/secrets`/`~/.config/ada-ha` has a bad mode).
Declared-slot drift remains owned by `secrets-compliance.yml`. Both are
read-only; rotation is the console's job.

> 2026-12-13: the first version ran two tasks per discovered file; on hosts
> with ~250k files under `~/.config` that meant thousands of SSH round trips
> and never finished. The single batched probe replaces it.

`playbooks/security-plan.yml` is the unified single entry point that runs both
phases in one plan:

```bash
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/security-plan.yml
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/security-plan.yml \
  -e '{"compliance_host_limit":["idc03"],"secrets_catalog_host_limit":["idc03"]}'
ansible-playbook -i ansible/inventory/hosts.yml ansible/playbooks/security-plan.yml \
  -e compliance_fail_on_drift=true -e secrets_catalog_fail_on_drift=true
```

Phase gates: `-e secrets_catalog_fail_on_drift=true` (catalog) and
`-e compliance_fail_on_drift=true` (declared compliance). Write paths remain
separate approval-gated playbooks (see above).

> Run with `ANSIBLE_CONFIG=<repo>/ansible/ansible.cfg` (or from `ansible/`):
> without the config, delegated tasks fail with
> "Attempting to decrypt but no vault secrets found".
