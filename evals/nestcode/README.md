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

## Coding-shaped subset (BEN-3570)

`subset_coding.py` carves the ops-heavy v1 corpus down to records where
ONE code file dominates the diff (>=30 added lines, untruncated) and
emits `corpus/subset-coding-<date>.jsonl` — `prompt` is the text after
the dispatch `Task:` marker, plus `target_file`/`lang_hint`/
`reference_diff` (that file's section only). First run: 67 records
(59 python). `run_eval.py --corpus <subset.jsonl>` consumes it directly;
`lang_hint` selects the verifier and `target_file` is injected as a
stage-2 hint.

```bash
python3 evals/nestcode/subset_coding.py
python3 evals/nestcode/run_eval.py \
    --corpus evals/nestcode/corpus/subset-coding-20261228.jsonl \
    --limit 25 --stage1-model qwen3:0.6b --stage2-model llama3.2:3b \
    --lang python --ollama http://tony-omen:11434
```

**Capacity note (2026-12-29)**: shared ollama queues are the bottleneck —
tony-omen returns "server busy" under production lane load, idc03's
llama3.2:3b host is at load ~20 (mddb embed fallback). run_eval retries
429/5xx/timeouts with backoff; sweeps are multi-hour background jobs,
not interactive runs.

## LiteLLM backend (OPS-3605)

`--backend litellm` routes both stages through the fleet LiteLLM proxy
(`$NESTCODE_LITELLM`, default `http://100.102.134.91:4000`) using
OpenAI-compatible `/v1/chat/completions`. Auth resolves like the devnest
lanes: `LITELLM_KEY*` env first, then `~/.config/secrets/litellm-keys.env`
(BENCH/CHABA preferred) / `litellm-chaba.env`. Model args take proxy
aliases (e.g. `gemini-3.5-flash-lite-free`, `or-free-nemotron-35`,
`cf-gpt-oss-120b`), not ollama tags.

```bash
python3 evals/nestcode/run_eval.py --backend litellm \
    --corpus evals/nestcode/corpus/subset-coding-20261228.jsonl \
    --limit 25 --stage1-model gemini-3.5-flash-lite-free \
    --stage2-model gemini-3.5-flash-lite --lang python
```

Verified live 2026-12-29: 3/3 records end-to-end in ~7-11s each (vs
ollama timeouts), pytest executed. **Reasoning-model caveat**: aliases
like `or-free-nemotron-35` spend `max_tokens` on thinking and return
`content=null` — pass `--reasoning-effort low` and/or raise the stage-2
budget; non-reasoning aliases (gemini-*-lite) need neither.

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
