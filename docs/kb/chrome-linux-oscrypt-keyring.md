---
category: operations
status: verified
created: 2026-12-06
source: auto-kb
---

# Chrome ≥150 os_crypt on Linux — portal backend fails on XFCE/CRD, cookies die on restart

Verified 2027-01-02 (re-verified; `playlive-hosts.yml` inventory changes do not affect keyring behavior) on tony-macbook (Chrome 158.0.8127.88, XFCE via
Chrome Remote Desktop, systemd --user session).

## Root cause

Chrome ≥150 defaults `os_crypt` to the **xdg-desktop-portal "Secret"**
backend. `Local State → os_crypt.portal` records
`prev_desktop` / `prev_init_success`. On XFCE/CRD sessions the portal
can never start:

- `xdg-desktop-portal-gtk` exits `cannot open display:` — DISPLAY is
  absent from the systemd --user manager environment.
- `xdg-desktop-portal.service` then hits its ~90 s start timeout and
  `org.freedesktop.portal.Desktop` never appears.
- Chrome falls back to an unstable key → **all cookies, including Google
  sign-in, are lost on every Chrome restart**.

`--password-store=basic` does **not** fix it — the new os_crypt does not
persist a basic key (`os_crypt.encrypted_key` is never written).

## Fix (verified end-to-end)

Launch Chrome with **`--password-store=gnome-libsecret`**. Chrome then
talks to `org.freedesktop.secrets` directly — no display needed — and
stores a `Chrome Safe Storage` Secret Service item
(`xdg:schema=chrome_libsecret_os_crypt_password_v2`,
`application=chrome`) in the gnome-keyring **login** collection. Cookies
are written as `v11` and decrypt across restarts.

Prerequisite: the login collection must be **unlocked** — CRD/XFCE
sessions leave it locked.

```bash
# check:  -> v b false  means unlocked
busctl --user call org.freedesktop.secrets \
  /org/freedesktop/secrets/collection/login \
  org.freedesktop.DBus.Properties Get ss \
  org.freedesktop.Secret.Collection Locked

# unlock (keyring password on stdin):
printf 'PASS' | GNOME_KEYRING_CONTROL=/run/user/1000/keyring \
  gnome-keyring-daemon --unlock

# if login.keyring is missing/corrupt — recreate fresh (contents of a
# locked+unknown-password keyring are unreachable anyway):
kill <gnome-keyring-daemon pid>
mv ~/.local/share/keyrings/login.keyring{,.bak}
printf 'PASS' | gnome-keyring-daemon --unlock --components=pkcs11,secrets
# creates a new unlocked login.keyring
```

Caveat: a manually started `--unlock` daemon is **not** systemd-managed —
it dies on reboot/logout. Boot-persistent unlock (PAM/CRD session) is a
separate open item.

## Boot persistence (solved 2026-12-07 — CRD sessions never PAM-unlock)

The machine rebooted overnight; the keyring came back **locked**, Chrome
ran ~5 h signed-out, and `Restart=on-failure` didn't restart it after a
clean exit — the whole Colab lane silently died. Fix, all ansible-deployed
by `deploy-playlive-browser.yml`:

- **`~/.local/bin/gnome-keyring-secrets-unlock.sh`** — wrapper that reads
  the password from `~/.config/secrets/gnome-keyring-unlock.env`
  (`GNOME_KEYRING_PASSWORD=`, chmod 600, host-local secret never in git)
  and `exec`s `gnome-keyring-daemon "$@" --unlock`.
- **`~/.config/systemd/user/gnome-keyring-daemon.service.d/10-unlock.conf`**
  — drop-in replacing the vendor `ExecStart` with the wrapper
  (`%h`/`%t` specifiers keep it host-agnostic). The unit is
  `WantedBy=graphical-session-pre.target`, so it wins the
  `org.freedesktop.secrets` name race before the autostart/dbus squatters.
- **`~/.local/share/dbus-1/services/org.freedesktop.secrets.service`** —
  shadow of the vendor dbus service file, same wrapper, as a fallback
  activation path.

Gotchas learned the hard way:

- **`--start` is incompatible with `--unlock`** — the vendor dbus service
  file uses `--start`; appending `--unlock` makes the daemon exit with
  "The --start option is incompatible with --unlock". Drop `--start`.
- A second `gnome-keyring-daemon --unlock` **cannot** unlock a keyring
  owned by an already-running daemon — it must BE the name owner. Kill
  squatters (`pkill -f '[g]nome-keyring-daemon.*components=.*secrets'`)
  then start `gnome-keyring-daemon.service` so the drop-in path wins.
- The session bus runs `dbus-daemon --systemd-activation` — user-level
  `~/.local/share/dbus-1/services/` shadowing may be ignored; the systemd
  drop-in is the reliable path.
- `playlive-chrome.service` uses `Restart=always` (not on-failure) —
  Chrome exiting 0 (window closed, session teardown) must not kill the
  lane.

Verify after boot:

```bash
busctl --user call org.freedesktop.secrets \
  /org/freedesktop/secrets/collection/login \
  org.freedesktop.DBus.Properties Get ss \
  org.freedesktop.Secret.Collection Locked   # -> v b false
pgrep -af gnome-keyring-daemon               # -> ... --unlock in argv
```

## Diagnostics that saved time

- Cookie crypto version = first 3 bytes of `encrypted_value` in
  `Default/Cookies` sqlite: `763130` = v10, `763131` = v11.
- Manual decrypt check (proves key+data valid independent of Chrome):
  `PBKDF2-HMAC-SHA1(secret_string_utf8, salt='saltysalt', iter=1, 16B)` →
  AES-128-CBC, IV = 16 spaces; plaintext = 32-byte host sha256 + value.
- Playwright `context.cookies()` returns **decrypted** values — the
  fastest way to prove os_crypt works without decrypting by hand.
- `os_crypt` init is **async** — pages loaded seconds after Chrome start
  can see a transient signed-out state. Re-check after ~10 s before
  concluding sign-in failed.
- `xdg-desktop-portal` config `~/.config/xdg-desktop-portal/xfce-portals.conf`:
  `[preferred] org.freedesktop.impl.portal.Secret=gnome-keyring` routes
  the portal Secret iface to gnome-keyring if the portal ever runs
  (`/usr/share/xdg-desktop-portal/portals/gnome-keyring.portal` maps it
  straight to `org.freedesktop.secrets`).

## Driving Colab through the same CDP Chrome (verified same day)

- playwright-core at `~/.local/playlive/node_modules/playwright-core`;
  `chromium.connectOverCDP('http://127.0.0.1:9228')`.
- Colab's UI is shadow-DOM heavy — `page.evaluate` +
  `querySelectorAll` does **not** pierce it; playwright locators do.
- Thai UI labels: เชื่อมต่อ = Connect, รันไทม์ = Runtime,
  เปลี่ยนประเภทรันไทม์ = Change runtime type.
- Runtime type shows inside `<colab-connect-button>` shadow text
  (e.g. `เชื่อมต่อ T4`).
- Kernel state: `window.colab.global.notebook.kernel.state`
  (`allocating` | `connected` | …).
- Menus: `div.goog-menu-button[role="button"]` inside `.goog-menubar`;
  menu items are `.goog-menuitem` — **all menus are pre-rendered in the
  DOM**, so filter by `offsetParent !== null` for the open one.
- T4 allocation sat in `allocating` >10 min on a Google AI Pro account —
  poll `kernel.state`; don't assume stuck early.

## Fleet surface

`ansible/files/playlive/playlive-chrome-launch.sh` (in
`deploy-playlive-browser.yml`) carries the flag + display probing;
`playlive-chrome.service.j2` ExecStarts the wrapper. See
`docs/ssot/infrastructure/playlive-hosts.yml` for the per-host lane map.
