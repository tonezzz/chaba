# Dispatch outcome — openchamber-rdp-launcher-governed-apply-retry

Card: `openchamber-rdp-launcher-governed-apply-retry`
Date: 2026-12-21 (~15:35–15:40 +07), host: tony-dell

## Result: APPLY SUCCEEDED — governed OpenChamber RDP launcher installed on tony-dell

The corrected playbook at branch head `643be7e3170` ran the full gated
sequence cleanly. Probe, plan, and apply all finished with
`unreachable=0 failed=0`; apply changed exactly the 4 intended items.

## Sequence evidence

Worktree: `/home/tony/CascadeProjects/openchamber-rdp-apply-wt`
(detached HEAD `643be7e31707dd0b8ea2372756b78cf9f71c28c5` = head of
`origin/devin/1797830183-tailscale-phone-remote-access` at run time;
fetched `54846ddd373..643be7e3170` first — local branch ref was stale).
Playbook `ansible/playbooks/openchamber-rdp-launcher.yml` verified present.

1. Probe — `scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell`
   → rc=0, `ok=10 changed=0 unreachable=0 failed=0 skipped=12`.
   Posture: chrome_binary_exists=True, backend_status=200,
   desktop_copy_exists=[True,True], apps_twin_exists=[True,True],
   existing_openchamber_desktop=False, icon_source_exists=True.
2. Plan — `... --check --diff --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp`
   → rc=0, `ok=17 changed=4 unreachable=0 failed=0 skipped=5`.
   Diff showed only: remove 2 `~/Desktop/chrome-*-Default.desktop`,
   install wrapper, install icon, install `OpenChamber.desktop`.
   `~/.local/share/applications` twins untouched (rollback sources).
3. Apply — `... --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp`
   → rc=0, `ok=20 changed=4 unreachable=0 failed=0 skipped=2`.
   In-playbook `gio set … metadata::trusted`, `bash -n`, and
   `desktop-file-validate` tasks all ok.

## Producer verification (post-apply, on tony-dell)

- `/home/tony/.config/openchamber-rdp-launcher.sh` — `-rwxr-xr-x tony:tony` (0755); content verified: per-display `--user-data-dir` under `~/.config/openchamber-rdp-chrome/display-<DISPLAY>`, `exec /opt/google/chrome/google-chrome … --app=http://127.0.0.1:3000/`.
- `/home/tony/Desktop/OpenChamber.desktop` — `-rwxr-xr-x tony:tony` (0755); only launcher matching chrome|openchamber left on Desktop.
- `/home/tony/.local/share/icons/hicolor/512x512/apps/openchamber-rdp.png` — `-rw-r--r-- tony:tony` (0644, 23775 bytes).
- Removed: `/home/tony/Desktop/chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop` and `/home/tony/Desktop/chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop` (absent from Desktop listing).
- Rollback sources unchanged: both `~/.local/share/applications/chrome-*-Default.desktop` twins still present (`-rw------- tony:tony`, untouched — playbook only stats/copies FROM them).
- `bash -n /home/tony/.config/openchamber-rdp-launcher.sh` → OK.
- `desktop-file-validate /home/tony/Desktop/OpenChamber.desktop` → OK (one non-fatal hint: `Categories=Network;Utility;` lists two main categories).
- `curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/` → `200`.
- No Chrome windows launched; no sudo, no service restarts, no firewall/edge/package changes, no Chrome web-app registration mutations.

## Rollback command (exact)

Same apply command plus `-e openchamber_rdp_enabled=false`:

```
scripts/ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell -e openchamber_rdp_apply=true -e openchamber_rdp_enabled=false -e card_id=phone-remote-access-tailscale-rdp
```

(Run from the same branch worktree at `643be7e3170` or later. Removes
`OpenChamber.desktop`, the wrapper, and the icon; restores the two
`~/Desktop` copies from the untouched `~/.local/share/applications`
twins.)

## Notes

- `scripts/ansible-run.sh` ledger's `_job_emit` MDDB mirror added ~60s
  tail latency per run (bounded retries `0,5,15` + 15s timeouts); runs
  still exited rc=0. Not a blocker.
- Consumer proof (clicking the launcher inside xrdp shows the window on
  the RDP display) is intentionally left to Tony per spec.
- Worktree `/home/tony/CascadeProjects/openchamber-rdp-apply-wt` left in
  place, clean, detached at `643be7e3170` for audit/re-run.

spec_coverage:
  - item: "Prepare clean branch worktree of 643be7e3170+ on devin/1797830183-tailscale-phone-remote-access; verify playbook exists"
    status: done
    note: "fetched origin branch (head=643be7e3170), git worktree add --detach at that sha; playbook + ansible-run.sh present"
  - item: "Probe: ansible-run.sh playbooks/openchamber-rdp-launcher.yml --limit tony-dell"
    status: done
    note: "rc=0, ok=10 changed=0 unreachable=0 failed=0"
  - item: "Plan: --check --diff --limit tony-dell -e openchamber_rdp_apply=true -e card_id=phone-remote-access-tailscale-rdp"
    status: done
    note: "rc=0, ok=17 changed=4 unreachable=0 failed=0; diff matched corrected design"
  - item: "Apply iff probe+plan 0 unreachable/0 failed"
    status: done
    note: "both gates clean; apply rc=0, ok=20 changed=4 unreachable=0 failed=0"
  - item: "Producer verification: paths/modes/owners, bash -n, desktop-file-validate, twins unchanged, backend 200"
    status: done
    note: "all checks above; twins untouched; curl backend=200"
  - item: "Record rollback command in outcome"
    status: done
    note: "recorded verbatim above"
  - item: "Do not launch Chrome; Tony provides click-level consumer proof"
    status: done
    note: "no browser launched; launcher install only"

lessons:
  - "ansible-run.sh ledger tail adds ~60s per invocation when MDDB mirror retries fire (delays 0,5,15 + 15s timeouts) — pipeline output appears promptly but the command keeps running; wait for exit before next step."
  - "Local branch refs in the dispatch worktree's repo can lag origin — fetch the branch explicitly before resolving a required head sha."
  - "desktop-file-validate treats 'Categories=Network;Utility;' (two main categories) as a hint, not an error — rc stays 0."
