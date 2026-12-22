# Dispatch outcome — phone-screen-scrcpy-system-wide-tony-dell

Date: 2026-12-22 · Runner: idc02 (worktree dispatch/20261222-133319) · Card: `phone-screen-scrcpy-system-wide-tony-dell`

## Result: DONE — system scrcpy verified end-to-end on tony-dell; user-level duplicate removed

Timeline per card comms: this dispatch was queued at 12:56, but **Tony installed the package himself at ~13:15 +07** (`sudo apt update && sudo apt install -y scrcpy`) and **consumer-proved the Phone Screen icon at ~13:25** (Android homescreen visible). By the time this session ran, the install existed — so the work became: (1) read-only probe of unattended ansible become (spec step 1), (2) full host-side verification of the landed state, (3) governed removal of the temporary `~/.local/opt/scrcpy` workaround copy.

## 1. Become probe — unattended ansible become on tony-dell WORKS

- Controller: idc02, ansible-core 2.21.6, repo `ansible/ansible.cfg` (`become=true`, `become_method=sudo`).
- Mechanism: `tony-dell` ∈ `sudo_rs` group → `ansible_become_exe=sudo.ws` (real GNU sudo beside sudo-rs, OPS-1597); become password from vaulted `host_vars/tony-dell/vault.yml` decrypted via `~/.config/secrets/ansible-vault-password` (present on idc02). No secrets printed.
- Proof: `scripts/ansible-run.sh playbooks/become-smoke.yml --limit tony-dell` → `ok=2 changed=0 failed=0`, `id -u` = 0.
- Bonus: `ansible ad tony-dell -m apt -a 'name=scrcpy state=present'` (card_id set) → `SUCCESS changed=false cache_updated=false` — the governed ansible apt path is healthy and idempotent; exactly one package, no dist-upgrade.

## 2. Verification (all on tony-dell, read-only until cleanup)

| Check | Result |
|---|---|
| `dpkg -l scrcpy` | `ii scrcpy 3.3.4-1 amd64` |
| `/usr/bin/scrcpy` | root:root 0755, 219512 B; `command -v scrcpy` → `/usr/bin/scrcpy` |
| version | `scrcpy 3.3.4` |
| server jar | `/usr/share/scrcpy/scrcpy-server` 90980 B root:root, md5 `9153cfe8…683af` — **identical** to the deleted user-level copy |
| wrapper | `~/.local/bin/phone-screen` md5 `024190b1…` == repo payload; `bash -n` clean |
| desktop | `~/Desktop/Phone Screen.desktop` md5 `92add698…` == payload; `Exec=~/.local/bin/phone-screen`; unchanged |
| wrapper resolution | exec-stubbed run (pre- and post-cleanup): resolves `/usr/bin/scrcpy`, selects `100.92.65.6:5555` |
| live adb path | phone connected (`device` state); headless `scrcpy --no-audio --no-control` pushed `/usr/share/scrcpy/scrcpy-server` to the HONOR NAA-LX2 and server reported Android 15 — system package fully self-contained (renderer error was headless-SDL-only; real launches proven by Tony's 13:25 sighting) |
| no-phone failure path | proven in dispatch 25691222-114440 (rc=1 <0.5s + notify-send/zenity); wrapper byte-identical since; phone currently reachable so state not re-induced — prior proof stands |

## 3. Cleanup — governed, narrow, reversible

- Pre-check: only host reference to `~/.local/opt/scrcpy` was the wrapper's dormant fallback branch → safe.
- `scripts/ansible-run.sh ad tony-dell -m file -a 'path=/home/tony/.local/opt/scrcpy state=absent' --check` → CHANGED; then real run → CHANGED. Ledgered with `card_id=phone-screen-scrcpy-system-wide-tony-dell` + `scrcpy_cleanup_apply=true` (auto board comment).
- Removed exactly the 3 workaround files (shim, `scrcpy.bin`, `scrcpy-server`); `~/.local/opt/` left as an empty dir. `~/.local/bin/phone-screen` and `~/Desktop/Phone Screen.desktop` kept per spec — md5s re-verified unchanged post-cleanup.

## Rollback

- `sudo apt remove scrcpy` on tony-dell removes the system package (not required). Icon then fails visibly via wrapper's scrcpy check unless user-level copy is restored.
- Restore recipe for the user-level copy: documented in `dispatch-outcome-25691222-114440-*.md` (apt download + dpkg-deb -x + SCRCPY_SERVER_PATH shim).
- Full record: `docs/ssot/jobs/infrastructure/2026-12-22-scrcpy-system-wide-tony-dell.yml`.

## spec_coverage

```yaml
spec_coverage:
  - item: "Probe read-only whether Ansible become works unattended on tony-dell using vault/inventory configuration (never print secrets)"
    status: done
    note: "become-smoke.yml --limit tony-dell from idc02 -> uid 0, ok=2 failed=0; sudo.ws + vault path, no secrets exposed"
  - item: "if yes use ansible-first/idempotent apt install for exactly package scrcpy, no dist-upgrade, no other packages/services/firewall/edge/xrdp/phone mutations"
    status: partial
    note: "moot in part — Tony ran sudo apt install himself at ~13:15 before this dispatch; verified state instead. The governed ansible apt path WAS exercised read-only-equivalent: 'apt name=scrcpy state=present' -> changed=false, proving idempotence; zero other mutations made by this dispatch"
  - item: "Verify dpkg -l scrcpy, /usr/bin/scrcpy or PATH resolution, version, wrapper resolution order, bash -n ~/.local/bin/phone-screen, desktop launcher unchanged, and no-phone failure path or live adb path as available"
    status: done
    note: "all checks in verification table; live adb path proven headless (server pushed + device info); no-phone path carried from prior dispatch proof (file byte-identical)"
  - item: "After system install verifies, remove only the temporary user-level duplicate files created by the prior workaround under ~/.local/opt/scrcpy if safe; keep ~/.local/bin/phone-screen and ~/Desktop/Phone Screen.desktop"
    status: done
    note: "governed ansible file state=absent removed ~/.local/opt/scrcpy (3 workaround files only); wrapper+desktop kept, md5-verified unchanged"
  - item: "If unattended become is unavailable, stop and report exactly what credential/interactive step is needed"
    status: done
    note: "not triggered — become works unattended (proven); no credential step needed"
  - item: "Record rollback: apt remove scrcpy ... user-level temporary copy can be restored only if needed"
    status: done
    note: "Rollback section above + job SSOT docs/ssot/jobs/infrastructure/2026-12-22-scrcpy-system-wide-tony-dell.yml"
  - item: "Use card_id phone-screen-scrcpy-system-wide-tony-dell for any governed apply"
    status: done
    note: "cleanup ad-hoc carried -e card_id=... -e scrcpy_cleanup_apply=true; ansible-run.sh ledgered it (JSONL + gated board comment)"
```

lessons:
- [phone-screen-scrcpy-system-wide-tony-dell] Unattended ansible become on tony-dell works from ANY repo controller (idc02 verified): sudo_rs group -> ansible_become_exe=sudo.ws + vaulted ansible_become_password via ~/.config/secrets/ansible-vault-password; ansible-core >=2.20 floor met by pip 2.21.6.
- [phone-screen-scrcpy-system-wide-tony-dell] Debian/Ubuntu scrcpy deb does NOT ship the server jar — a real `apt install` fetches scrcpy-server-v$VERSION into root-owned /usr/share/scrcpy/scrcpy-server at install time (13:14 timestamp = apt run); only `dpkg-deb -x` user extracts need the SCRCPY_SERVER_PATH shim.
- [phone-screen-scrcpy-system-wide-tony-dell] Headless live scrcpy proof without a window: `SDL_VIDEODRIVER=dummy scrcpy --no-audio --no-control` still pushes the server jar and gets device info from the phone — renderer fails on dummy driver but the adb+server path (the part that proves the install) is fully exercised. `--no-video --no-audio --no-control` together is refused ("nothing to do").
- [phone-screen-scrcpy-system-wide-tony-dell] To prove which binary a wrapper resolves without launching it: sed the `exec` line in a /tmp copy to echo instead — the wrapper's own `device X -> $scrcpy_bin` stderr line then shows the resolution end-to-end.
