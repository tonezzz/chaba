# dispatch outcome — checkout-divergence-alarm-wiring (attempt 2)

## What the card asked

Follow-up to OPS-0084 (idc03 served checkout diverged 258 behind / 1936
ahead; board-api ran pre-OPS-2612 code ~2 days): make divergence produce
a board card without human action — schedule the repo-sync probe,
assert running-service code == origin/master, alert on served-checkout
ahead>threshold, verify end-to-end.

## What I found first (spec was partly stale)

The fleet-wide probe **already existed and was already scheduled**:
`ansible-repo-sync-report` on idc02 runs `repo-sync-recover.yml
-e board_notify=true` daily 06:45 +07, probing EVERY declared chaba
checkout (exec/served/readonly/job) — plus `repo-sync-tooling` 06:50 and
`repo-sync-recover-ff` 06:55 cure lanes. The real gaps were three:

1. **Unreachable hosts were invisible.** When a host can't be probed
   (the actual 2026-12-17/18 failure — idc03 `mkdir: No space left on
   device` on `/home/tony/.ansible/tmp`), the run produced no card at
   all. The diverged host was exactly the blind one.
2. **Nothing tied checkout freshness to running services.** No check
   asserted the tree a service executes from tracks origin/master.
3. **served-checkout-watchdog alerted only via board-api /inbox** — an
   ephemeral surface; OPS-0084 proved inbox-only alerting is not enough.

## What changed (commit c54152b2edc on this branch, not pushed)

- `ansible/playbooks/repo-sync-recover.yml` — play 1 records
  `ansible_play_hosts_all`; play 2 derives scope → probed → unprobed and
  board-alerts `UNPROBED` hosts through the existing
  `ansible-repo-sync-recover` card (fingerprint + `when` updated).
  Scope-aware so `--limit` runs can't false-positive.
- `scripts/audit-hosts.py` — new `code_checkouts` probe: per declared
  checkout, remote fetch + HEAD-vs-`origin/master` behind/ahead +
  branch + in-progress markers → deltas (diverged = behind>0 AND
  ahead>0, the OPS-0084 signature; stale/unpushed/missing/unprobed/
  mid-op/wrong-branch). Deltas ride the existing `--cards` →
  `audit-auto-<host>` review-card lane (daily 06:45, tony-dell
  `chaba-system-report`).
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — `code_checkouts`
  declared for all 8 relevant hosts: idc03 gets exec + **served**
  `chaba-tony-dell` (behind_max 50 / ahead_max 50); tony-dell gets exec
  + the readonly mirror its exec units still run from; macbook
  behind_max 200 (offline_ok). idc01 retired / kk-mac / michael-ha have
  no chaba checkout — correctly undeclared.
- `scripts/ops/served-checkout-watchdog.py` — durable kanban card
  `served-checkout-watchdog` alongside /inbox: fingerprint-deduped
  comments, create/reopen via `/card` + `/action do=move`, auto-close
  on recovery (mirrors `backup-freshness-watch.py`).
- `docs/ssot/infrastructure/ssot.jobs.yml` — note corrected: the
  probe was never manual-only; unreachable-host blindness was the gap.
- `docs/ssot/jobs/infrastructure/2026-12-18-checkout-divergence-alarm-wiring.yml`
  — full trail.

No new units/timers were needed — every lane already existed; the work
is detection coverage inside them. Scheduled lanes pick the changes up
via the normal repo-sync/mirror-sync path after merge.

## Verification (all live)

- `audit-hosts.py --host idc03`: **`Code checkout diverged:
  ~/CascadeProjects/chaba-tony-dell (served) 272 behind / 2094 ahead of
  origin/master — running code matches neither side (OPS-0084
  split-brain signature)`** — the still-live incident is now a daily
  audit delta → `audit-auto-idc03` card.
- `served-checkout-watchdog.py` on idc03: card_fp advanced, card
  `served-checkout-watchdog` moved done→review at 14:43 with the
  conditions comment.
- `repo-sync-recover.yml` full run: exit 0, play 2 completes. Unprobed
  mechanics proven two ways: flapping con01 self-ssh + a dead inventory
  host (192.0.2.1) → `unprobed=[deadbox, con01]` in the harness.
- `ansible-playbook --syntax-check` clean; `py_compile` clean.

## Attempt-1 failure fix

Attempt 1 died exit=1 in ~4s (infra-level, no work landed). This run
found and fixed a real jinja bug mid-verification: `set_fact` keys
cannot reference siblings in the same call (`unprobed_hosts` referencing
`probed_hosts` → `'probed_hosts' is undefined`, playbook exit 4) —
split into separate tasks, plus discovered `set_fact` executes **without
ssh** (not a reachability marker) and added scope tracking so `--limit`
can't false-positive.

## Still open (not this card's scope, surfaced for the board)

- **OPS-0084 itself is unresolved** — idc03 served checkout still
  diverged and growing (258/1936 → 272/2094); the alarms now fire
  correctly but someone must run the git-safe-pull rescue on idc03.
- `ansible-repo-sync-report` on idc02 fails rc=4 daily: idc03
  unreachable — `mkdir: No space left on device` on
  `/home/tony/.ansible/tmp` (28 stale ansible-tmp dirs). Clean those and
  the fleet probe sees idc03 again; until then the new UNPROBED alert
  reports the blind spot.
- con01→con01 ssh is flaky from the con01 controller (publickey/timeout
  twice this session); idc02→con01 canonical path unaffected.
- Verification runs wrote per-host report files under a
  `dispatch-wt-…` path on the 5 reachable remote hosts — cleaned up
  (`rm -rf` the stray tree on mn01/idc02/tony-omen/tony-dell/idc03).

## How to verify after merge

1. `python3 scripts/audit-hosts.py --host idc03` → code_checkouts delta
   for the served checkout (live until OPS-0084 resolves).
2. `ansible-playbook ansible/playbooks/repo-sync-recover.yml` on idc02 →
   play 2 reports `unprobed=` for any unreachable host; with
   `-e board_notify=true` it comments on card `ansible-repo-sync-recover`.
3. `python3 scripts/ops/served-checkout-watchdog.py` on idc03 → card
   `served-checkout-watchdog` tracks condition fingerprint.
4. Next 06:45/06:30 runs: `audit-auto-idc03` card note gains the
   diverged-checkout delta; watchdog card stays in review while the
   divergence persists.

lessons:
- ansible `set_fact` runs WITHOUT a live ssh connection — never use it
  as a "host responded" marker; use a fact set only after a real
  module (shell/copy) succeeds.
- `set_fact` keys cannot reference sibling keys defined in the same
  `set_fact` call — split dependent derivations into separate tasks.
- `--limit X` skips `hosts: localhost` plays entirely, but
  `--limit X:localhost` does not — scope-aware detection needs the
  play's own `ansible_play_hosts_all`, not `groups['all']`.
- git fetch on a diverged checkout is safe (touches only remote-tracking
  refs) — it's the right way to get a fresh origin ref for
  behind/ahead without mutating the worktree; guard it with
  GIT_TERMINAL_PROMPT=0 + ssh BatchMode so credential prompts can't hang
  the audit.
