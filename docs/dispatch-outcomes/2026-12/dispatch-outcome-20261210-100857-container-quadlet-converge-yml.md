# Dispatch outcome — conformance-quadlet-converge-basename-co-7eb544

## What changed

Fixed the basename-collision risk in `container-quadlet-converge.yml`
(fileglob `stacks/<host>` depth<=2 flattening to
`~/.config/containers/systemd/<basename>`):

- **Deleted flat duplicates** (kept `<svc>/` dirs canonical per OPS-2071):
  - `stacks/idc03/chaba-postgres.container`
  - `stacks/idc03/chaba-redis.container`
- Merged the comment-only diff (loopback-5433 / tailnet-5432 notes) into
  `stacks/idc03/chaba-postgres/chaba-postgres.container` so no info was lost.
- **Playbook guard** (`ansible/playbooks/container-quadlet-converge.yml`):
  the spec-only-dir filter is now a `set_fact` (`quadlet_deploy_files`)
  and a new assert fails the play if two deployable files share a
  basename — future flat+dir duplicates can no longer race silently.
- **Audit coverage** (`scripts/ops/quadlet-catalog-audit.py`): new
  `basename_collisions()` repo-internal check replicating the playbook's
  find/filter/flatten logic (reads `quadlet_spec_only_dirs` from the
  playbook YAML when PyYAML is available); collisions are reported as
  `COLLISION`/`#` lines, included in `--json` output, persisted in the
  state file, and wired into the deduped board-api inbox signature
  (`BASENAME-COLLISION set changed`).

## Verification

- `python3 -m py_compile` on the audit script: OK.
- `yaml.safe_load` on the playbook: OK; `ansible-playbook --syntax-check`: OK.
- Replicated the find+filter+basename pipeline in a localhost test
  playbook: `deploy=20 uniq=20`, assert passes on the cleaned tree.
- Negative test: planted `stacks/idc03/tmpdup.container` +
  `stacks/idc03/tmpdup/tmpdup.container` → assert fails with
  "collision detected"; temp files removed afterwards.
- `basename_collisions()` returns `[]` on this worktree and correctly
  flags a synthetic flat+dir pair while excluding spec-only dirs.
- Enumerated all `*.container/*.network/*.volume` under every
  `stacks/<host>` (depth<=2): the only collisions fleet-wide were the two
  idc03 pairs now deleted.

## How to verify after merge

- `git show --stat` — 2 flat files deleted, 3 files modified.
- `python3 scripts/ops/quadlet-catalog-audit.py --json` on idc03 →
  `__repo_collisions__.COLLISION == []`.
- Next converge run is a no-op content-wise (canonical postgres gained
  only the two comment lines that the flat copy already had; live quadlet
  content unchanged modulo comments).

## Notes / risks

- No deploy performed; converge semantics unchanged (copy + daemon-reload
  on change, no restarts).
- Audit `REPO` points at the served checkout
  (`~/CascadeProjects/chaba-tony-dell`); the new check picks up the fix
  once this branch merges and the mirror syncs.

lessons:
- stacks/<host>/ mixes flat *.container files and <svc>/ dirs; always enumerate real quadlet files per host (depth<=2) when auditing converge playbooks — basename flattening makes flat+dir pairs collide silently.
- Ansible `find` + `rejectattr` + `map('basename')|unique|length` is a cheap in-playbook collision guard; verified pass/fail with a localhost test playbook (no fleet SSH needed).
- quadlet-catalog-audit.py resolves canonicals by basename too — flat files were winning `resolve()` over the <svc>/ dir copies; deleting flats also fixes audit canonical selection.
