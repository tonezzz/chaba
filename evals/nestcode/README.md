# NestCode eval corpus (OPS-3547, feeds OPS-3522)

`extract_corpus.py` pairs kanban card specs / dispatch prompts with the net
merged diff of each `dispatch/*` task on `origin/master`.

## Regenerate

```bash
python3 evals/nestcode/extract_corpus.py            # writes corpus/pairs-<date>.jsonl
python3 evals/nestcode/extract_corpus.py --stats-only
```

Corpus output is gitignored (hundreds of MB, fully regenerable).

## Record schema (JSONL)

`task_key, prompt, card_id, ref, title, column, spec, brief, action_result,
base_sha, head_sha, merge_shas, n_merges, files, n_files, diff, diff_bytes,
truncated`

- `prompt` = card `spec` when card-matched, else the dispatch task's
  `prompt.txt` from `~/.local/share/devin-dispatch/tasks/` (host-local,
  best-effort — unmatched records on other hosts may lack it).
- `diff` = `git diff base..head` net of ALL merges for the task
  (first merge's first parent → last merge's second parent).
- `truncated` = diff exceeded `--max-diff-bytes` (default 200 KB).
- `dispatch-outcome-*.md` files are excluded from `files` (process noise).

## Eval harness (OPS-3566)

`run_eval.py` runs the two-stage pipeline per record: stage-1 model emits
`{pseudocode, tests[]}` JSON, stage-2 model emits implementation + tests,
verified by real toolchain runs (`pytest` for `--lang python`,
`cargo test` for `--lang rust`) in `scratch/` (gitignored).

```bash
python3 evals/nestcode/run_eval.py --limit 20 \
    --stage1-model qwen3:0.6b --stage2-model qwen3:14b --lang python
```

Verified live 2026-12-28 (llama3.2:1b→3b smoke): end-to-end works;
pytest executes generated tests. Results land in
`results-<lang>-<ts>.jsonl` (gitignored).

**Corpus-fit caveat**: dispatch prompts are dominated by ops/infra tasks
("check timer status", "update SSOT"), not self-contained programming
problems — stage-2 produces plausible code but tests often can't verify
meaningfully. For a coding-shaped eval subset, filter records whose diff
adds substantive `.py`/`.rs` code, or pair with a spec-quality filter.
Also: zero `.rs`-touching records in v1 corpus — `--lang rust` currently
selects nothing; rust eval needs either a different corpus source or
python→rust translation tasks.

## Known biases (v1)

- Survivorship: only merged dispatches appear → `column` is `done` for every
  card-matched record. Failed/abandoned dispatches left no merge and are
  invisible; hard/adversarial splits need another source (e.g. spec-gap
  remainder chains, compile-fix-heavy ports).
- ~75% of tasks have no card link (spawned from focus-inbox/requests or
  pre-kanban era); those rely on local `prompt.txt` — coverage varies by host.
- Card `spec`/`column` reflect CURRENT card state, not state at dispatch time.

First run (2026-12-28): 1028 pairs, 260 card-matched, 409 with prompt/spec,
153 MB JSONL, ~200 s.
