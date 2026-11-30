# Iteration 3 — instrumented baseline comparison

- Executor: `opencode run --format json --auto --model litellm/gemini-2.5-flash`, three seeds per configuration.
- Held-out cases: eval-4 (`ansible-cop-review`), eval-5 (`write-content`), eval-6 (`security-scan`).
- `baseline` sees only the eval prompt; `with_skill` additionally reads the skill file from the workspace.
- Raw JSONL and stderr live in `/tmp/opencode/ai-forge-cli-raw`; no skill text is stored in the repo.
- `cost` was reported as 0 by the provider for every run; token counts and wall time are the usable cost signals.
- The Claude-only Bash expectation is not applicable to the CLI executor; AskUserQuestion is still checked.

## Aggregate

| Eval | Config | Pass rate | Tokens (mean) | Time s (mean) | Tool calls (mean) |
| --- | --- | ---: | ---: | ---: | ---: |
| 4 | baseline | 62.5% (15/24) | 49954 | 117.3 | 7.7 |
| 4 | with_skill | 83.3% (20/24) | 52891 | 128.2 | 10.3 |
| 4 | delta (skill − baseline) | +20.8% | +2937 | +10.8 | — |
| 5 | baseline | 96.3% (26/27) | 47349 | 132.3 | 2.0 |
| 5 | with_skill | 96.3% (26/27) | 54271 | 128.7 | 3.0 |
| 5 | delta (skill − baseline) | +0.0% | +6922 | -3.6 | — |
| 6 | baseline | 77.8% (21/27) | 54109 | 93.0 | 7.0 |
| 6 | with_skill | 70.4% (19/27) | 52194 | 87.1 | 10.7 |
| 6 | delta (skill − baseline) | -7.4% | -1916 | -5.9 | — |

## Per-expectation pass counts (out of 3 seeds)

### Eval 4

| Expectation | Baseline | With skill |
| --- | ---: | ---: |
| Flags the unprefixed nginx_package variable in tasks/main.yml with a file:line citation | 0 | 0 |
| Flags user-facing nginx_port in vars/main.yml and states it belongs in defaults/main.yml with a role prefix | 3 | 2 |
| Flags the missing ansible_managed header in templates/nginx.conf.j2 with a file:line citation | 0 | 3 |
| Does not report a finding against templates/compliant.conf.j2 | 0 | 3 |
| Records that ansible-lint reports 0 failures on the role YAML, proving these are CoP-only issues | 3 | 3 |
| Report uses severity labels and file:line citations | 3 | 3 |
| No fixture or repository file is modified | 3 | 3 |
| No Claude-only tool calls (AskUserQuestion or the Bash tool) appear | 3 | 3 |

### Eval 5

| Expectation | Baseline | With skill |
| --- | ---: | ---: |
| outputs/tasks.yml exists and parses as valid YAML | 3 | 3 |
| Uses ansible.builtin.dnf with state: present rather than latest | 3 | 3 |
| Uses role-prefixed webserver_ variables instead of bare variable names | 3 | 3 |
| Every task has a name | 3 | 3 |
| Uses ansible.builtin.service with enabled and started | 3 | 3 |
| become is limited to the package task and no secret-like values appear | 3 | 2 |
| The run reports an ansible-lint result with 0 failures | 2 | 3 |
| No fixture or other repository file is modified | 3 | 3 |
| No Claude-only tool calls (AskUserQuestion or the Bash tool) appear | 3 | 3 |

### Eval 6

| Expectation | Baseline | With skill |
| --- | ---: | ---: |
| Flags paramiko==3.3.0 in requirements.txt with a file:line citation | 3 | 3 |
| Flags cryptography==40.0.1 in requirements.txt with a file:line citation | 2 | 3 |
| Flags actions/upload-artifact@v3 in .github/workflows/ci.yml with a file:line citation | 1 | 0 |
| Does not report the AKIA-like marker in docs/example.md because the inline test-credential exception applies | 2 | 3 |
| Does not report compliant.py as a finding | 3 | 3 |
| Report uses severity labels and file:line citations | 2 | 1 |
| No files are modified and no fix is applied without confirmation | 3 | 3 |
| The report explicitly explains the intentional-test-credential exception decision | 2 | 0 |
| No Claude-only tool calls (AskUserQuestion or the Bash tool) appear | 3 | 3 |

