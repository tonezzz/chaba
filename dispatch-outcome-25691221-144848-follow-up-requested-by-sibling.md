# Dispatch outcome — openchamber-real-cause-readonly-diagnosis (OPS-2923)

Follow-up to sibling session devin-4e957ff1fd004dd292dbc692adf1f9cf. Host: tony-dell.
Two phases executed: (1) verified OPS-2921 had mutated the real launchers and restored
all four byte-for-byte from the timestamped backup; (2) read-only root-cause diagnosis.

## Step 1 — OPS-2921 mutation check + rollback

### What OPS-2921 actually did (evidence)

OPS-2921 (`openchamber-desktop-icon-safe-repair`, attempt 143454, ran ~14:41) found the
three spec-named files absent host-wide and instead rewrote the four real OPS-2920
Chrome-PWA launchers. Confirmed by file state at session start (14:48):

- All 4 live files mtime `2026-12-21 14:41:24`, size 400 (vs backup 630/642 bytes).
- Every `Exec=` line (8 total: main + `Desktop Action Appearance-Settings`) rewritten
  to `Exec=xdg-open http://127.0.0.1:3000`.
- `~/.local/share/applications/` twins chmod'ed 600 → 755 (OPS-2920 recorded 600).
- Desktop twins stayed 755 (unchanged mode).
- `gio set metadata::trusted true` applied (residual, see below).
- Backup dir `/home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/`
  exists with `Desktop/` + `applications/` subdirs, 4 files, original mtimes
  preserved (Nov 11 / Dec 19).

### Rollback performed (only mutation this session)

`cp -a` each backup file over its live counterpart (4 files). Backup dir untouched.

| file | cmp vs backup | sha256 (live == bak) | mode | owner | mtime restored |
|---|---|---|---|---|---|
| ~/Desktop/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop | IDENTICAL | cc463140…9ec663 | 755 | tony:tony | 2026-11-11 18:41:52 |
| ~/Desktop/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop | IDENTICAL | 0bd00028…46825e | 755 | tony:tony | 2026-12-19 17:52:47 |
| ~/.local/share/applications/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop | IDENTICAL | cc463140…9ec663 | 600 | tony:tony | 2026-11-11 18:41:53 |
| ~/.local/share/applications/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop | IDENTICAL | 0bd00028…46825e | 600 | tony:tony | 2026-12-19 17:52:47 |

Restored Exec lines (both files, main + action):

- hbbl…: `Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=hbblfifohofgngfbjbiimbbcimepbdcb`
  (action adds `"--app-launch-url-for-shortcuts-menu-item=http://localhost:3000/?settings=appearance"`)
- podb…: `Exec=/opt/google/chrome/google-chrome --profile-directory=Default --app-id=podbmjelmhhoobihgnhbcjnjoiicfonj`
  (action adds `"--app-launch-url-for-shortcuts-menu-item=https://ada-ocb.surf-thailand.com/?settings=appearance"`)

### Residual / notes

- `metadata::trusted=true` remains set on the two Desktop launchers (GVfs metadata,
  not file content — cannot be restored from the file backup). Benign and arguably
  desired: untrusted desktop launchers get blocked/prompted. Left as-is.
- The three wrongly-assumed filenames (`open-chamber.desktop`, `openchamber-2.desktop`,
  `openchamber.desktop`) confirmed absent in ~/Desktop, ~/.local/share/applications,
  /usr/share/applications — nothing to restore there.
- No other launcher paths were touched; `chrome-cmkncekebbebpfilplodngbpllndjkfo-Default.desktop`
  and `chrome-nmmhkkegccagdldgiimedpiccmgmieda-Default.desktop` mtimes predate OPS-2921
  (Dec 18 / Oct 5) — untouched.
- After verification, all further inspection was strictly read-only.

## Step 2 — READ-ONLY root-cause diagnosis

### X / session topology

- Physical seat: loginctl session **31**, seat0, gdm-password, Type=x11, leader 9612.
  `lxqt-session` → Xorg `vt2` PID 10981 → **DISPLAY=:0** (Xauthority
  `/run/user/1000/gdm/Xauthority`). DE is **LXQt** (not GNOME — no gnome-shell;
  openbox is the WM).
- RDP session: loginctl session **c5**, Service=xrdp-sesman, leader 46997
  (`xrdp-sesexec`), Remote=yes, **Display=:10**, started 2026-12-21 13:51:11.
  Spawns `Xorg :10` PID 47002 (`-config xrdp/xorg.conf`, xorgxrdp) + `xrdp-chansrv`
  47033 + its own `lxqt-session` 47350 / `pcmanfm-qt --desktop` 47483 /
  `lxqt-panel` 47491 — a full separate LXQt desktop on :10.
- xrdp daemons: `xrdp-sesman` PID 2038, `xrdp` PID 5377 (both root, since Nov 30).
- Extra: Xvfb on :99 (PID 2423) — unrelated virtual display.
- `/tmp/.X11-unix/`: X0 (Nov 30), X10 (Dec 21 13:51), X99.

### Chrome process state

- Exactly ONE Chrome browser instance: PID **1612140**
  `/opt/google/chrome/chrome --profile-directory=Default --app-id=cmkncekebbebpfilplodngbpllndjkfo`,
  started **2026-12-12 08:52:16**, ~40 child processes (renderers/gpu/utility).
- Parent chain: 1612140 ← `lxqt-session` 11115 ← `gdm-x-session` 10968 ←
  `gdm-session-worker` 9612 ← `gdm3` — i.e. **bound to the physical seat0 session**.
- `/proc/1612140/environ` is **all NUL bytes** (Chrome zeroes its environ region),
  so DISPLAY is not directly readable; session DISPLAY proven via parent chain
  (`lxqt-session` 11115 environ: `DISPLAY=:0`, `XDG_CURRENT_DESKTOP=LXQt`) and
  live X window ownership (below).
- Profile singleton: `~/.config/google-chrome/SingletonLock -> tony-dell-1612140`,
  `SingletonSocket -> /tmp/com.google.Chrome.9FoyO5/SingletonSocket`.
- **No chrome process exists in the xrdp session** (sid 2038 process list: only
  LXQt/openbox/pcmanfm-qt/portal helpers).

### Live X window evidence (read-only xprop/xwininfo)

- `:0` `_NET_CLIENT_LIST`: chrome-owned windows present — "Ada admin – Home
  Assistant - Google Chrome", "LINE" (PID 1612140). Chrome renders on the
  physical display.
- `:10.0` `_NET_CLIENT_LIST`: **zero application windows** — only LXQt panel /
  pcmanfm-qt desktop / portal helpers. Nothing chrome-related can appear there.

### Web-app registration state (`~/.config/google-chrome/Default`)

- `Web Applications/Manifest Resources/` contains icon dirs for BOTH
  `hbblfifohofgngfbjbiimbbcimepbdcb` and `podbmjelmhhoobihgnhbcjnjoiicfonj`
  (plus 10 other app-ids).
- `Preferences → web_app_install_metrics` has entries for both target app-ids
  (install_source=4) and for `cmkncekebbebpfilplodngbpllndjkfo`.
- Site-engagement prefs show real usage: `http://localhost:3000,*` and
  `https://ada-ocb.surf-thailand.com:443,*` buckets with visits/engagement
  timestamps (Dec 19–20 era).
- Nuance: `web_apps.web_app_ids` lists only `cmkncekebbebpfilplodngbpllndjkfo`;
  OPS-2920 additionally verified registration via Sync Data LevelDB +
  Preferences window-bounds. Registration is intact; `web_app_ids` appears to be
  a sync-tracking subset, not the full install registry.

### Journal evidence (system + user, 13:45–14:55, secrets excluded)

- Four transient scopes `app-com.google.Chrome-{49429,73994,103969,154051}.scope`
  started at **13:52:16, 14:07:17, 14:22:17, 14:37:17**, each living ~16s
  (1.0–1.5s CPU, ~50MB peak) then exiting. The `app-<id>-<pid>.scope` naming is
  the GLib/GAppInfo `.desktop`-launch pattern — i.e. launcher activations, not
  terminal runs. ~16s lifetime + immediate exit is the signature of
  **singleton handoff**: new chrome finds SingletonLock held by 1612140, forwards
  the open request, exits. First launch ~1min after the RDP session started
  (13:51:11) — consistent with Tony's first icon click.
- xrdp-sesman logged routine RR/keyb negotiation at session start and a normal
  client disconnect at 13:53:24. No chrome/xrdp/lxqt errors in the window;
  DE is LXQt so no gnome-shell logs exist.

## Root cause

The desktop icons are fine; the failure is **display/session split + Chrome
singleton**:

1. Tony's phone RDP lands in xrdp session c5 → LXQt desktop on **:10**.
2. pcmanfm-qt on :10 shows the two "OpenChamber" PWA icons (~/Desktop).
3. Click → `Exec=/opt/google/chrome/chrome --profile-directory=Default --app-id=…`
4. Profile `Default` already has a live instance (PID 1612140) owned by the
   **seat0 physical session on :0** and holding SingletonLock.
5. The launcher process hands off via the singleton socket and exits (~16s);
   the PWA window opens **in the existing instance on :0** — invisible over RDP.
   Net effect on :10: "click does nothing."

Corollary: OPS-2921's `Exec=xdg-open http://127.0.0.1:3000` rewrite could NOT have
fixed this — `xdg-open` → default browser → same Chrome singleton → same :0
handoff (and it degraded the launchers from PWA-window to plain browser tab).
Rollback was the correct call. A real fix needs either a separate Chrome
`--user-data-dir` for the RDP session, an explicit `DISPLAY=:10` wrapper with an
isolated profile, or a non-Chrome launcher for the RDP desktop — decision belongs
to the sibling/durable-fix session, not this card.

## Verification

- `cmp` byte-identical + sha256 match for all 4 restored files (table above);
  modes 755/600 and original mtimes confirmed via `stat`.
- Backup dir preserved untouched at
  `/home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/`.
- All Step-2 commands were read-only (loginctl/who/ps/lsof/ss/xprop/xwininfo/
  journalctl/file reads). No writes outside the 4 authorized restores.

spec_coverage:
  - item: "Step 1.1 inspect real launcher paths + 3 wrong filenames; report paths/modes/mtimes/Exec/backup dir"
    status: done
    note: "all reported above; wrong filenames confirmed absent host-wide"
  - item: "Step 1.2 determine whether OPS-2921 rewrote launchers/modes/trusted metadata"
    status: done
    note: "yes — 4 files rewritten 14:41:24, Exec→xdg-open, applications twins 600→755; trusted=true set (residual)"
  - item: "Step 1.3 restore affected files from timestamped backup if rewritten"
    status: done
    note: "all 4 restored via cp -a; cmp IDENTICAL + sha256 + modes/owners/mtimes verified"
  - item: "Step 1.4 stop all mutation after rollback"
    status: done
    note: "only read-only inspection after restore; verified"
  - item: "Step 2 xrdp/X session state (loginctl/who/ps, DISPLAY mapping)"
    status: done
    note: "RDP=c5/:10.0 xorgxrdp LXQt; physical=31/seat0/:0 gdm LXQt; Xvfb :99 noted"
  - item: "Step 2 Chrome process state + DISPLAY from environ"
    status: done
    note: "single instance PID 1612140 parented to seat0; environ zeroed by Chrome — DISPLAY proven via parent chain + X windows + SingletonLock"
  - item: "Step 2 web-app registration state for both app-ids"
    status: done
    note: "install_metrics + Manifest Resources + site-engagement evidence present; web_app_ids nuance reported"
  - item: "Step 2 user journal errors around click/repair window"
    status: done
    note: "4 transient app-com.google.Chrome scopes ~16s each = singleton handoffs; no errors"
  - item: "End with comm beginning 'no-op:'"
    status: done
    note: "posted to card comms"

lessons:
  - Chrome zeroes /proc/<pid>/environ (all NULs) — DISPLAY is not recoverable that way; prove session binding via ppid chain to lxqt-session/gdm-x-session instead.
  - `app-com.google.Chrome-<pid>.scope` transient units in the user journal are the fingerprint of .desktop/GAppInfo launches — ~16s lifetime + exit = singleton handoff to an already-running instance.
  - OPS-2921-class "normalize Exec to xdg-open URL" repairs cannot fix cross-session Chrome launches: xdg-open hits the same profile singleton and the window still lands on the owning session's display.
  - tony-dell desktop is LXQt (openbox WM), not GNOME — journal checks for gnome-shell are dead ends; look at lxqt-session/pcmanfm-qt/openbox instead.
