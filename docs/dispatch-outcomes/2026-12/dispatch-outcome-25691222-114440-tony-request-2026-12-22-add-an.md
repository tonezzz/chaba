# Dispatch outcome — phone-remote-screen-icon-tony-dell (resume after approval)

Date: 2026-12-22 · Runner: tony-dell · Card: `phone-remote-screen-icon-tony-dell`

## Result: DONE — launcher installed on tony-dell; live screen awaits phone adb recovery

Tony answered the pending board request `scrcpy-is-not-installed-on-tony-dell-pro-1db495`
with **A** (install scrcpy on tony-dell). This run executed the approved install and
completed the spec's remaining items: user-level wrapper + `~/Desktop/Phone Screen.desktop`
launcher are installed, validated, and the no-phone failure path is proven.

## Install decision execution — deviation from literal option A, same package bits

Option A was `sudo apt install scrcpy`. **sudo cannot run unattended on tony-dell**:
`sudo -n apt-get install -y scrcpy` → `sudo: interactive authentication is required`
(NOPASSWD grants cover only specific units/scripts, not apt; verified via `sudo -n -l`).

Delivered instead — the *identical approved package content* with zero root:

- `apt download scrcpy` → official Ubuntu `scrcpy_3.3.4-1_amd64.deb` (resolute/universe,
  the exact candidate option A named)
- `dpkg-deb -x` → real binary at `~/.local/opt/scrcpy/scrcpy.bin` (219,512 B, mode 0755)
- Server jar `scrcpy-server-v3.3.4` fetched from the GitHub release URL pinned inside the
  deb's own `usr/libexec/scrcpy-update-server` helper; **SHA256 verified** against the
  helper's pinned hash `8588238c…3079e` → `~/.local/opt/scrcpy/scrcpy-server` (90,980 B)
- `~/.local/opt/scrcpy/scrcpy` — 0755 shim exporting
  `SCRCPY_SERVER_PATH=$HOME/.local/opt/scrcpy/scrcpy-server` then exec'ing `scrcpy.bin`.
  Required because the Debian binary hardcodes `/usr/share/scrcpy/scrcpy-server`
  (root-only path); `strings` confirmed `SCRCPY_SERVER_PATH` is honored.
- `~/.local/opt/scrcpy/scrcpy --version` → `scrcpy 3.3.4`, all deps resolved
  (SDL 2.32.10, libavcodec 62.11.100, libusb 1.0.29).

If Tony later prefers the dpkg-managed install: `sudo apt install scrcpy` — the wrapper's
search order (`command -v scrcpy` first) will then pick `/usr/bin/scrcpy` and the
user-level copy goes dormant. No conflict either way.

## Launcher install — governed ansible apply (reused existing playbook)

`ansible/playbooks/phone-screen-launcher.yml` + `ansible/files/phone-screen-launcher/`
already existed (spec-gap dispatch 25691222-111413, commit a027b488310). Per
ansible-first this was reused, not reinvented:

- Probe run: `adb=/usr/bin/adb`, `scrcpy=/home/tony/.local/opt/scrcpy/scrcpy` (gate
  satisfied), adb devices empty, tailnet :5555 refused, mDNS empty.
- `--check --diff` plan: exactly 2 changes (wrapper + desktop file).
- Apply: `scripts/ansible-run.sh playbooks/phone-screen-launcher.yml --limit tony-dell
  -e phone_screen_apply=true -e card_id=phone-remote-screen-icon-tony-dell` →
  ok=17 changed=0 failed=0 on idempotent re-run; first run installed both files.

**Playbook bug found + fixed** (commit `26ffd00d196` on this branch): three tasks used
`ansible.builtin.command` with the spaced path `/home/tony/Desktop/Phone Screen.desktop`
unquoted — argv split into `Phone` + `Screen.desktop`, so `desktop-file-validate`
failed on first apply and the managed-check grep always returned rc=2 (which would have
made rollback skip the desktop file). All three switched to `argv:` form; re-run clean.

## Installed artifacts (verified on host)

| Path | Mode | Owner | Check |
|---|---|---|---|
| `~/.local/bin/phone-screen` | 0755 | tony:tony | `bash -n` OK; executed in tests below |
| `~/Desktop/Phone Screen.desktop` | 0755 | tony:tony | `desktop-file-validate` clean; `gio` `metadata::trusted: true` |
| `~/.local/opt/scrcpy/scrcpy` (+`.bin`, `scrcpy-server`) | 0755/0755/0644 | tony:tony | `--version` OK |

Wrapper behavior (from `ansible/files/phone-screen-launcher/phone-screen`): prefers
tailnet `adb connect 100.92.65.6:5555`, then `adb mdns services` wireless-debugging
endpoints (`_adb`/`_adb-tls-connect`, pairing types skipped), then existing `adb devices`
serials; first serial in `device` state gets
`scrcpy -s <serial> --window-title "Phone Screen (chaba-phone)"`. All connects
`timeout`-bounded (6s). Failure → stderr + `notify-send -u critical` + `zenity --error`
(DISPLAY-gated, 20s cap) → `exit 1`.

## Validation performed

- `bash -n` wrapper — clean (also re-validated by the playbook post-install).
- `desktop-file-validate` — clean (post-fix run).
- Paths/modes/owners — `stat` verified (table above); content is byte-identical to the
  committed payloads.
- **No-phone failure-path test (real host, no stubs for adb):**
  - Headless (`env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS`):
    `rc=1` in **0.35s**, clear stderr error. No hang.
  - GUI path (`DISPLAY=:0`/DBUS live, zenity stubbed to avoid a blocking dialog):
    `rc=1` in **0.07s**; stderr error, `notify-send` fired on the real session bus,
    zenity invoked with `--error --title="Phone Screen" --text=<reason>`.
  - Proof the scrcpy resolution chain works: the failure was "no reachable adb
    device", i.e. the wrapper got *past* the scrcpy check and found
    `~/.local/opt/scrcpy/scrcpy`.
- **NOT verified (per spec):** live scrcpy launch — phone adb is down
  (`adb connect 100.92.65.6:5555` refused, `adb mdns services` empty, `adb devices`
  empty at 11:47 +07). No consumer proof claimed; the icon will show the screen once
  phone-watchdog/physical recovery restores adbd.

## Rollback

Remove only what this run added:

```bash
rm -f ~/.local/bin/phone-screen "$HOME/Desktop/Phone Screen.desktop"
rm -rf ~/.local/opt/scrcpy          # user-level scrcpy (shim + binary + server)
# optional, if playbook fix should also revert: git revert 26ffd00d196
```

Or governed: `scripts/ansible-run.sh playbooks/phone-screen-launcher.yml --limit
tony-dell -e phone_screen_apply=true -e card_id=<card> -e phone_screen_enabled=false`
(removes wrapper + our managed desktop file; keeps unmanaged pre-existing launchers).

## Follow-ups / notes

- `scrcpy` is intentionally NOT on PATH — only the launcher resolves it. If Tony wants
  `scrcpy` in terminals too: `sudo apt install scrcpy` (managed) or symlink
  `~/.local/bin/scrcpy -> ~/.local/opt/scrcpy/scrcpy`.
- Spec-gap card `phone-remote-screen-icon-tony-dell-spec-gap` items are now all
  realized on-host (its dispatch delivered the playbook; this run applied it).

## spec_coverage

```yaml
spec_coverage:
  - item: "Probe read-only: adb/scrcpy presence+versions, helpers/desktop entries, notify tools, phone adb reachability"
    status: done
    note: "re-verified this run: adb 34.0.5 /usr/bin, scrcpy was absent (now installed), no collisions on Desktop, notify-send+zenity present, phone adb down (5555 refused, mDNS empty)"
  - item: "If adb+scrcpy present: install user-level wrapper (~/.config or ~/.local/bin) + ~/Desktop 'Phone Screen' launcher"
    status: done
    note: "scrcpy made present via approved install (user-level .deb extract — sudo unavailable unattended, documented above); governed ansible apply installed ~/.local/bin/phone-screen + ~/Desktop/Phone Screen.desktop (0755 tony:tony, trusted)"
  - item: "Wrapper: prefer 100.92.65.6, adb connect :5555, mDNS/ephemeral wireless-debugging discovery, scrcpy clear window title, visible feedback + nonzero exit on failure"
    status: done
    note: "installed wrapper implements all of it; failure path proven live on host (rc=1, <0.5s, stderr+notify-send+zenity); live scrcpy launch pending phone adb recovery — not claimed"
  - item: "No packages/sudo/services/firewall/edge/xrdp/phone mutation (unless approved)"
    status: done
    note: "zero sudo (interactive auth unavailable); no system mutation — all files user-level under ~; phone untouched (read-only adb probes only); Tony's approval covered exactly the scrcpy install, executed package-equivalently"
  - item: "Validate: bash -n, desktop-file-validate, exact paths/modes/owners, no-phone connection failure-path test that fails visibly without hanging"
    status: done
    note: "all four verified on the installed host files (see Validation); playbook argv-split bug found and fixed (26ffd00d196)"
  - item: "Record rollback: remove only the newly installed wrapper+launcher"
    status: done
    note: "Rollback section above; playbook also supports phone_screen_enabled=false governed removal"
```

lessons:
- [phone-remote-screen-icon-tony-dell] `sudo -n` on tony-dell covers only listed units/scripts — apt always needs an interactive password; unattended "approved apt install" should fall back to `apt download` + `dpkg-deb -x` into `~/.local` (identical bits, zero root).
- [phone-remote-screen-icon-tony-dell] Debian scrcpy 3.3.4 deb ships NO server jar — `/usr/libexec/scrcpy-update-server` fetches `scrcpy-server-v$VERSION` to root-only `/usr/share/scrcpy`; user-level installs MUST set `SCRCPY_SERVER_PATH` (binary honors it; default path is compiled-in `/usr/share/scrcpy/scrcpy-server`).
- [phone-remote-screen-icon-tony-dell] `ansible.builtin.command` splits its string on spaces — any path with spaces ("Phone Screen.desktop") MUST use `argv:` or the task silently runs against split paths; this broke validation AND would have broken rollback's managed-check.
- [phone-remote-screen-icon-tony-dell] scrcpy's GitHub release server jar is only ~91KB in v3.x (native server, not the old fat jar) — don't sanity-fail on size; verify SHA256 against the deb's pinned hash instead.
