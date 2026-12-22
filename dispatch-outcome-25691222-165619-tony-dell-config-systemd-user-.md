# Dispatch outcome — playlive-chrome-dell-unit-retire-or-converge

Card: `playlive-chrome-dell-unit-retire-or-converge` · Branch: `dispatch/25691222-165619-tony-dell-config-systemd-user-` · Commit `2a27a17e81c`

## Decision

Tony's board request was already answered before this dispatch ran: **converge** (keep the Google-login `~/.config/playlive-chrome` profile, headless). Implemented and **applied live on tony-dell**.

## What changed (commit 2a27a17e81c, 7 files)

- `ansible/playbooks/deploy-playlive-browser.yml` — new `tony-dell` lane: `cdp_port: 9224`, `headless: true`, `playlived: false` (local daemon stays masked — parked 2026-11-24), `gnome_keyring_unlock: false` (no `gnome-keyring-unlock.env` on dell), `start_url` = ada-ha opencode-worker page. New `10-headless.conf` drop-in mechanism; `lane.playlived` gates all daemon tasks; `lane.gnome_keyring_unlock` gates the whole keyring block; enable/restart split per-unit (masked playlived would have failed the old combined command); clone guard skips when the profile already exists (rsync --delete would have stomped the signed-in profile); explicit `.service.d` dir tasks (template/copy don't create parents — latent bug fixed for the keyring drop-in too).
- `ansible/files/playlive/playlive-chrome-headless.conf.j2` — new drop-in template (CDP_HEADLESS=1 + optional CDP_START_URL).
- `ansible/files/playlive/playlive-chrome-launch.sh` — `CDP_START_URL` env (default `about:blank`, backward compatible).
- `ansible/inventory/hosts.yml` — tony-dell joins `playlive_browser` group.
- `docs/ssot/infrastructure/playlive-hosts.yml` — dell `cdp` → `:9224` with both-lanes description; `visual_debug.remote_url` → `:9224` + masked-daemon caution.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — `playlive-chrome.service` moved `expected_absent` → `expected_services` (OPS-0725 entry was stale); `chrome-cdp-headless.service` `expected_absent` annotated as kept drift.
- `docs/ssot/jobs/infrastructure/2026-12-22-playlive-chrome-dell-converge.yml` — job trail with verification + followups.

## Port decision (the real design call)

`:9222` stays the ephemeral playwright verification lane (`chrome-cdp-headless.service`, `/tmp` profile, no login) — the original reason dell was excluded. The playlive lane got **`:9224`** instead of evicting it: nothing retired, no double-bind, playwright lane untouched. `playlive-hosts.yml` updated to match.

## Live verification (all on tony-dell, post-apply)

- `ansible-playbook deploy-playlive-browser.yml --check --diff --limit tony-dell` → ok=12 changed=6 failed=0 (unit diff: DISPLAY=:20/9222/basic ExecStart → wrapper + CDP_PORT=9224).
- `... -e playlive_browser_apply=true --limit tony-dell` → ok=17 changed=4 failed=0; lane status `cdp=9224 (UP), headless=True`.
- `systemctl --user status playlive-chrome.service` → **active (running), enabled**, drop-in `10-headless.conf` loaded; Chrome 159 `--headless=new --password-store=gnome-libsecret` on `127.0.0.1:9224`.
- `curl :9224/json/version` → 200; `/json/list` shows the opencode-worker page loading.
- Re-run `--check` → changed=0 (idempotent).
- `chrome-cdp-headless.service` restarted (was dead since the 11:40 reboot — its 11:47 re-enable never started it): `:9222` CDP 200 again. Both lanes listening.
- Old broken unit backed up at `/tmp/playlive-chrome.service.pre-converge-20261222` (also fully captured in session transcript).

## Caveats / follow-ups (durable in job doc + card SEC-3045)

- opencode-worker currently shows **Cloudflare Access login** — os_crypt backend switched `basic`→`gnome-libsecret`, old cookies don't decrypt. One interactive sign-in inside the profile needed (headed run or CDP-driven) — carded as SEC-3045 with Tony.
- Boot-before-login: no autologin on dell + no `gnome-keyring-unlock.env` → after cold boot to greeter the keyring is locked; Chrome degrades until login + `systemctl --user restart playlive-chrome`. Permanent fix = Tony creates the env file then flip `gnome_keyring_unlock: true` — also in SEC-3045.
- `playlived.service` stays masked → chrome-live sessions (`visual_debug`/`fallback` :9230) still dead — pre-existing, flagged in playlive-hosts.yml note.
- `chrome-cdp-headless.service` is declared-absent drift kept deliberately — annotated in ssot.audit.hosts.yml.
- `playlived-dell.service`/`playlived.mjs` still default CDP `:9222` (ephemeral chrome) — if the dell daemon is ever unmasked, chrome-live attach should target `:9224`.

spec_coverage:
  - item: "Decision (a) retire vs (b) converge — add tony-dell to playlive_browser_lanes with CDP_HEADLESS=1 drop-in if profile still wanted"
    status: done
    note: "Tony answered 'converge' on the card request (2026-12-22 16:14) before dispatch ran; implemented exactly that."
  - item: "Converge via ansible (deploy-playlive-browser.yml lane + drop-in), keep Google-login ~/.config/playlive-chrome profile"
    status: done
    note: "Applied live: unit ansible-managed, enabled, active; CDP :9224 verified 200; profile untouched (clone skipped via new profile_present guard); opencode-worker start URL preserved via CDP_START_URL."

lessons:
  - ansible `template`/`copy` do NOT create parent dirs — any `*.service.d/` drop-in dest needs an explicit `file` task first (latent bug also present for the keyring drop-in).
  - `systemctl --user enable` creates the wants symlink but does NOT start the unit — a unit 'enabled 2026-12-22' can still be dead until next boot or manual start; check is-active, not just is-enabled.
  - In `ansible-playbook --check`, `command`/`uri` tasks report as skipped — verify real state with live probes after apply, not the check recap.
  - Masked unit + combined `systemctl enable a.service b.service` = whole task fails; per-unit enable tasks (or a lane.playlived gate) are required when a host parks one unit of a bundle.
  - Profile-clone one-shots need an 'already exists' guard, not just a marker file — pre-ansible profiles (dell's signed-in one) have no marker and rsync --delete would destroy them.
