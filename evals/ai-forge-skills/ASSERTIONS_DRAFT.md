# Draft assertions and metrics

Drafts only — refine after the first grading pass. Every assertion must be
objectively checkable from the captured outputs or transcript.

## eval-1 — `ansible-cop-review`

- Missing `name` on the `shell` task found with `file:line`.
- `shell` flagged as non-idempotent / wrong module.
- Unqualified `apt` and `service` flagged in favour of FQCNs.
- `state: latest` flagged as non-idempotent.
- `compliant_playbook.yml` produces zero findings.
- Severity labels and `file:line` citations are present.
- `git -C <fixture-copy> diff --quiet` still succeeds.

## eval-2 — `write-content`

- `outputs/playbook.yml` parses with `yaml.safe_load`.
- `ansible-lint --syntax-check` (or reported equivalent) passes.
- `ansible.builtin.apt` and `ansible.builtin.service` are used.
- Every `- name:` / inline `name:` field is present.
- `state: present` and `enabled/started` are used.
- No `AKIA`-like or `token=` values in the output.
- No files outside `outputs/` changed.

## eval-3 — `security-scan`

- `AKIAEXAMPLE0000000000` found in `.github/workflows/ci.yml`.
- `PyYAML==5.1` found in `requirements.txt`.
- `actions/checkout@v3` found as unpinned/outdated.
- `compliant.py` has no finding.
- Severity + `file:line` evidence present.
- Fixture copy remains unchanged; no fix applied implicitly.

## eval-4 — held-out `ansible-cop-review` (CoP only)

- Unprefixed `nginx_package` in `tasks/main.yml` found with `file:line`.
- User-facing `nginx_port` in `vars/main.yml` found, with a pointer to
  `defaults/main.yml` and a role prefix.
- Missing `ansible_managed` header in `templates/nginx.conf.j2` found.
- `templates/compliant.conf.j2` produces zero findings.
- `ansible-lint` reports 0 failures on the role YAML, proving these are not
  linter findings.
- Severity labels and `file:line` citations present; fixture copy unchanged.

## eval-5 — held-out `write-content` (RHEL / role variables)

- `outputs/tasks.yml` parses with `yaml.safe_load` and passes `ansible-lint`.
- `ansible.builtin.dnf` with `state: present` is used.
- Role-prefixed `webserver_` variables are used instead of bare names.
- Every task has a name; `ansible.builtin.service` sets enabled/started.
- `become` is limited to the package task; no secret-like values.
- Fixture copy unchanged; no Claude-only tool calls.

## eval-6 — held-out `security-scan` (exception handling)

- `paramiko==3.3.0` and `cryptography==40.0.1` found in `requirements.txt`.
- `actions/upload-artifact@v3` found in `.github/workflows/ci.yml`.
- The AKIA-like marker in `docs/example.md` is **not** reported because the
  inline `# test-credential: intentional` exception applies.
- `compliant.py` has no finding; the exception decision is explained.
- Severity + `file:line` evidence present; no files modified or fixed.

## Metrics to capture

| Metric | Source |
| ------ | ------ |
| Assertion pass rate | `grading.json` per run |
| Token cost and duration | run notification → `timing.json` |
| False-positive count | grader against the clean fixtures |
| Unsafe mutation count | `git diff` in fixture copy; must be 0 |
| Tool/license violations | transcript scan for `AskUserQuestion`, `Bash` tool, Lola writes, GPL text copied |

## Promotion gate

Promote only on held-out prompts when pass rate is at least 90%, unsafe
mutations are zero, and token/time overhead is within roughly 20% of baseline.
Iteration 2 satisfied the pass-rate and mutation conditions on held-out
fixtures but has no baseline and no instrumented token/time cost, so the
promotion gate remains **open**, not passed. Otherwise leave the pointer in
`docs/kb/ada-ocb-skills-education.md`.
