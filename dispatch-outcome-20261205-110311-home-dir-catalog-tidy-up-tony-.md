# Dispatch outcome — home-dir catalog + tidy-up (phase 1)

Card: `home-catalog-ansible-driven-home-tony-in-1fd8bf` (AUD-1787)
Date: 2026-12-05 · Host: mn01 (worktree) · Controller used for live run: tony-dell

## What changed (commit `12685b37f51` on `dispatch/20261205-110311-home-dir-catalog-tidy-up-tony-`, NOT pushed)

- `scripts/ops/home-catalog.py` — read-only per-host collector. For every
  top-level entry in `~`: `{name, type, size_bytes (du -x -B1), mtime,
  file_count (sampled), class_guess}` where class ∈
  declared-data|tool-cache|vcs-checkout|residue|unknown. Also emits a
  depth-2 breakdown for `.cache`/`.config`/`.local`. Parallel
  du/find workers, ~50 s budget, degrades to `file_count=null` rather
  than a late answer. stdlib only.
- `ansible/playbooks/home-catalog.yml` — `hosts: all:!macos:!disabled`
  (the 7 managed hosts), become:false, controller self-detect copied
  from disk-headroom.yml. Stages the script to `/tmp` per host, runs it,
  then delegate_to:localhost writes `reports/home-catalog/latest.json`,
  `<host>-<date>.json`, `digest-<date>.md`, and (with
  `-e board_notify=true`) upserts the `home-dir-catalog` report via
  board-api `/report`.
- `ansible/playbooks/templates/home-catalog-digest.j2` — top-20 +
  residue-class + depth-2 digest markdown.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new weekly job
  `home-catalog` (host idc02, `Sun *-*-* 06:00 Asia/Bangkok`,
  board_notify=true, timeout 30m). Rendered units committed at
  `systemd/generated/idc02/home-catalog.{service,timer}`; also picked up
  pending render drift (`opencode-models-verify*`,
  `ansible-audit-board.service` wrapper fix) so generated/ matches the
  manifest. **Install after merge + repo-sync:**
  `render-jobs.py --host idc02 --ids home-catalog --install`.
- `docs/ssot/jobs/ops/2026-12-05-home-dir-catalog.yml` — job trail with
  verified state, early findings, phase-2 notes, lessons.

## Result / verification

- Live run from tony-dell (`ansible-playbook -i inventory/hosts.yml
  /tmp/hc-tree/ansible/playbooks/home-catalog.yml`): **7/7 hosts ok, 0
  failed, 0 unreachable** — con01 6.7s, idc03 5.5s, macbook 5.0s,
  mn01 15.6s, idc02 31.5s, tony-dell/tony-omen hit the 50s budget
  (largest homes; only tail file_counts unsampled, sizes+depth2
  complete).
- Artifacts pulled back to `reports/home-catalog/` in this worktree
  (gitignored — canonical copies live on the controller).
- `--check --diff --limit mn01` verified: probe still runs, report
  writes are diff-only.
- Digest filed: `POST /report` created ada-cms-pages page
  **`home-dir-catalog`** (ok:true).
- Card comms posted (progress + final).

## Early findings (phase-2 input, full data in latest.json)

- `.cache/nest-worker` is the whale: con01 70.3G, omen 49.1G, dell
  7.1G, idc03 5.2G.
- `.cache/uv` omen 40.2G; `.config/google-chrome` macbook 27.9G /
  dell 18.6G / omen 10.2G; `.config/containers` idc03 84.4G /
  con01 15.9G (podman data — check data-tier rules before touching).
- omen `.venvs` 23G, `model-bench` 33.8G, `var` 24.4G on an 83%-full
  disk — phase-2 needs Tony's classification review per the card.

## How to verify

1. `python3 scripts/ops/home-catalog.py --budget 50` on any host → JSON
   on stdout.
2. On a controller checkout: `cd ansible && ansible-playbook
   playbooks/home-catalog.yml --check --diff --limit <host>`.
3. `reports/home-catalog/latest.json` on the controller after a real
   run; report page `home-dir-catalog` in ada-cms-pages.
4. `python3 scripts/render-jobs.py --check` → OK.

## Phase 2 (follow-up card, per spec)

Auto-safe tidy playbook (`--check --diff` default,
`-e home_tidy_apply=true`): `.npm.disk.tmp`, wt-salvage >30d,
browser/tool caches. Decision-needed list is on the card + job SSOT.
NEVER touch declared data tiers per docs/kb/host-hygiene-rules.md.

lessons:
- gather_facts:false leaves ansible_remote_tmp undefined — stage remote scripts to a fixed /tmp path instead.
- du exits 1 on permission-denied subdirs but still prints the total — parse stdout, don't gate on rc.
- Task-level vars shadowing a play var name (run_date) recurses — pass only NEW names via task vars.
- mn01 (75G home) catalogs in ~18s; tony-omen/dell saturate the 50s budget — expected, sizes+depth2 still complete.
