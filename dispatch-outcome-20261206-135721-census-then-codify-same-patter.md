# Dispatch outcome — host-config-drift-audit-phase3 (AUD-1874)

Census-then-codify of host-local static config across idc02, idc03,
con01, mn01, tony-dell, tony-macbook, tony-omen, following the
AUD-1787/1799/1800 pattern.

## What changed

- `scripts/ops/host-config-census.py` (new) — per-host collector:
  shell rc vs /etc/skel (size+sha256+added/removed line diff),
  dpkg/pipx/pip packages, authorized_keys fingerprints, ufw/nft
  state, per-user crontabs + /etc/cron.*, /etc/logrotate.d.
- `ansible/playbooks/host-config-census.yml` (new) — stages the
  collector, runs it become-then-unprivileged, writes
  `reports/host-config-drift/raw/<host>.json`.
- `scripts/ops/host-config-drift-report.py` (new) — consolidates raw
  JSON into per-host `<host>.json` + `summary.md`; classifies
  codify candidates, manual packages, undeclared ssh keys, firewall
  posture, cron, logrotate strays. `CODIFY_EXCLUDE` records the
  deliberate tony-omen .bashrc exclusion.
- `ansible/files/<host>/home-rc/` (new) — verbatim codified copies:
  idc02 .bashrc; idc03 .bashrc; mn01 .bashrc/.profile/.zshrc;
  tony-dell .bashrc/.profile/.zshrc; tony-macbook .bashrc;
  tony-omen .profile/.zshrc. con01 stock — nothing codified.
- `ansible/playbooks/<host>-base.yml` (6 files) — `<p>_rc_files`
  dict + controller-side stat / remote stat / drift-list / gated
  copy deploy, folded into the existing `DRIFT-AUDIT` verdict line so
  `config-drift-audit.py` needs no parser change.
- `docs/ssot/jobs/infrastructure/2026-12-06-host-config-drift-audit.yml`
  — durable trail (reports/ is gitignored).
- `reports/host-config-drift/` — raw + per-host JSON + summary.md
  (worktree-local artifacts).

## Result

Census complete; all customized shell rc files codified except
tony-omen .bashrc (commented-out real Anthropic API key — would leak
the secret into git; rotate + strip on host). Report-mode verified
from the tony-dell controller for all six playbooks: `shell rc: in
sync`, changed=0, 0 failed/unreachable. Remaining surfaces are
findings only per spec (posted to the card): undeclared ssh keys,
manual package drift, idc03 missing security posture file, ufw
deny-vs-DROP wording mismatch.

## How to verify

```
# staged controller run (mn01 has no ansible-playbook)
rsync -a ansible/ tony-dell:/tmp/hcc-audit/ansible/
ssh tony-dell 'cd /tmp/hcc-audit/ansible && \
  ansible-playbook -i inventory/hosts.yml playbooks/idc02-base.yml --limit idc02'
# look for: "shell rc: in sync" + DRIFT-AUDIT verdict line
python3 scripts/ops/host-config-drift-report.py \
  --dir reports/host-config-drift --repo .   # regenerate summary
```

lessons:
- ansible `lookup('ansible.builtin.file', ...)` strips the trailing newline — hashing its output never matches `stat get_checksum`; compute expected checksums with `delegate_to: localhost` + `stat` using the same `checksum_algorithm`.
- `{% for k, m in (dict | dict2items) %}` does NOT unpack key/value — it iterates the item's dict keys; use `for item in ...dict2items` then `item.key`/`item.value`.
- Dispatch host mn01 has no ansible-playbook; tony-dell is the controller — rsync the worktree's `ansible/` tree to `/tmp/<stage>/` on tony-dell and run playbooks from there (keeps the served checkout untouched).
- tony-omen ~/.bashrc carries a commented-out real `sk-ant-` key — always secret-scan before codifying live home files into git.
