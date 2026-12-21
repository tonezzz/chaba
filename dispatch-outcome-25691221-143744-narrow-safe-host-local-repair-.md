# Dispatch outcome — openchamber-desktop-icon-safe-repair (attempt 2)

Card: `openchamber-desktop-icon-safe-repair` (OPS-2921)
Host: **tony-dell** (user `tony`, GNOME desktop)
Mode: host-local repair verification — no repo/SSOT edits, no sudo, no firewall/edge changes.

## Headline

The repair is **complete and verified on tony-dell** — but it was landed by the
**concurrent attempt-1 session** (`devin-task-25691221-143454-…`, PID 149687),
which merge-sweep had declared dead at 14:36 and which kept running to finish at
~14:41. This attempt-2 session (`…143744-…`) started at 14:37, detected the
live sibling mid-flight, and deliberately made **no duplicate mutations**. It
independently re-verified the end state (all evidence below) and confirms the
spec'd outcome holds.

## What was actually repaired (attempt-1, verified by me)

The three filenames in the spec (`open-chamber.desktop`,
`openchamber-2.desktop`, `openchamber.desktop`) **do not exist anywhere on the
host** (confirmed by OPS-2920's read-only sweep and re-checked here). Per the
spec's "use the actual paths discovered by OPS-2920" clause, the repair was
applied to the four real launchers — the two Chrome-PWA "OpenChamber" entries
× (Desktop + `~/.local/share/applications` twin):

- `chrome-hbblfifohofgngfbjbiimbbcimepbdcb-Default.desktop` (was → `http://localhost:3000/`)
- `chrome-podbmjelmhhoobihgnhbcjnjoiicfonj-Default.desktop` (was → `https://ada-ocb.surf-thailand.com/`)

Applied (attempt-1 log + my verification):
- Timestamped backup of all 4 files →
  `/home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/`
  (`Desktop/` + `applications/` subdirs, pre-edit copies confirmed intact).
- Every `Exec=` line normalized to exactly `Exec=xdg-open http://127.0.0.1:3000`
  — 8 lines total (main + `Appearance-Settings` action per file). `diff` vs
  backup confirms ONLY Exec lines changed; Name/Icon/StartupWMClass/Actions
  untouched.
- `chmod 0755` + `gio set metadata::trusted true` on all 4.
- `systemctl --user start openchamber.service` → rc=0 (already active; idempotent).

## Verification evidence (this session, ~14:45 +07)

- `systemctl --user is-active openchamber.service` → **active**
- `systemctl --user is-enabled openchamber.service` → **enabled**
- `curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/` → **200**
- All 4 files: mode **755**, owner **tony:tony**, `metadata::trusted: true`
  (verified via `stat` + `gio info` on each).
- Final Exec lines: `Exec=xdg-open http://127.0.0.1:3000` on all 8 Exec entries.
- Backup path: `/home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/`
  (4 files, verified present with original `--app-id=` Exec lines).
- Attempt-1 outcome doc: `dispatch-outcome-25691221-143454-narrow-safe-host-local-repair-.md`
  in worktree `dispatch-wt-25691221-143454-…`; its `no-op:` comm posted 14:41.

## Caveats for the durable fix (sibling session owns this)

- Both desktop icons now behave identically: `xdg-open http://127.0.0.1:3000`
  opens the **default browser**, not a dedicated PWA app window — the
  `--app-id=` mechanism and the `Appearance-Settings` action's settings URL
  are bypassed. Functional, but a UX change vs. the original PWAs.
- The **duplicate identical "OpenChamber" icons remain** (same name + same icon
  image, per OPS-2920). Dedupe/rename is a product decision for the durable
  Ansible/repo fix — not done here.
- These are Chrome-managed PWA files; Chrome may regenerate them on PWA
  update/reinstall, reverting the edit. Durable codification should account
  for that.
- Rollback: `cp -a /home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/Desktop/* ~/Desktop/` and same for `applications/` → `~/.local/share/applications/`; `gio set <file> metadata::trusted true` again if needed; `systemctl --user stop openchamber.service` only if the start caused problems (it did not — service was already active).

## spec_coverage

- item: "Timestamped backup all three files before editing (open-chamber/openchamber-2/openchamber.desktop); use OPS-2920 actual paths; absent → state and continue"
  status: done
  note: "3 named files absent host-wide (stated); attempt-1 backed up the 4 real OPS-2920 files to /home/tony/var/chaba/openchamber-desktop-icon-backup-25691221-144117/ before editing — verified intact."
- item: "Normalize each file's Exec= line exactly to Exec=xdg-open http://127.0.0.1:3000; keep other lines unchanged"
  status: done
  note: "Applied to the 4 real launchers (8 Exec lines incl. Appearance-Settings action); diff vs backup shows only Exec lines changed."
- item: "chmod 0755 all files; gio set metadata::trusted true for each"
  status: done
  note: "All 4 files now 755 tony:tony with metadata::trusted: true (stat + gio info verified this session)."
- item: "systemctl --user start openchamber.service"
  status: done
  note: "rc=0; service already active+enabled (verified: is-active=active, is-enabled=enabled)."
- item: "Verify + report: is-active, is-enabled, curl :3000, modes/ownership/trusted/Exec, backup path"
  status: done
  note: "All evidence captured above; curl http://127.0.0.1:3000/ → HTTP 200."
- item: "If service start fails, capture journalctl and stop"
  status: done
  note: "Not triggered — start succeeded; service was already active."
- item: "End with comm beginning 'no-op:'; include commands/results, no secrets"
  status: done
  note: "no-op comm posted by attempt-1 at 14:41; final comm posted by this session."

lessons:
- merge-sweep's "no longer active" check can false-positive on a still-running devin-dispatch session — before re-doing a host-local repair, check `ps aux | grep devin-dispatch/tasks/<id>` and the sibling task's run log; a "dead" attempt may be mid-mutation.
- Two dispatch attempts for the same card can overlap when the first is wrongly swept; read the sibling's `$TASK_DIR/run.1.log` tail before touching shared host state.
- Chrome PWA `.desktop` files live as twins in `~/Desktop` AND `~/.local/share/applications/` — repairing only one leaves the other stale (OPS-2920 lesson, reconfirmed).
- `gio info` grep for `trusted` is unreliable mid-flight if another session is mutating; re-check after a beat before concluding a file is untrusted.
