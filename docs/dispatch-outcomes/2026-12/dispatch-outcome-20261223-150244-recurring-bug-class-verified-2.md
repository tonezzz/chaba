# Dispatch outcome — ci-guard-reject-bash-array-length-expans-3ee253

## What changed

Added a cheap static gate for the recurring `${#` bug class (bash
array-length expansion `${#arr[@]}` reads as a jinja2 `{#` comment opener
inside any ansible-templated surface and kills the task loader — the
repo-sync-recover ~1d outage).

- `scripts/ops/check-ansible-jinja-literals.py` (new): greps for the
  literal `${#` over the jinja-exposed surface — `ansible/**/*.{yml,yaml,j2}`,
  `scripts/**/*.j2`, and repo files referenced as `src:` of ansible
  `template:` tasks (anchors `{{ playbook_dir }}`, `{{ repo_root }}`,
  `{{ controller_repo }}` resolved). `copy:`/`script:` deploy verbatim so
  `scripts/**/*.sh` are exempt — `${#arr[@]}` is legal bash there and
  flagging it would hit ~60 legit uses. Escape hatch: `ansible-jinja-ok`
  line marker.
- Wired into `.husky/pre-commit` + `.githooks/pre-commit` (`--staged`
  mode, opt-out `CHABA_PRECOMMIT_JINJA=0` / `--no-verify`) and CI:
  `.github/workflows/ansible-lint.yml` + `repo-lint.yml` (full scan).
- `tests/ops/test_check_ansible_jinja_literals.py`: 8 tests — hit
  detection, ok-marker, scope rules, template-src resolution, repo-clean.

## Live violations found and fixed (the bug was still present)

- `ansible/playbooks/repo-sync-recover.yml`: three `${#DATA_PAT[@]}`
  sites → `${_EXCL[*]:-}` emptiness tests + `"${_EXCL[@]}"`. Note the
  resurrected `DATA_PAT` array was never defined in the current script —
  the `rescue_data_paths`/`rescue_excluded_dirty` report fields would have
  silently never fired even if jinja hadn't broken. `_EXCL` is the live
  exclude list (from `repo_sync_rescue_excludes`).
- `ansible/playbooks/host-login-screen.yml`: `${#displays[@]}` inside a
  `copy: content:` daemon script → `[ -z "${displays[*]:-}" ]`.

## Result / verify

- `python3 scripts/ops/check-ansible-jinja-literals.py` → rc=0 (clean tree)
- Negative test: staged a temp playbook containing `${#` → rc=1 with the
  `[*]:-` fix pointer; removed after.
- `python3 -m unittest tests.ops.test_check_ansible_jinja_literals` → 8/8 OK
- `python3 -m py_compile` on the checker → OK; both edited playbooks
  `yaml.safe_load` clean.
- Commits on `dispatch/20261223-150244-recurring-bug-class-verified-2`:
  `8dc0fbe1523` (gate + fixes + tests), `427953729fa` (SSOT trail
  `docs/ssot/jobs/infrastructure/2026-12-23-ansible-jinja-literal-guard.yml`).
  Not pushed (dispatch rails).

## Spec coverage

spec_coverage:
  - item: "cheap static check — grep over ansible/**/*.yml + scripts/**/*.sh deployed-via-ansible for literal '${#'"
    status: done
    note: >-
      Option (a) implemented. Scope is the true jinja-exposed surface:
      ansible/**/*.{yml,yaml,j2} + scripts/**/*.j2 + repo files rendered
      via ansible `template:` src. scripts/**/*.sh deployed via
      copy:/script: are verbatim (no jinja) — `${#arr[@]}` is legal bash
      there; flagging them would be ~60 false positives, so they are
      exempt by design (documented in the script docstring + trail yml).
  - item: "pre-commit/CI enforcement with pointer to '[*]:-'/'[*]+' pattern"
    status: done
    note: >-
      .husky/pre-commit + .githooks/pre-commit run --staged mode;
      ansible-lint.yml + repo-lint.yml workflows run the full scan.
      Failure message prints the '[ -n "${arr[*]:-}" ]' /
      '${arr[*]+...}' fix pointer.
  - item: "repo-sync-recover.yml and existing playbooks pass clean"
    status: done
    note: >-
      Both live '${#' violations fixed (repo-sync-recover.yml,
      host-login-screen.yml); full-repo scan rc=0; RepoCleanTests pins it.

lessons:
  - Merge-resurrected `${#DATA_PAT[@]}` referenced an array that no longer
    existed — the jinja break masked a second latent bug (undefined var,
    silently-dead report fields). When fixing templating bugs, check the
    surrounding script still defines what it references.
  - `copy: content:` task args are jinja-templated exactly like `shell:` —
    the '${#' trap applies to embedded file content too, not just shell
    blocks.
  - scripts/**/*.sh deployed via ansible copy:/script: are verbatim —
    '${#arr[@]}' is safe bash there; only template:-rendered files and
    *.j2 pass through jinja2.
  - ansible-lint and pytest are not installed on mn01 dispatch hosts —
    the pre-commit gates warn-and-skip here; CI (ubuntu-latest) is the
    enforcing lane for ansible-lint.
