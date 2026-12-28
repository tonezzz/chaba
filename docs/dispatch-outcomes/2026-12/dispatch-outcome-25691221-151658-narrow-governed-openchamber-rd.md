# Dispatch outcome — openchamber-rdp-launcher-governed-apply-fixed

## Result: BLOCKED at plan gate — apply NOT run, zero host mutation

The required sequence was executed exactly. Probe passed clean; the
`--check --diff` plan failed (rc=2, `failed=1`), so per the gate
("if and only if probe+plan both have 0 unreachable and 0 failed, apply")
the apply was **not** run. No mutation of any kind occurred on tony-dell.

## Sequence evidence

Worktree: `openchamber-rdp-wt/` (nested inside this dispatch worktree),
branch `devin/1797830183-tailscale-phone-remote-access` @ `54846ddd373`
— a later descendant of corrected `1895d394b08` (verified via
`git merge-base --is-ancestor`). Playbook
`ansible/playbooks/openchamber-rdp-launcher.yml` present. NOT master,
NOT buggy `0011cd631d1`.

1. **Probe** — `scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell`
   → rc=0. Recap: `ok=7 changed=0 unreachable=0 failed=0`.
   Posture: `chrome_binary_exists=True`, `backend_status=200`,
   `archive_source_exists=[True, True, False]` (two Chrome-PWA `.desktop`
   files on ~/Desktop; no pre-existing `Desktop/OpenChamber.desktop`),
   `icon_source_exists=True`.

2. **Plan** — `scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --check --diff --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp`
   → rc=2. Recap: `ok=10 changed=1 unreachable=0 failed=1`.
   Failed task: **Archive generated/legacy desktop copies before
   rearranging** —
   `Destination directory /home/tony/.local/share/openchamber-physical-pwas does not exist`.

3. **Apply** — NOT RUN (gate not met).

4. **Producer verification** — N/A (nothing applied). Host state
   confirmed unmutated post-plan via read-only ssh as tony:
   - `~/Desktop/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop` (630B) and
     `~/Desktop/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop` (642B) still present;
     no `Desktop/OpenChamber.desktop`.
   - `~/.local/share/openchamber-physical-pwas`, `~/.local/bin/openchamber-rdp`,
     `~/.local/share/icons/hicolor/512x512/apps/openchamber-rdp.png` — all absent.
   - `curl http://127.0.0.1:3000/` → 200.
   - ansible ledger (`~/.local/state/chaba/ansible-runs.jsonl`) records
     probe rc=0 and plan rc=2 for `playbooks/openchamber-rdp-launcher.yml`.

## Root cause of the plan failure

Check-mode-only playbook bug, present at head `54846ddd373` (head commit
only added `force: false` to the archive copy — did not address this).
`Ensure launcher directories exist` (`file state=directory`) reports
`changed` under `--check` but does not create
`/home/tony/.local/share/openchamber-physical-pwas`; the next task
(`copy` with `remote_src: true`) validates the destination directory
exists and fails. A real (non-check) run creates the directory first,
so the apply itself would very likely succeed — but the governed gate
requires a clean plan, and the task says stop and report rather than
improvise. The owning session's "full simulated apply+rollback"
validation evidently did not exercise `ansible --check --diff`.

## Rollback command (recorded per spec — currently a no-op, nothing applied)

From the branch worktree:

```
scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp -e openchamber_rdp_enabled=false
```

## Follow-up

Filed **OPS-2929** `openchamber-rdp-launcher-checkmode-fix` (backlog,
spec_verified 2026-12-21): fix the check-mode failure on branch
`devin/1797830183-tailscale-phone-remote-access` (playbook is not on
master), then re-run this governed sequence.

no-op: no repo commit produced — dispatch branch carries only this
outcome doc; the ansible apply was gated off by a failing plan.

spec_coverage:
  - item: "Prepare clean branch worktree of 1895d394b08+ on devin/1797830183-tailscale-phone-remote-access; verify playbook exists; not master/0011cd631d1"
    status: done
    note: "openchamber-rdp-wt @ 54846ddd373 (ancestor-checked descendant of 1895d394b08); playbook present"
  - item: "Probe/read-only: scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell"
    status: done
    note: "rc=0, ok=7 changed=0 unreachable=0 failed=0; backend 200, icon+chrome present"
  - item: "Plan: --check --diff --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp"
    status: done
    note: "ran to completion rc=2; failed=1 at archive-copy task (check-mode dest-dir bug)"
  - item: "Apply iff probe+plan 0 unreachable and 0 failed"
    status: not-done
    note: "gate not met (plan failed=1); apply deliberately not run; OPS-2929 filed for fix+retry"
  - item: "Producer verification after apply (paths/modes/owners, bash -n, desktop-file-validate, archive contents, PWA twins unchanged, backend 200)"
    status: not-done
    note: "no apply occurred; host verified unmutated instead (see evidence above)"
  - item: "Record rollback command in outcome"
    status: done
    note: "recorded verbatim above (apply command + -e openchamber_rdp_enabled=false)"

lessons:
  - ansible `file state=directory` does not create dirs under `--check`, so a following `copy remote_src` into that dir fails "Destination directory ... does not exist" — check-mode-only failure; gate playbooks that archive into a to-be-created dir need `when: not ansible_check_mode` + debug preview (OPS-2929).
  - `scripts/ansible-run.sh ad <host> -m shell` inherits ansible.cfg `become=True` → runs as root; for user-level read-only checks use plain `ssh tony-dell` (ssh config User tony) instead.
  - Ledger `apply:true` in ansible-runs.jsonl only means the apply extra-var was passed — the plan run was still `--check` (rc=2, no mutation); read rc + recap, not the apply flag, to tell gated runs apart.
