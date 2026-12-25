# Dispatch outcome — ansible-declare-idc02-doc-archive-url-opencode-binary

Card: `ansible-declare-idc02-doc-archive-url-opencode-binary` (ref SEC-0114)
Branch: `dispatch/25691218-161913-1-ansible-inventory-host-vars-`
Commit: `ab0ae9f3e53` — "ansible(idc02): declare DOC_ARCHIVE_URL, OPENCODE_BINARY, gmail-gdrive skill"

## What changed

1. **DOC_ARCHIVE_URL** — `ansible/inventory/host_vars/idc02/secrets-config.yml`:
   added `DOC_ARCHIVE_URL: http://100.102.134.91:11025` under
   `ada-lab.env.vars` (SEC-1658 plaintext slot). `vault.yml` held a stale
   `DOC_ARCHIVE_URL: http://100.74.146.0:11025` (dead idc01 IP) — removed
   it, because the secrets role merges `config | combine(vault)` with
   **vault winning**, so leaving it would have reverted the live sed fix
   on the next converge. `DOC_ARCHIVE_API_KEY` stays vaulted (secret).

2. **OPENCODE_BINARY** — startup.env content is unmanaged (only file mode
   is probed by ada-ocb-probe). The card's suggested `startup.env.d/`
   drop-in turned out to be a **dead mechanism**: verified on idc02 that
   the dir does not exist, nothing in `@openchamber/web`'s
   `cli-startup.js` reads it, and openchamber-update.yml's `cp ... || true`
   has always been a silent no-op. Documented that in
   `openchamber-update.yml`. Instead added a `lineinfile` task to
   `idc02-base.yml` (the codify-hand-managed-config playbook) pinning
   `OPENCODE_BINARY="/usr/local/bin/opencode"` — single-line touch only,
   since the file is openchamber-cli-managed and holds
   OPENCHAMBER_UI_PASSWORD. Live value confirmed in sync; note
   `/usr/local/bin/opencode` is v2.4.1 (root npm -g) while
   `~/.local/node` carries @opencode/cli 2.4.5 with **no bin link** —
   flagged in playbook comment, possible follow-up.

3. **gmail-gdrive-access skill** — chose codify-over-document:
   `ansible/files/idc02/claude-skills/gmail-gdrive-access/SKILL.md` is now
   the source of truth, deployed to `~/.claude/skills/` by idc02-base.yml
   (applied — live file updated, stale "points at OLD idc01 IP" NOTE
   corrected to use `$DOC_ARCHIVE_URL`). Scoped to idc02 deliberately —
   it's the only `openchamber_hosts` member; interim until ADA-2590.

4. **Playbook runs on idc02**:
   - `secrets-converge.yml --check -e secrets_apply=true --limit idc02` →
     changed=0 (rendered == live for every slot).
   - `secrets-converge.yml -e secrets_apply=true --limit idc02` (real
     apply) → changed=0, no consumer restarts; live
     `~/.config/secrets/ada-lab.env` confirmed
     `DOC_ARCHIVE_URL=http://100.102.134.91:11025`.
   - `idc02-base.yml --check --diff` → only intended skill drift;
     applied with `-e idc02_base_apply=true` (changed=1, skill deploy);
     re-check → `drift=no detail=in sync`.

## Verify

```
cd ansible
ansible-playbook --check -e secrets_apply=true -i inventory/hosts.yml \
  playbooks/secrets-converge.yml --limit idc02   # expect changed=0
ansible-playbook --check -i inventory/hosts.yml \
  playbooks/idc02-base.yml --limit idc02         # expect drift=no
ssh tony@100.123.163.11 'grep DOC_ARCHIVE_URL ~/.config/secrets/ada-lab.env'
# -> DOC_ARCHIVE_URL=http://100.102.134.91:11025
```

## Notes / follow-ups

- `@opencode/cli` under `~/.local/node` (2.4.5, past the 2.4.3 pin) has no
  `bin/opencode` link — npm prefix install didn't create it; that's why
  OPENCODE_BINARY points at the root `/usr/local` v2.4.1 copy. Worth a
  card if the pane should track the pinned version.
- `startup.env.d/` is dead weight in openchamber-update.yml — left in
  place (harmless) with a comment; could be removed in a cleanup pass.

lessons:
- secrets role merge order is `config | combine(vault)` — vault wins on
  key collisions; moving a var to secrets_config REQUIRES deleting the
  vault key or the old value silently wins.
- Re-encrypting vault.yml via `ansible-vault view > tmp; edit; encrypt
  --output` works fine but produces a full-file ciphertext diff — normal.
- idc02 = 100.123.163.11, idc03 = 100.102.134.91 — easy to mix up; the
  doc-archive service lives on idc03.
- startup.env.d/ looked like a real drop-in mechanism but has zero
  consumers — verify a "preferred mechanism" actually exists before
  building on it.
