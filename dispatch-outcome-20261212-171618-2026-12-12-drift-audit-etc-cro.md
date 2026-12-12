# Dispatch outcome — 2026-12-12 drift-audit: con01 staticroute cron.d

Card: `con01-staticroute-cron-d-drift-codified-9c2e54` (OPS-2194)
Branch: `dispatch/20261212-171618-2026-12-12-drift-audit-etc-cro`
Commit: `86a52b58ff7`

## What was found

Two stacked causes for the persistent `staticroute cron.d missing/drifted`
drift flag on con01:

1. **Real drift — already fixed before this session.** Live
   `/etc/cron.d/staticroute` was the old hand-installed file (CRLF,
   `&>/dev/null` bashism, no route wait guard). A prior dispatch applied
   `ansible/files/con01/cron.d-staticroute` at 11:53; verified
   byte-identical to the codified source (sha1
   `6f8a1995f2c76e5a8af070f85c32c4f89f4ec26f`, mode 0644 root:root).

2. **False drift — the actual bug fixed here.** `con01-base.yml`
   compared the live file's `stat.checksum` (raw bytes) against
   `lookup('file', ...) | hash('sha1')`. Ansible's `file` lookup
   **rstrips trailing whitespace by default** (`rstrip: true` in
   `plugins/lookup/file.py`), so the hashed content never equals the
   raw-byte checksum for any file ending in a newline — `drift=yes`
   forever regardless of content. This is the same gotcha already
   fixed in the `*-base.yml` shell-rc blocks
   (`docs/ssot/jobs/infrastructure/2026-12-06-host-config-drift-audit.yml`)
   and worked around in `audit-log-shipper.yml`.

## What changed

- `ansible/playbooks/con01-base.yml`: added a controller-side
  `stat` (`delegate_to: localhost`, `get_checksum`, sha256) of
  `ansible/files/con01/cron.d-staticroute` into
  `con01_staticroute_src_stat`; live-file stat moved to sha256; all
  three checksum comparisons (report line, `con01_drift_yes` fact,
  DRIFT-AUDIT detail) now compare `stat.checksum` vs `stat.checksum` —
  identical to the idc03/tony-dell/mn01 rc-file pattern.
- `docs/ssot/jobs/infrastructure/2026-12-12-con01-staticroute-cron-drift-false-positive.yml`:
  job trail with evidence and verification output.

## Verification

Ran on con01 itself (the audit target) via
`scripts/ansible-run.sh playbooks/con01-base.yml --limit con01 -c local`
(con01 cannot SSH to itself — publickey denied; `-c local` is safe here
because every audit task is read-only and apply tasks are gated off).

- Before fix: `DRIFT-AUDIT ... drift=yes detail=0 junk file(s), staticroute cron.d missing/drifted`
- After fix: `DRIFT-AUDIT ... drift=no detail=in sync`,
  `/etc/cron.d/staticroute -> in-sync`, 0 junk files,
  `sudo -n true` rc=1, `passwd -S` = `tony P`.

The scheduled `config-drift-audit` on tony-dell picks this up after
merge + repo-sync; next scheduled run (~06:50) should report clean.

## How to verify

```
cd <chaba checkout> && scripts/ansible-run.sh playbooks/con01-base.yml --limit con01
# expect: DRIFT-AUDIT playbook=con01-base.yml host=con01 drift=no detail=in sync
```

Or wait for the next `config-drift-audit` card comment (~daily 06:50).

## Side observation

con01's `tony` password is now UNLOCKED (`passwd -S` = `P`) — the
playbook header comment claiming it is locked is stale. Noted in the
job file; no action taken.

lessons:
- ansible `lookup('file')` rstrips trailing whitespace by default — never compare `lookup|hash()` against `stat.checksum`; use `delegate_to: localhost` + `stat` checksum-to-checksum (fleet pattern in *-base.yml rc blocks).
- This exact false-drift bug was already fixed once on 2026-12-06 for rc files but the same anti-pattern survived in con01-base.yml's staticroute check — grep for `lookup('file'...) | hash(` when auditing drift playbooks.
- Dispatch ran ON con01 (the drift target): self-SSH is publickey-denied, so `-c local` was needed for the read-only audit run; apply tasks stayed gated off.
