# Dispatch outcome — openchamber-desktop-icon-readonly-diagnosis

Card: `openchamber-desktop-icon-readonly-diagnosis`
Host inspected: **tony-dell** (as user `tony`, GNOME desktop reached via Chrome Remote Desktop — consistent with Tony's "phone RDP works" note)
Mode: READ-ONLY. No files edited, no services touched, no installs.

## Headline finding

There are **TWO desktop icons both named "OpenChamber"** — Chrome PWA launchers
installed 9 days apart, pointing at two different backends, with byte-identical
icon images. Everything about the launchers themselves is technically valid;
the "broken icon" is almost certainly the **duplicate/confusing pair** plus the
fact that the newer one (public edge) lands on a Cloudflare Access login wall
when the Chrome profile has no valid Access session.

## 1. Desktop launchers found

`~/Desktop/` contains exactly two OpenChamber-related entries (plus GNOME
stock icons `computer/network/trash-can/user-home.desktop` and one jpeg):

### A. Local-backend PWA — installed 2026-11-11

- Path: `/home/tony/Desktop/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop`
- `stat`: mode=755 owner=tony:tony mtime=2026-11-11 18:41:52 +0700 size=630
- Twin copy: `/home/tony/.local/share/applications/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop` (mode=600, same mtime)
- `desktop-file-validate`: clean (rc=0)

```
[Desktop Entry]
Version=1.0
Terminal=false
Type=Application
Name=OpenChamber
Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=hbblfifohofgngfbjbiimbbcimepbdcb
Icon=/home/tony/.local/share/icons/hicolor/512x512/apps/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.png
StartupWMClass=crx_hbblfifohofgngfbjbiimbbcimepbdcb
Actions=Appearance-Settings
[Desktop Action Appearance-Settings]
Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=hbblfifohofgngfbjbiimbbcimepbdcb "--app-launch-url-for-shortcuts-menu-item=http://localhost:3000/?settings=appearance"
```

- Chrome sync registry (`Default/Sync Data/LevelDB`) maps this app-id to
  `http://localhost:3000/`, manifest name "OpenChamber", description
  "Web interface companion for OpenCode AI coding agent".

### B. Edge-backend PWA — installed 2026-12-19

- Path: `/home/tony/Desktop/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop`
- `stat`: mode=755 owner=tony:tony mtime=2026-12-19 17:52:47 +0700 size=642
- Twin copy: `/home/tony/.local/share/applications/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop` (mode=600, same mtime)
- `desktop-file-validate`: clean (rc=0)

```
[Desktop Entry]
Version=1.0
Terminal=false
Type=Application
Name=OpenChamber
Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=podbmjelmhhoobihgnhbcjnjoiicfonj
Icon=/home/tony/.local/share/icons/hicolor/512x512/apps/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.png
StartupWMClass=crx_podbmjelmhhoobihgnhbcjnjoiicfonj
Actions=Appearance-Settings
[Desktop Action Appearance-Settings]
Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=podbmjelmhhoobihgnhbcjnjoiicfonj "--app-launch-url-for-shortcuts-menu-item=https://ada-ocb.surf-thailand.com/?settings=appearance"
```

- Sync registry maps this app-id to `ada-ocb.surf-thailand.com`, name
  "OpenChamber" (window title seen in session data: "ada-ocb-kanban |
  OpenChamber").

### Related but NOT on Desktop

- `~/.local/share/applications/chrome-cmkncekebbebpfilplodngbpllndjkfo-Default.desktop`
  (mode=600, mtime 2026-12-18) — "Chrome Remote Desktop" PWA →
  `https://remotedesktop.google.com/access/`. This is the phone-RDP path Tony
  confirmed working; chrome-remote-desktop host processes are running.
- `~/snap` contains only snap-store/firmware-updater/prompting-client —
  nothing OpenChamber-related.
- `/usr/share/applications` grep hits were false positives (`ocb` inside
  MimeType strings like `application/docbook+xml`); no system launcher.

## 2. Exec / icon / profile validity — all green

- Browser binary: `/opt/google/chrome/google-chrome` exists, mode 755
  root:root (1034-byte wrapper script); `/usr/bin/google-chrome` also on PATH.
  Chrome is currently running (many renderer processes, ozone x11).
- Profile: `--profile-directory=Default` → `~/.config/google-chrome/Default`
  exists and is the live profile.
- Icons: `~/.local/share/icons/hicolor/{32,48,128,256,512}x512/apps/chrome-<id>-Default.png`
  all present for both ids, valid PNGs. **The two 512px icons are
  byte-identical** (md5 `b33e2d26812eefe1fc1ac1b0fe0dbfce`) — so the two
  desktop icons are visually indistinguishable.
- StartupWMClass `crx_<app-id>` is the standard Chrome PWA class format.
- Both app-ids still registered: present in `Default/Preferences`
  (`web_app_install_metrics`, window-bounds `_crx_<id>` entries = both have
  been launched as windows) and in `Default/Sync Data/LevelDB` web_apps
  records; both have `Manifest Resources/<app-id>/` dirs.
- No `~/.config/chromium`; no other browser profiles involved.

## 3. Backend service health (read-only)

- `systemctl --user status openchamber.service`: **active (running)** since
  2026-12-05, unit file `~/.config/systemd/user/openchamber.service` + drop-in
  `10-litellm-env.conf`. ExecStart:
  `node ~/.local/node/lib/node_modules/@openchamber/web/bin/cli.js serve
  --foreground --port 3000 --host 127.0.0.1` (env files:
  `~/.config/openchamber/startup.env`, `~/.config/secrets/openchamber.env`,
  `~/.config/secrets/litellm-ocb.env` — values not read).
  Child: `opencode serve --hostname 127.0.0.1 --port 41597`.
- Listening sockets: `127.0.0.1:3000` LISTEN pid 425012 (the unit's MainPID).
  Nothing on tailnet :3000. Port 3001 has an unrelated node process.
- `curl http://localhost:3000/` → **HTTP 200**, `<title>OpenChamber - AI
  Coding Assistant</title>` (37 KB body). Local backend is healthy.
- `openchamber-update.timer`: next elapse 2027-01-01; `openchamber-update.service`
  last ran 2026-12-01 rc=0/SUCCESS.
- No system-level (non-user) openchamber units exist.

## 4. Public edge probe

`curl -L https://ada-ocb.surf-thailand.com/` → **302 →
`https://chaba-team.cloudflareaccess.com/cdn-cgi/access/login/ada-ocb.surf-thailand.com?...`**
→ final page title "Sign in ・ Cloudflare Access". The edge is alive and
fronted by Cloudflare Access (team `chaba-team`); unauthenticated requests get
the Access login, not the app. Whether the edge PWA "works" for Tony depends
entirely on whether that Chrome profile holds a valid CF Access session —
that could not be verified read-only.

## 5. Interpretation for the fix session

Nothing in the launchers is corrupt. Candidate explanations for "fix open
chamber icon on desktop", in likelihood order:

1. **Duplicate identical icons**: two "OpenChamber" icons (desktop + app grid)
   with identical name and icon image but different backends. The Dec-19 edge
   PWA may be the one Tony wants (works from phone/RDP via public URL), and
   the Nov-11 localhost PWA is the stale duplicate — or vice versa.
2. **Edge PWA appears broken**: clicking it opens a Cloudflare Access sign-in
   page instead of OpenChamber if the profile's Access session expired.
3. **Local PWA dependency**: the localhost:3000 PWA only works while
   `openchamber.service` runs on tony-dell (it is up now, enabled).

Suggested fix shapes (for the sibling session to decide — NOT applied here):
dedupe to a single icon, retarget the survivor's app-id/URL, or rename one
icon (e.g. "OpenChamber (local)" vs "OpenChamber (edge)") so they are
distinguishable. Removing a Chrome PWA properly = uninstall via
`chrome://apps` or delete the `.desktop` + icon + web-app registration;
hand-deleting only the Desktop file leaves the app-grid twin.

## spec_coverage

- item: "Find visible desktop/application launchers related to OpenChamber/openchamber/ada-ocb/Chrome PWA across ~/Desktop, ~/.local/share/applications, ~/snap, Chrome profile linkage, /usr/share/applications"
  status: done
  note: "2 PWAs on Desktop + twins in applications dir; Chrome Remote Desktop PWA found; snap/system dirs clean. Full contents captured above."
- item: "For every relevant .desktop: path, stat mode/owner/group/mtime, full contents; extract Exec/Icon/StartupWMClass/Name/Type/URL fields"
  status: done
  note: "All fields reported verbatim for both OpenChamber .desktop files (Desktop + applications copies identical)."
- item: "Determine whether Exec target exists/executable; for PWA launchers identify browser binary, app id/URL, StartupWMClass, icon existence, Chrome profile existence"
  status: done
  note: "All verified: chrome binary 755, Default profile live, icons valid PNGs (identical md5), app-id→URL mapping confirmed via Chrome sync LevelDB."
- item: "Read-only service/URL health: systemctl units, unit file port/command, listening sockets, curl local URLs"
  status: done
  note: "openchamber.service active on 127.0.0.1:3000 (curl 200, correct title); opencode child on :41597; update timer healthy."
- item: "Probe https://ada-ocb.surf-thailand.com/ read-only; note healthy/auth-gated/broken"
  status: done
  note: "302 → Cloudflare Access login (team chaba-team) — edge alive, auth-gated."
- item: "Report concise evidence as comms; end with comm beginning 'no-op:'"
  status: done
  note: "Progress + final comms posted to card; no repo commit expected."

lessons:
- Chrome PWA app-id→start_url mapping on Linux is NOT in Preferences' web_apps block (metrics only) — it lives in `Default/Sync Data/LevelDB/*.ldb` as protobuf-ish records; `strings`/regex extraction reveals origin+name. `Default/Shortcuts` (LevelDB) also shows per-PWA tab titles/URLs.
- Two Chrome PWAs can share identical Name+Icon yet point at different backends — always diff the app-id and the sync-registry URL, not just the .desktop Name field.
- `desktop-file-validate` + `stat` + icon md5 are sufficient read-only proof a PWA launcher is structurally sound; the failure mode is usually duplicate/confusing entries or an auth wall at the target URL, not corrupt files.
- `~/.local/share/applications/chrome-<id>-Default.desktop` and the `~/Desktop` copy are twins — fixing only the Desktop file leaves the app-grid entry.
