# Dispatch outcome — phone-remote-screen-icon-tony-dell

Date: 2026-12-22 · Runner: tony-dell · Card: `phone-remote-screen-icon-tony-dell`

## Result: STOPPED at spec's missing-tool branch — install decision raised

The spec says: *"If adb/scrcpy are missing, stop and report exact package/install
decision needed rather than improvising."* scrcpy is missing, so no files were
installed. A board request (`scrcpy-is-not-installed-on-tony-dell-pro-1db495`)
was raised on the card with clickable options, and
`$TASK_DIR/needs-input.txt` was written for the operator.

## Probe findings (all read-only, verified 2026-12-22 ~10:30 +07)

**adb — PRESENT**
- `/usr/bin/adb` — Android Debug Bridge 1.0.41, Version 34.0.5-debian (apt-installed)
- `adb devices -l`: daemon starts fine, **0 devices attached**
- `adb mdns services`: empty
- `adb connect 100.92.65.6:5555` → `failed to connect ... Connection refused`
- `ping 100.92.65.6` OK (6ms, tailscale direct via 192.168.2.79) — tailnet path
  is healthy; the phone's adbd simply isn't accepting connections (consistent
  with the card note that phone adb/ssh/phoneapp are down; known CachedFreezer/
  Termux-freeze issue — adbd is a system process but wireless-debugging uses an
  ephemeral mDNS/TLS port, and plain :5555 stays refused unless tcpip mode is on)

**scrcpy — ABSENT everywhere checked**
- Not on PATH; not in `~/bin`, `~/.local/bin` (110 entries), `/usr/local/bin`,
  `/opt`, `/snap/bin`, `~/Applications`, `~/Downloads`
- `dpkg -l`: not installed. `apt-cache policy`: candidate **3.3.4-1** (resolute/
  universe), Installed-Size 278 KB
- **All runtime deps already satisfied**: libavcodec62, libavformat62,
  libavutil60, libavdevice62, libavfilter11, libswresample6, libswscale9,
  libsdl2-2.0-0, libusb-1.0-0, ffmpeg/ffprobe binaries — verified via ldconfig
- No snap, no flatpak (system or user), no docker/podman image or container,
  no AppImage, no systemd user/system units, no autostart entries, no hits in
  shell history, `~/.local/bin` scripts, `docs/kb/`, `scripts/`
- NOTE: card `honor-phone-devnest-edge-eval` comms (2026-12-18) claimed
  "scrcpy mirror on tony-dell" — it is not there now (removed since, or it ran
  under a context that no longer exists). The `phone`/`phone-cmd` helpers
  referenced in SSOT live on tony-macbook, not here.

**Desktop/notify tooling — PRESENT**
- `notify-send` (/usr/bin), `zenity` (/usr/bin) available for the spec'd
  visible-failure path
- `~/Desktop` exists with existing `.desktop` launchers (OpenChamber.desktop
  etc.) — the "Phone Screen" launcher slot is free; no name collision
- No existing phone/scrcpy desktop entries or helpers on this host

**Phone recovery outlook**
- idc03 `phone-watchdog.service` is a **user** unit — `systemctl is-active`
  (system) shows inactive; `systemctl --user` shows **active running**
  ("HONOR phone node watchdog daemon (adb poke-guard -> ssh probe)"), restarted
  2026-12-22 09:42 after an idc03 reboot; 3-min timer backstop also active.
  It may restore adb reachability on its own; until then no live screen proof
  is possible — none is claimed here.

## Install decision requested (board request on the card)

- **A (suggested): `sudo apt install scrcpy` on tony-dell** — packaged 3.3.4-1,
  278 KB, every dep already present; managed + auto-updated. Needs sudo, which
  dispatch cannot use — Tony runs it or approves.
- **B: portable user-level scrcpy tarball → `~/.local`** — no sudo, fully
  reversible (`rm -rf`), latest upstream release; deps verified present. I can
  do this on resume.
- **C: defer** — retry after phone adb recovers / manual later.

## Ready-to-apply plan (blocked only on the above)

Once scrcpy exists:
1. `~/.local/bin/phone-screen` (chmod 755) — wrapper: prefer tailnet
   `adb connect 100.92.65.6:5555`; fall back to `adb mdns services` /
   `_adb-tls-connect._tcp` ephemeral wireless-debugging discovery (pairing is
   already authorized per SSOT — existing adb RSA keys); then
   `scrcpy -s <serial> --window-title "Phone Screen (chaba-phone)"`; on any
   connection failure → `notify-send` + `zenity --error` (whichever is usable
   in the session) and `exit 1`.
2. `~/Desktop/Phone Screen.desktop` (chmod 755) — `Exec=phone-screen`,
   generic phone icon, `Terminal=false`.
3. Validate: `bash -n`, `desktop-file-validate`, exact paths/modes/owners,
   no-phone failure-path run (must fail visibly, no hang — adb connect gets a
   timeout).
4. Rollback: remove only `~/.local/bin/phone-screen` +
   `~/Desktop/Phone Screen.desktop` (+ `~/.local/opt/scrcpy*` if option B).

## spec_coverage

```yaml
spec_coverage:
  - item: "Probe read-only on tony-dell: adb/scrcpy presence+versions, existing phone/scrcpy helpers or desktop entries, notify tools, phone adb reachability"
    status: done
    note: "All probed and reported above — adb 34.0.5 present, scrcpy absent everywhere, notify-send+zenity present, phone adb refused/empty-mDNS"
  - item: "If adb+scrcpy present: install user-level wrapper (~/.config or ~/.local/bin) + ~/Desktop 'Phone Screen' launcher"
    status: not-done
    note: "scrcpy missing → spec's explicit stop-and-report branch taken; board request raised, needs-input.txt written"
  - item: "Wrapper behavior: prefer 100.92.65.6, adb connect :5555, mDNS/ephemeral wireless-debugging discovery, scrcpy with clear window title, visible feedback + nonzero exit on failure"
    status: not-done
    note: "Design ready (see plan above); cannot install/validate until scrcpy decision answered"
  - item: "Constraints: no packages, no sudo, no service restarts, no firewall/edge/xrdp changes, no phone mutation"
    status: done
    note: "Zero mutations made — all probes read-only; adb connect attempt is a standard non-mutating probe"
  - item: "Validate: bash -n, desktop-file-validate, exact paths/modes/owners, no-phone connection failure-path test"
    status: not-done
    note: "No files installed to validate; failure-path test requires the wrapper to exist"
  - item: "Record rollback: remove only newly installed wrapper+launcher"
    status: done
    note: "Nothing installed → rollback is a no-op; future-install rollback paths documented above"
  - item: "Do not claim consumer proof without adb reachability"
    status: done
    note: "Phone adb verified unreachable (5555 refused, mDNS empty); no live-screen claim made anywhere"
```

## How to verify / resume

- Board request `scrcpy-is-not-installed-on-tony-dell-pro-1db495` on the card
  carries the options; `$TASK_DIR/answers.jsonl` receives the answer on resume.
- After scrcpy is installed by whichever option, the remaining work is the
  wrapper + launcher + validation listed above — roughly one short session.
- Card comms has the full probe summary for anyone picking this up cold.

lessons:
- [phone-remote-screen-icon] scrcpy was claimed "on tony-dell" in 2026-12-18 card comms but is absent now — re-probe binaries before assuming prior state; the `phone` helper scripts live on tony-macbook, not dell.
- [phone-remote-screen-icon] phone-watchdog on idc03 is a systemd --user unit — plain `systemctl is-active` over ssh false-negatives it as inactive; check `systemctl --user` first for user units.
- [phone-remote-screen-icon] apt scrcpy 3.3.4-1 on Ubuntu resolute is 278KB with every dep (libav*/SDL2/libusb) already satisfied — install footprint is essentially just the package itself.
- [phone-remote-screen-icon] phone adb down signature: tailnet ping OK + `adb connect :5555` refused + `adb mdns services` empty = adbd not reachable (CachedFreezer/Termux-freeze pattern); wireless-debugging uses ephemeral mDNS ports, not fixed 5555.
