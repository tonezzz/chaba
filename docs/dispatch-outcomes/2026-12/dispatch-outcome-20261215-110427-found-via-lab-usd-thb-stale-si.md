# Dispatch outcome — repo-sync-recover WIP-rescue reverts tracked lab data CSVs

Card: repo-sync-recover-wip-rescue-reverts-tra-d05a83 (OPS-2329)
Branch: dispatch/20261215-110427-found-via-lab-usd-thb-stale-si
Commit: 7f1a2daf321

## What changed

Implemented the card's recommended **option A** in
`ansible/playbooks/repo-sync-recover.yml`:

- New play var `repo_sync_rescue_excludes` (default
  `["experiments/**/data/**"]`), passed to the wip-behind rescue commit
  as `git add -u -- . ":(exclude)<path>"...`. Excluded producer outputs
  stay dirty in the worktree through `checkout master` and the pull
  (git-safe-pull's autostash carries them), so `checkout master` can no
  longer revert them to the last committed snapshot.
- Pre-staged files under the exclude paths are unstaged first
  (`git reset -q -- <paths>`) so the index cannot smuggle them into the
  rescue commit. Empty exclude list falls back to plain `git add -u`.
- Guard (card's "worth a guard" ask): after the rescue commit, any
  committed paths matching `^experiments/(.*/)?data/` are collected into
  `rescue_data_paths` in the per-host report JSON, surfaced in the
  board-api notify comment, and added to the notify `when` clause — a
  narrowed/missed exclude list is now visible instead of silent.
- Trail doc: `docs/ssot/jobs/infrastructure/2026-12-15-repo-sync-recover-rescue-excludes-data.yml`

## Verification

- `ansible-playbook --syntax-check playbooks/repo-sync-recover.yml` — clean.
- Scratch-repo simulation of the exact rescue block: a pre-staged data
  CSV + unstaged code file produced a rescue commit containing only the
  code file; `git checkout master` left the data append dirty in place.
  With excludes emptied the data file WAS committed and
  `rescue_data_paths=["experiments/.../usd_thb.csv"]` appeared in the
  result JSON — guard verified in both directions.
- Live proof lands on the next full recover (Sun 07:00) or any
  `-e recover=true` run on a wip-behind host: rescue branches should
  contain no `experiments/**/data/**` paths and live CSVs stay dirty.

## Gotchas hit (also in the jobs doc)

- Inside ansible `shell: |` blocks, bash array-length expansion
  (`${#arr[@]}`) contains a brace+hash sequence ansible's jinja scanner
  reads as an unclosed `{#` comment → "unbalanced jinja2 block or
  quotes". This is likely what killed the earlier attempts' syntax if
  they used it. Workaround used: `[ -n "${arr[*]:-}" ]` emptiness tests.
- Apostrophes in shell comments (`can't`, `ansible's`) break the same
  arg splitter — comments kept apostrophe-free.
- `:(exclude)` pathspecs work without `:(glob)` magic;
  `experiments/**/data/**` verified against `git ls-files`.

## Notes for review

- Sibling card `lab-job-output-csvs-vs-repo-sync-recover` (same durable
  fix, different recommended option) was dispatched in parallel on
  tony-omen at 11:04 — flagged on this card's comms; review should
  dedupe. This change is additive and coexists with untracking.
- Prior attempts failed on infra (exit=1 after ~3s, provider
  rate-limit signature), not on the approach — this attempt completed
  the implementation end-to-end.

lessons:
- ansible `shell: |` blocks: never use bash `${#arr[@]}` (brace+hash reads as jinja comment) or apostrophes in comments — both fail "unbalanced jinja2 block or quotes" at syntax-check; use `[*]:-` tests and apostrophe-free comments.
- `git add -u -- . ":(exclude)path/**"` + `git reset -q -- <paths>` cleanly keeps producer-owned dirty files out of rescue commits while preserving tracking.
- Repo-sync-recover rescue wipes are detectable after the fact via `rescue_data_paths` in reports/ansible-benchmark/repo-sync-recover/*.yml and the board notify line.
