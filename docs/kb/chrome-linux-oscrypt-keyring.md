---
category: operations
status: verified
created: 2026-12-06
source: auto-kb
---

# Chrome ≥150 os_crypt on Linux — portal backend fails on XFCE/CRD, cookies die on restart

Verified 2026-12-06 on tony-macbook (Chrome 158.0.8127.88, XFCE via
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
