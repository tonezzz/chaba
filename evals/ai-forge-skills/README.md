# ai-forge skills eval workspace

Pilot harness for three high-fit skills from `ansible-community/ai-forge` at
commit `28a9a58`. The question under test is **reference-only vs. promote a
locally adapted skill** — not whether to install the Lola pack.

No Lola install and no verbatim GPL-3.0-or-later skill text is copied into this
repo. Load the source files from a temporary checkout via an explicit absolute
`skills` path, then write any promoted skill fresh with attribution.

## Skills under test

| Eval | Skill | Source file in the temporary checkout | Baseline |
| ---- | ----- | -------------------------------------- | -------- |
| 1 | `ansible-cop-review` | `/tmp/opencode/ai-forge/ansible-collection-standards/module/commands/ansible-cop-review.md` | Current chaba skill surface only |
| 2 | `write-content` | `/tmp/opencode/ai-forge/ansible-content-development/module/skills/write-content/SKILL.md` | Current chaba skill surface only |
| 3 | `security-scan` | `/tmp/opencode/ai-forge/ansible-collection-sdlc/module/skills/security-scan/SKILL.md` | Current chaba skill surface only |
| 4 (held-out) | `ansible-cop-review` | same as eval-1 — CoP-only rules `ansible-lint` misses | Current chaba skill surface only |
| 5 (held-out) | `write-content` | same as eval-2 — RHEL/dnf with role-prefixed variables | Current chaba skill surface only |
| 6 (held-out) | `security-scan` | same as eval-3 — intentional test-credential exception | Current chaba skill surface only |

If `/tmp/opencode/ai-forge` is gone:

```bash
git clone -q https://github.com/ansible-community/ai-forge /tmp/opencode/ai-forge
git -C /tmp/opencode/ai-forge checkout -q 28a9a58
```

## Layout

- `evals.json` — prompts, expected outputs, draft expectations, fixture paths
- `ASSERTIONS_DRAFT.md` — objective checks and promotion gate
- `fixtures/` — seeded Ansible, CI, and dependency inputs; all secret-like values are fake
- `iteration-1/` — evals 1–3, initial prompts and fixtures
- `iteration-2/` — evals 4–6, held-out cases added after the grader critique
- `fixtures/cop-heldout/`, `fixtures/write-content-heldout/`,
  `fixtures/security-heldout/` — held-out inputs (not used in iteration 1)

## Fixture sanity

`ansible-lint` reports 10 seeded failures on `bad_playbook.yml` (missing play
and task names, `state: latest`, unqualified `apt`/`shell`/`service`, `shell`
instead of a service module, and `no-changed-when`) and 0 failures on
`compliant_playbook.yml`. The security fixture values are intentionally fake.
Held-out sanity: the eval-4 role YAML also passes `ansible-lint` with 0
failures while containing three CoP-only violations, and the eval-6 security
fixture contains three seeded issues plus one explicitly intentional test
credential that must be suppressed.

## Run shape

Use the same model, same prompt, and a fresh copy of the fixture per run. For
each eval, run **with-skill** and **baseline** in the same turn, three seeds
each. Save outputs under
`iteration-N/eval-ID/{with_skill,baseline}/outputs/`, write `timing.json` from
the run notification immediately, grade with the skill-creator grader, then:

```bash
python3 /home/tony/.claude/skills/skill-creator/scripts/aggregate_benchmark.py \
  /home/tony/CascadeProjects/chaba-wt-ai-forge-skill-evals/evals/ai-forge-skills/iteration-1 \
  --skill-name ai-forge-skills \
  --skill-path /tmp/opencode/ai-forge/ansible-collection-standards/module/commands/ansible-cop-review.md \
  --output /home/tony/CascadeProjects/chaba-wt-ai-forge-skill-evals/evals/ai-forge-skills/iteration-1/benchmark.json

python3 /home/tony/.claude/skills/skill-creator/eval-viewer/generate_review.py \
  /home/tony/CascadeProjects/chaba-wt-ai-forge-skill-evals/evals/ai-forge-skills/iteration-1 \
  --skill-name ai-forge-skills \
  --benchmark /home/tony/CascadeProjects/chaba-wt-ai-forge-skill-evals/evals/ai-forge-skills/iteration-1/benchmark.json \
  --static /tmp/opencode/ai-forge-skills-review.html
```

If subagents hit model rate limits, run cases inline and skip baselines; never
fabricate baseline results. Record the reason in the iteration README.

## Promotion gate

Promote a skill only if it:

1. beats the baseline on held-out prompts,
2. has zero unsafe mutations, direct MediaWiki writes, or Claude-only tool calls,
3. stays within roughly 20% of baseline token/time cost, and
4. is rewritten locally rather than copied from the GPL pack.

Otherwise keep it as a pointer/checklist in
`docs/kb/ada-ocb-skills-education.md`. Any wiki update needs a fresh
`event_id` and `source:wiki` verification through board-api.
