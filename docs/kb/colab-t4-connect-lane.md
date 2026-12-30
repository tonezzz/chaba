---
category: operations
status: verified
created: 2026-12-07
source: session
---

# Colab T4 lane — hands-off revive runbook (tony-macbook, fleet-adoptable)

How to bring the DevNest GPU-pack lane back to life without touching the
browser by hand. Built and verified 2026-12-07: T4 allocated, Drive
mounted, cell 1 registered `boot_id 2dc3b142`,
`colab_queue_start` accepted (`request_id 725f2010…`).

## Architecture

```
playlive-chrome.service   headless CDP Chrome :9228
        │  profile ~/.config/google-chrome-playlive (gnome-libsecret)
        ▼
colab-t4-connect.service  playwright retry loop (scripts/colab/colab-t4-connect.mjs)
        │  opens notebook, Change-runtime→T4, Connect, cell 1
        ▼
ada-nest-job-console.ipynb on Drive  cell1=preflight+register, cell2=queue
        ▼
colab_queue_start(boot_id, confirm=True) — via mcp-colab, OR auto-fired
        by the connect script itself when auto-queue is armed
        ▼
queue/runner.py drains packs
```

`playlived` on `:9231` is the agent-facing surface (playlive MCP) —
it can attach to the CDP Chrome (`connectOverCDP`) for manual
inspection/clicks when the loop needs a nudge.

## Prereqs checklist (in order)

1. **gnome-keyring login collection unlocked** — see
   `chrome-linux-oscrypt-keyring.md`. On CRD/XFCE sessions it locks at
   boot; `gnome-keyring-secrets.service` (dbus-activation shadow +
   drop-in on `gnome-keyring-daemon.service`, deployed by
   `deploy-playlive-browser.yml`) auto-unlocks from
   `~/.config/secrets/gnome-keyring-unlock.env` (chmod 600,
   host-local, never in git). Verify:
   `busctl --user call org.freedesktop.secrets /org/freedesktop/secrets/collection/login org.freedesktop.DBus.Properties Get ss org.freedesktop.Secret.Collection Locked` → `b false`.
2. **`playlive-chrome.service` active** — headless Chrome on :9228.
   `Restart=always` (clean exits no longer kill the lane).
   Check: `systemctl --user status playlive-chrome` +
   `curl -s http://127.0.0.1:9228/json/version`.
3. **Google session alive** — open
   `https://colab.research.google.com/` via playlive/CDP; if it lands
   on a sign-in page the keyring or cookie store regressed — re-check
   step 1 and `Local State → os_crypt` (want `gnome-libsecret`,
   cookies `v11`).

## Revive procedure

```bash
# 1. units up (ansible-converged; or systemctl --user start ...)
systemctl --user start gnome-keyring-secrets.service \
  playlive-chrome.service playlived.service colab-t4-connect.service

# 2. watch the retry loop
journalctl --user -u colab-t4-connect.service -f
#    state log: ~/.local/state/colab-t4-connect.jsonl
#    success line: {"event":"SUCCESS", ...}  (~40 attempts x ~7.5min budget)

# 3. on SUCCESS — cell 1 already ran. Queue start happens one of two ways:
#    a) AUTO (armed): the connect script drops the same start_queue
#       control request mcp-colab writes — no human step. Arm/toggle with
#       the Drive marker (survives redeploys):
#         rclone touch gdrive:ada-nest/queue/auto-queue.enabled   # arm
#         rclone deletefile gdrive:ada-nest/queue/auto-queue.enabled  # disarm
#       or env COLAB_AUTO_QUEUE=1 on the unit. Result is logged as an
#       {"event":"autoqueue", ...} line in the state jsonl.
#    b) MANUAL: mcp-colab.colab_queue_start(boot_id="<id>", confirm=True)
#       or run cell 2 manually. Then watch:
#       mcp-colab.colab_pack_status / colab_session_status
```

## What the loop handles automatically

- Runtime-type picker → selects **T4** before every Connect (Thai UI:
  เปลี่ยนประเภทรันไทม์ = Change runtime type).
- "No GPU backend" dialog → cancels, retries.
- Silent CPU fallback → detected via cell-1 output, disconnects, retries.
- **Drive mount auth** — the permission dialog does NOT match
  `md-dialog`/`[role=dialog]` selectors; it is found by label text
  `เชื่อมต่อ Google ไดรฟ์` / `Connect Google Drive`. Clicking opens an
  `accounts.google.com` OAuth popup (consent screen) — the script walks
  popups and clicks through Continue/Allow.
  **Correction (2026-12-29):** the in-notebook grant is **per-RUNTIME,
  not per-session** — every fresh Colab runtime re-asks on the first
  `drive.mount`, so the clicker must run on every connect, not just the
  first. The account-level OAuth grant does persist. The serve lane
  (`colab-serve-connect.mjs`) got the same handler ported 2026-12-28 —
  before that its keypair cell's `drive.mount` always failed headless
  and the lane could never authenticate its tunnel.
  **Grant watch (2026-12-09):** every consent click is mirrored to Drive
  as `queue/oauth-consent/<ms>.json` (deduped per detail per 10 min) —
  count the files to see whether Google re-prompts periodically.
  `colab-lane-doctor.sh` check 7 reports the count.
- Sign-in page → FATAL (keyring problem — go to prereqs, don't retry).

## Failure modes seen (2026-12-06/07)

| Symptom | Cause | Fix |
|---|---|---|
| Cookies dead after Chrome restart | keyring locked at boot → ephemeral os_crypt key | keyring unlock units above; `--password-store=gnome-libsecret` in launch script |
| Chrome exits 0, lane dead | `Restart=on-failure` misses clean exits | `Restart=always` |
| `mount failed` ValueError, no dialog in DOM | Drive auth dialog not selector-visible; OAuth popup flow | label-text detection + popup walker (commit e940725d2db) |
| T4 "allocating" forever / CPU fallback | Google T4 pool empty | retry loop — capacity droughts last hours; AI Pro CCU helps |
| `open_colab_browser_connection` false | no debuggable Chrome | this lane IS the answer — colab-mcp bridge tab opens via `BROWSER=chrome-cdp-open.sh` into the CDP Chrome; E2E probe: `scripts/colab/colab-mcp-e2e.py` on the colab-mcp host |

## Fleet adoption

`deploy-playlive-browser.yml` converges everything per-lane via
`playlive_browser_lanes` in `playlive-hosts.yml` (macbook enabled;
omen/dell adoption carded — their existing lanes must not be
double-bound). Per-host knobs: CDP/playlive ports, `colab_t4_connect`
flag. The only host-local step is creating
`~/.config/secrets/gnome-keyring-unlock.env` — ansible cannot and
should not carry the keyring password.

## Related

- `docs/kb/chrome-linux-oscrypt-keyring.md` — the crypto root cause
- `docs/kb/colab-mcp-jobs.md` — queue/job-console contract
- `docs/kb/colab-gdrive-cache.md`, `colab-gpu-research.md`
- Card `nesttools-ansible-converge`; lane SSOT `playlive-hosts.yml`
