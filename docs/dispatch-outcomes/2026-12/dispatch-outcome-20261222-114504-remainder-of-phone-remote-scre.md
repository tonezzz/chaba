# Dispatch outcome — phone-remote-screen-icon-tony-dell-spec-gap-spec-gap

Date: 2026-12-22 · Runner: tony-omen · Card: `phone-remote-screen-icon-tony-dell-spec-gap-spec-gap`
Parents: `phone-remote-screen-icon-tony-dell-spec-gap` (OPS-2992) → `phone-remote-screen-icon-tony-dell` (OPS-2989)
Trail: `docs/ssot/jobs/infrastructure/2026-12-22-phone-screen-launcher-installed.yml`

## Result: DONE — all three spec items verified in place on tony-dell

This dispatch ran on **tony-omen** while the actual host work belonged to
**tony-dell**. State changed underneath this card between queueing and
execution:

- 11:43 — Tony answered the parent's install-decision request: **"A" =
  apt install scrcpy** (explicitly overriding the no-sudo constraint for
  that one package op).
- 11:44 — sibling dispatch `devin-task-25691222-114440-...` started on
  tony-dell for the parent card (in-flight-dispatch rule: verify, don't
  re-implement — no duplicate work was done).
- 11:46–11:49 — sibling installed scrcpy user-level and ran the governed
  `ansible/playbooks/phone-screen-launcher.yml` apply (ledger rc=0), then
  posted DONE on the parent card.

`sudo apt` needs an interactive password (no NOPASSWD for apt), so the
sibling installed the **identical packaged bits** user-level:
`apt download scrcpy 3.3.4-1` + `dpkg-deb -x` → `~/.local/opt/scrcpy/`
(`scrcpy.bin` + `scrcpy-server` + a `scrcpy` shim exporting
`SCRCPY_SERVER_PATH` — required because the Debian binary hardcodes
`/usr/share/scrcpy/scrcpy-server`). Same approved package version, fully
reversible, no sudo. Documented deviation on the parent card.

## Independent verification (read-only over ssh from tony-omen, ~11:52 +07)

| Check | Result |
|---|---|
| `~/.local/bin/phone-screen` | exists, **0755 tony:tony**, sha256 `b029f900…` = repo payload |
| `~/Desktop/Phone Screen.desktop` | exists, **0755 tony:tony**, sha256 `9f9aadfb…` = repo payload, `gio metadata::trusted=true` |
| `bash -n` wrapper (on host) | clean |
| `desktop-file-validate` (on host) | clean |
| scrcpy resolution | `~/.local/opt/scrcpy/scrcpy --version` → `scrcpy 3.3.4` (shim chain works) |
| no-phone failure path (on host) | `phone-screen` headless → stderr error + **RC=1 in 0.063s**, no hang (phone adb still down: 5555 refused, mDNS empty, 0 devices) |

Wrapper behavior spec is satisfied by the installed payload (byte-identical
to `ansible/files/phone-screen-launcher/phone-screen`): tailnet
`100.92.65.6:5555` first → `adb connect` (timeout-bounded) → mDNS
`_adb-tls-connect`/`_adb._tcp` wireless-debugging discovery (pairing ports
skipped) → existing `adb devices`; first `device`-state serial runs
`scrcpy -s <serial> --window-title "Phone Screen (chaba-phone)"`; failure =
stderr + `notify-send` (timeout 5) + `zenity --error` (timeout 20,
DISPLAY-gated) + `exit 1`.

**Not verified (per spec):** live scrcpy mirror — phone adb is still
unreachable; no consumer proof claimed. First real launch needs phone adb
recovery (phone-watchdog on idc03 may self-heal), then clicking "Phone
Screen" on the tony-dell desktop.

## spec_coverage

```yaml
spec_coverage:
  - item: "If adb+scrcpy present: install user-level wrapper (~/.config or ~/.local/bin) + ~/Desktop 'Phone Screen' launcher"
    status: done
    note: "Installed by sibling dispatch 25691222-114440 on tony-dell 11:47 (governed ansible apply rc=0) after Tony approved scrcpy install; independently verified: ~/.local/bin/phone-screen + ~/Desktop/'Phone Screen'.desktop, 0755 tony:tony, byte-identical to repo payloads, desktop file trusted"
  - item: "Wrapper behavior: prefer 100.92.65.6, adb connect :5555, mDNS/ephemeral wireless-debugging discovery, scrcpy with clear window title, visible feedback + nonzero exit on failure"
    status: done
    note: "Installed wrapper implements all of it (tailnet-first, timeout-bounded adb connect, mDNS tls-connect discovery, --window-title 'Phone Screen (chaba-phone)', notify-send+zenity+stderr, exit 1); scrcpy resolves via ~/.local/opt/scrcpy shim -> scrcpy 3.3.4 verified; live launch unproven only because phone adb is down (spec-acknowledged)"
  - item: "Validate: bash -n, desktop-file-validate, exact paths/modes/owners, no-phone connection failure-path test"
    status: done
    note: "Verified on host by this dispatch: bash -n clean, desktop-file-validate clean, stat 0755 tony:tony exact, sha256 match to payloads, failure-path run rc=1 in 0.063s with clear stderr, no hang"
```

## How to verify / rollback

- On tony-dell: `ls -l ~/.local/bin/phone-screen ~/Desktop/"Phone Screen".desktop ~/.local/opt/scrcpy/`; run `~/.local/bin/phone-screen` — with phone adb down it must exit 1 fast with the error shown above.
- Rollback: `rm ~/.local/bin/phone-screen ~/Desktop/"Phone Screen".desktop` and `rm -rf ~/.local/opt/scrcpy` (or governed `-e phone_screen_enabled=false` apply for the first two).
- Trail: `docs/ssot/jobs/infrastructure/2026-12-22-phone-screen-launcher-installed.yml`.

lessons:
- [phone-remote-screen-icon] `sudo apt` on tony-dell needs an interactive password — no NOPASSWD for apt; unattended dispatches must fall back to `apt download <pkg> + dpkg-deb -x` into ~/.local (identical deb bits, user-level, reversible) or ask Tony to run the sudo command.
- [phone-remote-screen-icon] Debian/Ubuntu scrcpy hardcodes /usr/share/scrcpy/scrcpy-server — a dpkg-deb -x user install needs a shim exporting SCRCPY_SERVER_PATH to the extracted server file, or scrcpy fails to find its server jar.
- [phone-remote-screen-icon] spec-gap-of-spec-gap cards can see the state change mid-flight: parent request answered + sibling dispatch on tony-dell finished the install while this card was queued on tony-omen — check live board comms + host state before assuming the gap is still open; verify-don't-duplicate was the right call.
- [phone-remote-screen-icon] ansible-run.sh on tony-omen fails without ~/.config/secrets/ansible-vault-password (host_vars vault.yml decrypts eagerly) — ANSIBLE_VAULT_PASSWORD_FILE=/dev/null does NOT help; run governed playbooks from a controller that holds the vault file (tony-dell/idc03) or via ssh.
