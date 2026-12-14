# DevJev pipeline task spec (v0) -- `devjev-pipeline-next-step`

**Status:** SPEC (2026-12-14). Direction chosen by the user: redefine the task
on pipelines (option B in the silver-YAML decision). This retires the 16a
comparison; the new unit is separate from `devjev-code-block-assemble`.
No secrets. No third-party payloads committed -- derived examples and
provenance metadata only. No spend.

## Task

Given a CI job's requirement facts and the steps assembled so far, choose the
next step's block type. One example per step position `k >= 1` of a job.

- **Input (task text):**
  `Job requirement: runner <class>; needs <n>; timeout <class>; matrix <yes|no>;
  steps <n>; artifacts <a>; fetches <f>. So far: <family counts>.
  Assembled before: <block > block > ...>. Remaining steps: <n - k>.
  Choose the next step block.`
- **Gold:** the block type of step `k`.
- **No future block identities are shown** (prefix-only), unlike the dev-pack
  masked template: this is next-step prediction, so the suffix is hidden
  except its length.

## Block vocabulary

Derived from data, fixed from TRAIN repos only:

- `uses: owner/name@ref` -> block id `owner/name` (version stripped).
- `run: <script>` -> first match in a declared ordered rule table:
  `test`, `lint`, `install-deps`, `build`, `deploy`, `other-run`.
- anything else (job-level oddities) is skipped.
- Keep the top K=16 block ids by TRAIN frequency; all others -> `other`.
  K and the lists are written to `pipeline-vocab.json` per fold set.

## Requirement facts (whole-job, legitimately known)

- `runner`: ubuntu | windows | macos | self-hosted | other (from `runs-on`)
- `needs`: number of upstream jobs
- `timeout`: short (<15) | medium (<60) | long (>=60) from `timeout-minutes`,
  default class when absent: `default`
- `matrix`: yes if `strategy.matrix` is present
- `steps`: total steps in the job
- `artifacts`: number of `upload-artifact` steps
- `fetches`: number of `checkout` + `download-artifact` steps

## Corpus and provenance

Sources: public GitHub Actions workflows from permissively licensed repos
(MIT, Apache-2.0, BSD-2/3-Clause, ISC -- checked per repo via the GitHub API),
plus this workspace's own workflows (own corpus = clean license).

Per example record provenance: `repo`, `license`, `file_path`, `blob_sha`,
`content_sha256`, `commit` (or default-branch ref), `fetched_at`. Raw YAML is
never written to the repo; only derived task text and gold.

## Splits and leakage

- 5 folds by salted hash of `repo` -- never by file. A repo's files, variants
  and near-duplicates stay in one fold.
- Deduplicate by `content_sha256` (identical files across repos kept once,
  first repo in sorted order).
- Held-out folds are unseen repos, not unseen files.

## Metrics and gates (v0, pre-registered before the first training run)

- block-choice accuracy on held-out repos; majority baseline; shuffled
  control (labels permuted within train).
- gates: `accuracy >= 0.50`, `shuffled_control <= max(chance, majority) +
  0.05`, non-degeneracy (>=2 predicted blocks, >=2 gold blocks), no crash on
  malformed YAML (skipped and counted), provenance complete on every row.
- readings: significant gain over majority -> the task scales; no gain ->
  the pipeline task needs a different target (e.g. job-level `needs` graph
  prediction) before more data.

## Unit

`devjev-pipeline-next-step` `v0`. New entry in `devjev-units.yml` once it has
a pre-registered run. No capability claim from the spec alone.
