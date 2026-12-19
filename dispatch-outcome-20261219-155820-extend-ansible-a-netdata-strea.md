# Dispatch outcome — ansible-declare-session-ops-changes

Card: `docs/ssot/kanban/cards/ansible-declare-session-ops-changes.yml`
Branch: `dispatch/20261219-155820-extend-ansible-a-netdata-strea` (committed, not pushed)

## What changed (all under `ansible/`)

**(a) Netdata streaming config** — new `playbooks/netdata-streaming.yml`:
converges only the `send charts matching` line in `/etc/netdata/stream.conf`
via `lineinfile` (regexp replace, `backup: true` → timestamped sibling,
inserts after `destination` if absent). Value per host_var
`netdata_send_charts_matching`: idc03 = the live filtered set
(`!app.* !user.* !usergroup.* !systemdunits_* !prometheus_* !chrony_* !redis_* *`),
con01/idc02/mn01/tony-dell = `'*'` — all added to `inventory/host_vars/*/vars.yml`.
Stat-gated so non-streaming hosts skip; tony-omen (docker receiver) and
tony-macbook (!macos) fall out naturally. Change notifies a netdata restart.
`netdata-alarm-tuning.yml` still owns health.d only — no overlap.

**(b) gmail-netdata-hygiene** — new `playbooks/idc03-gmail-netdata-hygiene.yml`
+ `files/idc03/local-bin/gmail-netdata-hygiene.py` +
`files/idc03/user-units/gmail-netdata-hygiene.{service,timer}` — verbatim
byte-identical captures of the live hand-installed files (scp+diff verified).
Apply-gated (`-e gmail_hygiene_apply=true`), enable-only, never starts the
oneshot. Declared as ansible-managed, NOT an ssot.jobs.yml job (tony-owned
~/.local/bin tool; gmail.py resolves via the idc03 exec checkout).

**(c) devin-cap drop-in** — new `playbooks/board-api-devin-cap.yml` +
`playbooks/templates/board-api-devin-cap.conf.j2` rendering
`~/.config/systemd/user/chaba-board-api.service.d/devin-cap.conf` with
`BOARD_API_DEVIN_CAP` from host_var `board_api_devin_cap` (idc03=3 in
host_vars with trial-verdict comment; template header references card
devin-lane-adaptive-cap / DEV-0096 — adaptive effective_cap decays under
this static ceiling). Apply-gated; never restarts board-api.

**(d) Lab mirror decision** — recurring pull timer, and it already exists:
`chaba-data-sync.timer` on idc03 (declared in ssot.jobs.yml, card
ops-shared-data-tier) pulls `gold-thb-usd-causality/data` from tony-dell
into `~/CascadeProjects/chaba-data/` nightly — status.json shows the
gold-lab leg rc=0 (391M). The ad-hoc `~/lab-data-mirror/` on idc03 (385M,
2026-12-15 one-shot rsync) is unreferenced stale duplicate — recommended
for deletion but NOT deleted (destructive; flagged for Tony/next sweep).
Full rationale in `docs/ssot/jobs/ops/2026-12-19-ansible-declare-session-ops.yml`.

`ansible/README.md` layout updated with the three new playbooks.

## --check --diff results (run from this worktree, ansible core 2.21.7)

- `netdata-streaming.yml --limit idc03`: **changed=0** — live filter already
  matches the host_var.
- `netdata-streaming.yml --limit 'con01,idc02,idc03,mn01,tony-dell'`:
  changed=0 on all reachable hosts; **con01 unreachable via ssh from
  itself** (self-ssh publickey denied) — verified locally instead:
  `/etc/netdata/stream.conf` has `send charts matching = *` = its host_var.
- `idc03-gmail-netdata-hygiene.yml --limit idc03`: changed=2 — **mode drift
  only** (live script 0775→0755, units 0664→0644); content byte-identical.
  Timer: enabled/active, last service result=success rc=0.
- `board-api-devin-cap.yml --limit idc03`: changed=1 — adds managed-header
  comments only; `Environment=BOARD_API_DEVIN_CAP=3` already correct
  (confirmed via `systemctl --user show -p Environment`).

**Drift found:** file-mode drift on the two hygiene files (live umask
0775/0664 vs declared 0755/0644) — cosmetic; first apply tightens modes.
No content drift anywhere. No apply performed (dispatch rails: no deploy
without explicit instruction) — all three playbooks are apply-gated and
idempotent for whoever runs them post-merge.

## How to verify

- `cd ansible && ansible-playbook playbooks/netdata-streaming.yml --check --diff --limit idc03` → changed=0
- `ansible-playbook playbooks/idc03-gmail-netdata-hygiene.yml --check --diff --limit idc03` → only mode diffs
- `ansible-playbook playbooks/board-api-devin-cap.yml --check --diff --limit idc03` → header-comment diff only
- Apply (post-merge, from a controller checkout): each playbook with
  `--limit idc03` + its `*_apply=true` var + `-e card_id=...`.

lessons:
- ansible template/copy `src` resolves relative to the playbook dir — templates live in `playbooks/templates/`, not top-level `ansible/templates/`.
- Self-referencing play vars (`x: "{{ x | default(2) }}"`) are fragile — put `default()` inside the template/task expression instead.
- con01 cannot ssh to itself — fleet `--check` runs from con01 report it unreachable; verify con01-local state directly.
- idc03 `/etc/netdata/stream.conf` is world-readable — stat/report tasks need no become; only the lineinfile write does.
