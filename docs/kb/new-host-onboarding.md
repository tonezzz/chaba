# New Host Onboarding — Standard Procedure

How a fresh machine becomes a first-class Chaba node. Written from the
tony-macbook run (2026-10-11); follow top-to-bottom. Every step is
user-level unless marked **[sudo]** or **[Tony]** (needs his hands/password).

## 0. Orientation (read first)

- Fleet SSOT: `docs/ssot/infrastructure/ssot.host-capacity.yml` (capacity + mesh membership),
  `ssot.host-roles.yml` (roles/offload), `ssot.audit.hosts.yml` (expected services),
  `ssot.secrets.policy.yml` (secret roots), `ssot.kanban.yml#runner_fleet` (dispatch lanes).
- Per-host system page: `docs/ssot/ssot.mysystem.<host>.yml` — keep it live; it is the
  host's status page, not a one-time record.
- Placement decisions go through `host-capacity.yml#placement_policy` — nothing lands
  "by convenience".

## 1. Base provisioning

- OS installed, hostname set, user `tony`, tailscale up with **its own node identity**
  (never reuse a stick identity — `docs/kb/mn01-stick-standard.md`).
- Verify: `tailscale status` shows the host; ping a peer.
- **[Tony]** WiFi join once (no PSKs are recoverable from anywhere — this is always manual).
- **[sudo]** `ufw` per `ssot.security.<host>.yml` (sshd only on LAN+tailnet is the norm).
- If devin-desktop: `bash scripts/devin/install-devin-host.sh` — apparmor profile is the
  only sudo step; watchdog + cron are user-level (devin-desktop runs fine without the
  profile on most hosts — install it if renderer crashes appear).
- If GNOME desktop: `bash scripts/devin/desktop-standard.sh` — standard prefs
  (input sources US + Thai, Super+Space switcher; extend the script as the standard
  desktop grows).

## 2. SSH mesh (both directions)

- Inbound: seed `~/.ssh/authorized_keys` with fleet keys (standard set: omen's
  `id_ed25519_macbook`-style key, dell `mcp-debug@`, dell `cascade`).
- Outbound: `ssh-keygen -t ed25519` if no key, then push the pubkey to every host in
  `host-capacity.yml hosts:` — fastest is via a host that already reaches them:
  `ssh tony-dell 'for h in tony-omen idc02 idc03 mn01; do ssh $h "echo <pubkey> >> ~/.ssh/authorized_keys"; done'`
- Seed outbound SSH from the declared inventory — first BatchMode contact dies
  silently without this:
  `cd <chaba>/ansible && ansible-playbook playbooks/ssh-bootstrap.yml`
  (hashed IPs, retired hosts excluded), then
  `ansible-playbook playbooks/ssh-config-generate.yml` for aliases and
  `ansible-playbook playbooks/ssh-mesh-verify.yml` as the gate. Preview with
  `--check --diff` first; `ssh-mesh-sync.sh` still owns remote authorized_keys.
- Also add the host's own pubkey to its own `authorized_keys` + `ssh-keyscan localhost`
  (lets ssh-mesh-sync run correctly from the host itself).
- Register: add `hosts:` entry in `ssot.host-capacity.yml`; only hard-exclude in
  `scripts/ops/ssh-mesh-sync.sh` when a host genuinely can't participate (michael-ha).
- Verify: `ssh -o BatchMode=yes <each host> hostname` succeeds.

## 3. Repo + toolchain

- Clone `~/CascadeProjects/chaba` (remote `tony-dell:CascadeProjects/chaba-tony-dell` —
  needs the ssh edge from step 2 first).
- `bash scripts/install-hooks.sh` in the clone — arms pre-commit checks + rebase pulls
  (single-writer rule: every checkout gets armed once).
- Git identity: repo-level `user.name=Devin Fleet`, `user.email=devin-fleet@chaba.local`
  (dispatch commits carry this).
- Node: user-space tarball to `~/.local/node` + symlinks in `~/.local/bin`
  (`ssot-validate-all.mjs` and dispatched script tasks need it; no sudo required).
- `mkdir -p ~/.config/secrets && chmod 700` — the only sanctioned secret root
  (`ssot.secrets.policy.yml`); copy only what the host's role needs over ssh
  (e.g. `ha-michael-dev.env` for HA dev work). Never commit, never echo.

## 4. Devin satellite layer

- `scp tony-dell:~/.config/devin/scripts/*.sh ~/.config/devin/scripts/` and
  `mcp-scripts/*` → same paths (repo `.devin/config.json` hooks point at
  `~/.config/devin/scripts/`).
- `~/.config/devin/mcp_config.json`: start from dell's, then per entry —
  - **URL-type** (`mddb`, `alphavantage`, `home-assistant`, `michael-*`): verbatim;
    tailnet URLs resolve anywhere. Check for stale IPs — MDDB leader is **idc03
    (100.102.134.91:9000/mcp)** since the migration.
  - **Command-type that execs locally on dell** (github, postgres, yomi, notebooklm,
    docs, docs-trade, mcp-llama, mcp-weaviate): rewrite to
    `ssh -o BatchMode=yes tony-dell '<original invocation>'` — a satellite host re-execs
    on the control plane instead of re-installing servers+deps.
  - **Already-ssh wrappers** (mcp-debug, mcp-health, mcp-focus, workflows, mcp-gpu):
    verbatim — they ssh from wherever they run.
  - **playlive**: runs locally; repoint `PLAYLIVE_HOSTS_FILE` to the local clone.
- Hygiene timers (create in `~/.config/systemd/user/`): `devin-cleanup.timer`
  (weekly sessions.db prune via `scripts/prune-devin-sessions.sh`),
  `devin-session-prune.timer` (dispatch session GC, `session-prune.py --days 14`),
  `devin-dispatch-watch.timer` (5-min), `devin-dispatch-prune.timer` (weekly).
  Dell-scoped jobs in `ssot.jobs.yml` (devin-summaries-sync, session-audit…) do NOT
  get replicated — they read dell's local ledger.
- **[Tony]** `devin auth login` once — session tokens do NOT port between hosts:
  `credentials.toml` copied from another host reports "not logged in" even though
  identical. Until done, dispatch-type cards can't run on this host.

## 5. Runner enrollment (if the host takes kanban work)

- Install `scripts/devin/devin-dispatch{,-watch,-prune}.sh` → `~/.local/bin/` and
  `dispatch-repos.conf` → `~/.local/share/devin-dispatch/repos.conf`.
- `runner-agent.service`+`.timer` (oneshot every ~60s): `RUNNER_CAP`, `RUNNER_LABELS`
  per the hardware doc / placement policy.
- Push credentials (runner-push-cred-gap, 2026-10-14 ADA-0673 incident): a
  dispatch card for `action.repo: X` is only claimable when the host can push
  repo X. For each repo checkout in the host's `repos.conf`, run
  `git -C <path> push --dry-run origin HEAD:refs/heads/__probe` — declare
  `push:<repo>` in `RUNNER_LABELS` only where it passes. A `git@` remote is
  NOT proof — the deploy key's scope is what matters (macbook's ada-voice
  clone had an ssh remote but a chaba-only key). Hosts without the label
  fall back to a live probe at claim time; hosts that can push nothing
  strand every branch they claim (fleet-health flags `no-push-creds`).
- Mirror cap+labels in `ssot.kanban.yml#execution.concurrency.runner_fleet` prose —
  fleet-health parses it and audits declared `push:<repo>` labels against
  the probe (false label = `push-label-false` violation).
- OpenCode lane hosts: serving `executor=opencode` / lane-routed cards
  needs BOTH the `OPENCODE_LANES=1` drop-in AND a real binary — the
  claim gate fails closed on either missing piece. Declare the
  `opencode` capability in `ssot.host-software.yml` so
  `host-ready-check.py` catches binary drift (omen ran the flag with
  no binary for weeks — card tony-omen-declares-opencode-lanes-1-but-4cbe02).
  Lane enablement itself stays gated per `ssot.devnest-lanes.yml`.
- Task types: `dispatch` needs the devin login; `container` needs podman;
  `script` needs only git+the toolchain — a host can run script-only while pending.
- Verify: `journalctl --user -u runner-agent` clean passes; the runner reports
  capacity on the board.

## 6. SSOT registration (same commit as the code changes)

- `ssot.host-capacity.yml` hosts: entry (role, cores/mem/disk, gpu, note).
- `ssot.kanban.yml` runner_fleet prose.
- `ssot.mysystem.<host>.yml` — installed/pending sections current.
- `ssot.audit.hosts.yml` + `scripts/audit-hosts.py` HOSTS entry.
- `ssot.security.<host>.yml` posture file + index row.
- `ssot.host-roles.yml` block (offload eligibility, headless/web-preview flags).
- `node scripts/ssot-validate-all.mjs` before commit.
- Commit, push; then `ssh tony-dell 'cd ~/CascadeProjects/chaba-tony-dell && ./scripts/git-safe-pull.sh'`
  if the served checkout needs the new content.

## 7. Card the leftovers

Anything **[Tony]** or **[sudo]** gated becomes a kanban `requests:` block or a
backlog card — never a chat-only note. Then update the onboarding card's comms
with installed/skipped/pending.

## 8. Ansible codification (before the host counts as done)

The fleet is codified — every host converges via `ansible/playbooks/*-base.yml`
and is drift-audited daily by `config-drift-audit`. A host is NOT onboarded
until this layer exists. Order matters:

- [ ] `ansible/inventory/hosts.yml` — group + `ansible_host`/`ansible_user`
      entry (wifi hosts also join `wifi_clients`).
- [ ] `inventory/host_vars/<host>/vars.yml` — `secrets_slots`, `host_role`,
      `health_expect_zram` (false if no swap by design), `wifi_profiles`
      (if wifi).
- [ ] Become password: on a controller run
      `scripts/ops/vault-become-setup.sh <host>` — it prompts, encrypts
      `vault-become.yml`, preflights `passwd -S`, smoke-tests `ansible -b`.
      Locked VPS accounts (`passwd -S = L`) fail the preflight: unlock first
      via provider panel root + `chpasswd` (see OPS-1637/idc03 incident).
- [ ] `playbooks/<host>-base.yml` — inventory the host's REAL state first
      (junk files in ~ and ~/.local, sudoers.d, custom units, zram). Write
      converge tasks + a `DRIFT-AUDIT playbook=… host=… drift=…` verdict
      line + the `--limit`/`*_apply` assert gate. Apply vars are per-playbook
      (`<host>_base_apply=true`).
- [ ] Sudo posture: `/etc/sudoers.d/90-tony` → `tony ALL=(ALL) ALL`
      (password-required), NOPASSWD eliminated — the base playbook owns this
      and hard-gates on `passwd -S` so it can't lock out a key-only VPS.
- [ ] WiFi (if applicable): extract PSKs → `vault.yml` `wifi_psks` (NEVER
      print values), declare `wifi_profiles` in vars.yml, add to
      `wifi_clients`. `playbooks/wifi-profiles.yml` converges + audits.
- [ ] `scripts/ops/config-drift-audit.py` `AUDITS` — one tuple per host.
      The audit matches verdict `host==limit`, so group limits do NOT work;
      emit one entry per host.
- [ ] Gate: `scripts/ops/ansible-doctor.py --deep` from a controller —
      all PASS (catches stale-checkout/vault-key failures, OPS-1637 class).
- [ ] Commit via worktree → master; exec checkouts can't commit
      (pre-commit blocks them).

### Scheduled jobs + host secrets (the zero-manual path)

A fresh host needs NO hand scp/curl once the layers above exist — the
converge playbooks close the last gaps (card
ansible-coverage-gaps-restic-secrets-jobs, 2026-12-12):

1. `ansible-playbook playbooks/secrets-converge.yml --check --diff
   --limit <host>` — audits every declared `secrets_slots` entry,
   including tool-dir files via `dest:` (e.g. `~/.config/rclone/
   rclone.conf`) and `src_host`/`src_path` bootstrap fetches from a
   canonical host copy when the slot has no vault backing. Apply with
   `-e secrets_apply=true`. Anything still MISSING after this needs a
   vault seed (`secrets_vault[<slot>]` in `host_vars/<host>/vault.yml`
   on a vault-capable host) — secrets are never templated into the repo.
2. `ansible-playbook playbooks/jobs-units-converge.yml --check --diff
   --limit <host> -e jobs_units_apply=true` — installs the host's
   committed `systemd/generated/<jobs_host>/` manifests into
   `~/.config/systemd/user` + enables rendered timers. THIS is the job
   install path; `scripts/render-jobs.py --install` is deprecated for
   routine installs (single-host bootstrap/debug only).
3. `ansible-playbook playbooks/fleet-restic.yml --check --diff
   --limit <host>` — only for hosts in the `restic_backup` group. The
   role installs a missing restic binary itself (pinned static release
   → `~/.local/bin`), the distro rclone package for `rclone:` repos, and
   fails loudly while `restic-fleet.env` lacks `RESTIC_PASSWORD` — run
   step 1 first.

converge-check.py runs jobs-units-converge + fleet-restic daily per
host; secrets-converge stays manual because `--diff` would render
secret values into digest cards.

Reference implementations: `idc02-base.yml` (cleanest), `con01-base.yml`
(locked-password gate), `wifi-profiles.yml` (secret converge),
`fleet-health.yml` (read-only checks, no apply var).

---

Known per-host deltas: `docs/kb/ubuntu-install-macbook-pro13-3.md` (install),
`docs/kb/hardware-tony-macbook.md` (hw), `ssot.mysystem.<host>.yml` (state).
