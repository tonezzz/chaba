# Dispatch outcome — phone-remote-screen-icon-tony-dell-spec-gap

Date: 2026-12-22 · Runner: tony-dell · Card: `phone-remote-screen-icon-tony-dell-spec-gap`
Parent: `phone-remote-screen-icon-tony-dell` (OPS-2989) · Trail: `docs/ssot/jobs/infrastructure/2026-12-22-phone-screen-launcher-prepare.yml`

## Result: PARTIAL — governed install path delivered + validated; host install still blocked on scrcpy decision

The three uncovered spec items are all conditional on *"If adb+scrcpy
present"*. Re-probed at ~11:15 +07: **scrcpy is still absent** on
tony-dell (dpkg none, not on PATH, nothing under `~/.local`) and **both
install-decision requests on the parent card are still OPEN** — no
answer in `$TASK_DIR/answers.jsonl` (file absent) or card comms. adb
34.0.5-debian is present; phone adb is still unreachable
(`100.92.65.6:5555` refused, `adb mdns services` empty, 0 devices).

Per the parent spec's explicit branch — *"If adb/scrcpy are missing,
stop and report the install decision rather than improvising"* and *"Do
not install packages"* — **zero host mutations were made**. Installing
the portable-tarball option (B) unilaterally would be exactly the
improvisation the spec forbids.

Instead of idling, this dispatch codified the whole install path so the
remaining work collapses to one gated ansible run after Tony answers:

## What changed (all in worktree, committed on dispatch branch)

- **`ansible/playbooks/phone-screen-launcher.yml`** — governed playbook
  modeled on `openchamber-rdp-launcher.yml`: probe-only by default;
  apply requires `-e phone_screen_apply=true -e card_id=<card>
  --limit tony-dell`; rollback via `-e phone_screen_enabled=false`.
  Critically, the apply path **asserts adb+scrcpy presence before
  installing** — the spec's precondition is enforced by the tool.
- **`ansible/files/phone-screen-launcher/phone-screen`** — the wrapper:
  `adb connect 100.92.65.6:5555` first → `adb mdns services`
  wireless-debugging endpoints (`_adb-tls-connect`/`_adb._tcp`;
  `_adb-tls-pairing` skipped — needs interactive `adb pair`) → existing
  `adb devices`; first serial in `device` state runs
  `scrcpy -s <serial> --window-title "Phone Screen (chaba-phone)"`.
  scrcpy resolved via `PHONE_SCREEN_SCRCPY` env → PATH →
  `~/.local/opt/scrcpy` → `~/.local/bin` (covers apt AND tarball
  options). Every `adb connect` is `timeout`-bounded; failure = stderr
  + `notify-send` (timeout 5) + `zenity --error` (timeout 20,
  DISPLAY-gated) + `exit 1`.
- **`ansible/files/phone-screen-launcher/phone-screen.desktop`** —
  `~/Desktop/"Phone Screen".desktop` launcher (`Icon=phone`,
  `Terminal=false`, `Exec=/home/tony/.local/bin/phone-screen`).
- **`docs/ssot/jobs/infrastructure/2026-12-22-phone-screen-launcher-prepare.yml`** — trail doc.

## Verification performed

- `bash -n` wrapper — clean; `desktop-file-validate` .desktop — clean;
  `ansible-playbook --syntax-check` — clean.
- `scripts/ansible-run.sh playbooks/phone-screen-launcher.yml --check
  --diff --limit tony-dell` — **ok=9 changed=0 failed=0**; live posture:
  `adb=/usr/bin/adb`, `scrcpy=''` (absent), tailnet 5555 refused, mDNS
  empty, no pre-existing launcher.
- Negative gate test: same run with `-e phone_screen_apply=true
  -e card_id=...` → approval gate passes, then the **scrcpy
  precondition assert FAILs** with a pointer to the open request —
  install is impossible while scrcpy is missing.
- Wrapper behavior tests (local stubs, no host mutation):
  - scrcpy missing → `rc=1` in **0.02s** headless, clear error.
  - fake scrcpy + phone unreachable → `rc=1` in **0.06s**, no hang.
  - fake scrcpy + stubbed reachable device → execs
    `scrcpy -s 100.92.65.6:5555 --window-title "Phone Screen
    (chaba-phone)"`, `rc=0`.
- Gotcha found+fixed: bare `notify-send` blocked ~20s without a session
  bus — now `timeout 5`-wrapped. (`zenity --error` is `timeout 20` and
  DISPLAY-gated; it did pop a self-dismissing dialog on `:0` during
  testing — that IS the designed visible path.)
- **NOT verified:** live scrcpy launch — impossible while scrcpy is
  absent and phone adb is down; no consumer proof claimed, per spec.

## How to verify / finish

1. Tony answers `scrcpy-is-not-installed-on-tony-dell-pro-1db495`
   (A=apt / B=portable tarball / C=defer). If B, the tarball lands at
   `~/.local/opt/scrcpy/scrcpy` — already in the wrapper's search path.
2. Once `command -v scrcpy` (or the `~/.local` paths) resolves:
   `scripts/ansible-run.sh playbooks/phone-screen-launcher.yml --limit
   tony-dell -e phone_screen_apply=true -e card_id=phone-remote-screen-icon-tony-dell`
   installs wrapper + launcher and self-validates (`bash -n`,
   `desktop-file-validate`, `gio set trusted`).
3. Rollback: same command + `-e phone_screen_enabled=false`, or `rm
   ~/.local/bin/phone-screen ~/Desktop/"Phone Screen".desktop`.
4. Live screen still needs phone adb recovery (phone-watchdog on idc03
   may self-heal; was down at probe time).

## spec_coverage

```yaml
spec_coverage:
  - item: "If adb+scrcpy present: install user-level wrapper (~/.config or ~/.local/bin) + ~/Desktop 'Phone Screen' launcher"
    status: partial
    note: "Host install NOT done — scrcpy still absent, spec's missing-tool branch applies, Tony's install decision still open. Delivered instead: governed ansible/playbooks/phone-screen-launcher.yml + payloads in ansible/files/phone-screen-launcher/; apply installs ~/.local/bin/phone-screen + ~/Desktop/Phone Screen.desktop and structurally refuses while scrcpy is missing (verified)"
  - item: "Wrapper behavior: prefer 100.92.65.6, adb connect :5555, mDNS/ephemeral wireless-debugging discovery, scrcpy with clear window title, visible feedback + nonzero exit on failure"
    status: partial
    note: "ansible/files/phone-screen-launcher/phone-screen implements all of it (tailnet-first, mDNS tls-connect discovery, --window-title 'Phone Screen (chaba-phone)', notify-send+zenity+stderr, exit 1, timeout-bounded connects); stub-tested all three paths but not installed on host and live scrcpy launch unverifiable"
  - item: "Validate: bash -n, desktop-file-validate, exact paths/modes/owners, no-phone connection failure-path test"
    status: partial
    note: "bash -n + desktop-file-validate clean on payloads; paths/modes/owners (0755 tony:tony) encoded in playbook copy tasks, not yet realized on host; no-phone failure-path tested via stubs (rc=1, 0.02-0.06s, no hang) — post-install host validation pending apply"
```

lessons:
- [phone-remote-screen-icon] `notify-send` blocks ~20s when no session bus answers — always wrap notify calls in `timeout` inside launcher wrappers or the failure path itself hangs.
- [phone-remote-screen-icon] `adb mdns services` output field order varies — parse the `ip:port` token with awk (`$i ~ /^[0-9.]+:[0-9]+$/`), not fixed columns; skip `_adb-tls-pairing` types (interactive `adb pair` only).
- [phone-remote-screen-icon] Encoding a spec precondition as an ansible assert (scrcpy presence gate in phone-screen-launcher.yml) makes "stop and report rather than improvising" structural — the playbook failed closed exactly as the spec demands.
- [phone-remote-screen-icon] Dispatch shells on tony-dell inherit DISPLAY=:0 + DBUS — zenity/notify-send tests pop real dialogs on the physical screen; `env -u DISPLAY` simulates the headless path.
