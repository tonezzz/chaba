# dispatch outcome — tony-omen-checkout-tangle-3-stacked-auto-4a1156

## What was found

The 2026-12-02 audit snapshot was already stale at dispatch time. On tony-omen:

- `chaba-repo-sync.service` is **green** — hourly pulls succeeding (last SUCCESS 2026-12-04 20:00 +07, "pull phase took ~52s — board lock held"). The "32 commits behind / autostash pop conflict" state had self-resolved; the current 28-behind is just board-commit cadence between hourly pulls.
- The staged `telemetry-ha-push.py` + `ai-hub-extension/*` files and the `MM` lesson-qc yml were **already landed upstream** — worktree is byte-identical to `origin/master` for every contested path (ai-hub commits through 17:33 same day).
- Only **2 retained autostashes** remained (stash@{0} 2026-12-04 11:00, stash@{1} 2026-12-02 18:00), both fully superseded by upstream (intermediate ai-hub snapshot + regenerated lesson-qc report deltas). Archived as tags `archive/omen-autostash-20261204-11` / `archive/omen-autostash-20261202-18`, then dropped.
- Local ` M ssot.jobs.yml` + untracked `cli-summaries-prune.py`/generated units are **byte-identical to pushed branch `feat/devin-cli-summaries-prune`** (3ed0063cc8d, not yet merged). Left in place — it's the live install (timer armed Sun 06:00, script compiles, first run pruned ~186MB); safe-pull's untracked-collision resolution absorbs it on merge.
- `yolo-*` units: already in `expected_absent` via commit 91a8e9a6a4b (YOLO retirement). The open YOLO gesture-control backlog cards are future-rebuild ideas updated *after* retirement — not stale.
- `gev-workspace*`/`gh-radar*` unit files **do exist** on omen now — the audit's "no unit files" was stale. Real issue was declaration semantics.
- `xdg-desktop-portal{,-gtk}`/`xfce4-notifyd` failed state cleared via `reset-failed` (dbus-activated, will respawn on demand).

## What changed (commit d6abdfb1b40 on dispatch branch, not pushed)

- `docs/ssot/infrastructure/ssot.audit.hosts.yml` (tony-omen `expected_services`):
  - `gh-radar.service` and `gev-workspace-guard.service` (both declaration sites): `type: service` → `type: oneshot` — they are `Type=oneshot` units fired by timers; audit-hosts.py probes unit-file existence for oneshots but demanded active state for `type: service` (the AUD-1652 semantics mismatch).
  - `gev-workspace.service`: added "Currently disabled" note — guard-managed cast source, disabled is the normal greeter state.
  - `gev-workspace-guard.timer`: left expected-active; note now records the disabled state and points at card `timer-alert-tony-omen-gev-workspace-guard` (MED-1641) — the enable/disable decision is Tony's, the delta is the intended signal.
- `docs/ssot/jobs/infrastructure/2026-12-04-omen-checkout-tangle-untangle.yml` — full findings/trail doc.

## Result / how to verify

- `ssh tony-omen 'cd ~/CascadeProjects/chaba && git stash list'` — no `autostash` entries at top; tags `archive/omen-autostash-*` exist.
- `ssh tony-omen 'systemctl --user status chaba-repo-sync.service'` — Result=success hourly.
- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.audit.hosts.yml'))"` — OK.
- Next `audit-hosts.py --host tony-omen` run should no longer delta gh-radar.service / gev-workspace-guard.service / gev-workspace.service; gev-workspace-guard.timer delta persists by design until MED-1641 is decided.

## Open follow-ups (flagged on card comms)

- Merge `feat/devin-cli-summaries-prune` → master (dispatch branch owner).
- `gev-workspace-guard.timer` enable decision — card `timer-alert-tony-omen-gev-workspace-guard`.
- omen failed units `chaba-pytest-suite.service` (1/3027) and `opencode-models-sync.service` already have timer-alert cards — out of scope.

lessons:
- Audit "expected-but-absent" findings decay fast on live hosts — always re-verify unit files + repo-sync state on the host before treating a census snapshot as current; this card's tangle had already self-healed.
- `type: oneshot` in ssot.audit.hosts.yml is the correct declaration for timer-fired oneshots — `type: service` demands active state and false-flags every between-fires audit (AUD-1652).
- Retained autostashes are a resurrection reservoir — verify supersession against origin/master, archive-tag, then drop rather than leaving them for the next conflicting pop.
- Uncommitted work identical to a pushed dispatch branch is safe to leave on an exec checkout — safe-pull's untracked-collision resolution absorbs it at merge; deleting the live install would break the already-armed timer.
