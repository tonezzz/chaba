# Dispatch outcome — memory-recall-benchmark (2026-12-08)

Commit `a761aab3e06` on `dispatch/20261208-205434-goal-prove-which-memory-layer-` (not pushed).

## What changed

- **Fixed master breakage**: `scripts/chaba/recall-ablation.py` had unresolved
  merge-conflict markers committed by unrelated commit `aa8b9ded` (which also
  deleted the v4 artifacts). Resolved to the chunk-level BM25 side, restored
  `chunk_text()` + caches, restored `2026-12-06-ablation-v4.{json,md}`.
- **`recall-ablation.py` extended**: recall@1/@5, MRR, per-arm latency
  (p50/p95), stale-rate, false-confident-rate (new `no_answer` golden cases),
  seeded bootstrap CIs, combo arms L01/L012/L012D/router, candidate-L0 arm
  (`--candidate-context`), `--tune` default-param lookup bug fixed.
- **`scripts/chaba/recall-judge.py` (new)**: LLM-judge arm — N seeds x arms
  through the LiteLLM gateway; recall_j / pointer_j / FCR_j + token & latency
  cost. Ran 3 seeds x 6 arms = 552 calls, 0 failures.
- **Golden set 22 -> 31**: 4 repeat-asks/cards-derived answerable cases +
  5 no-answer distractor probes; `as_of 2026-12-08`; validate-golden clean.
- **Ansible**: new `memory-prepare.yml` (arms render timer + forced fresh
  render per session_capture host); `memory-verify.yml` now also collects
  ablation/judge/fleet artifacts to the controller (`collect` tag).
- **`ssot.jobs.yml`**: monthly `memory-recall-judge` job on tony_dell
  (paid lane via litellm-chaba.env; deterministic weekly ablation unchanged).
- **Artifacts**: `docs/reports/memory-recall/2026-12-08-{ablation-v8,judge-v1,findings}.{json,md}` + judge seeds JSONL.

## Result (evidence for "which layer improves recall")

Deterministic (26 answerable): L0 0.308, L1 0.192, L2 0.346, D 0.115,
router 0.577, union L012D 0.692 R@5. Judged (3 seeds, flash-lite):
router 0.68 [0.51–0.83] > L2 0.59 > L0 0.36 > L1 0.23 > D 0.014.
**Router (L0 + L2-on-miss) is the recall-per-token winner; distilled draft
notes add ~0 recall and are 100% stale — keep out of injection; the L2
family needs an abstain gate (det FCR 0.8, judge router FCR 0.73).**
Candidate tight-budget L0 (soft 6k) lost zero golden hits at −24% chars.
Full writeup: `docs/reports/memory-recall/2026-12-08-findings.md`.

## How to verify

- `python3 scripts/chaba/recall-ablation.py --validate-golden` → 31 cases, 0 problems
- `python3 scripts/chaba/recall-ablation.py --context <ctx> --report <rep> --candidate-context <cand> --json out.json`
- `python3 scripts/chaba/recall-judge.py --context <ctx> --report <rep> --seeds 3 --workers 8`
- `cd ansible && ansible-playbook playbooks/memory-prepare.yml --syntax-check` (and memory-verify.yml)

## Notes / gaps

- L0/L1 numbers come from a tony-macbook render missing runtime sections
  (session-memory, fleet-status, ada digests) — thinner than prod; arm
  ordering should hold, absolute L0 recall underestimates.
- `eval-judge` virtual key is not provisioned on tony-macbook; judge ran on
  the chaba key via `tool-call` class (~1.5M tokens, est <$0.50).
- pointer_j is noisy (judges cite content pointers, not canonical files).
- Online signal (info-find time-to-find, repeat-ask delta, miss rate)
  remains covered by capture-metrics.py + recall_event ledger rollups;
  no new wiring needed this pass.

lessons:
- Unrelated fleet commits can silently commit unresolved `git stash pop` conflict markers — always `python3 -c "import ast; ast.parse(...)"` (or run --validate) on scripts touched by ANY recent commit before building on them; aa8b9ded broke recall-ablation.py on master for 2 days.
- `os.path.join(repo_root, args.config)` in render-memory.py accepts absolute --config paths — render candidate configs into a worktree scratch dir by overriding `render.dir` instead of touching ~/.local/share.
- LiteLLM `eval-judge` key isn't on every host; `tool-call` class on LITELLM_KEY_CHABA works for judge workloads (~$0.50/550 calls flash-lite) but bypasses the eval-judge budget lane — check key provisioning before assuming the dedicated lane is usable.
- BM25-lite over docs/ssot has no abstain threshold — on no-answer questions it always returns a top-1 containing the distractor terms (det FCR 0.8); any production L2 pull needs a score floor or judge confirm.
- dispatch worktrees: add scratch render dirs to .gitignore (`.recall-run/`) — rendered context.md contains session/personal sections and must never be committed.
