# Scaling DevJev data (options, 2026-12-05)

Context: P1 run 3-5 sat at block choice ~0.53-0.55 +- 0.11 and ECE 0.23-0.30
with 73 real packs / 24 role labels. Single-model tweaks are exhausted; the
bottleneck is examples and labels. This note lists honest sources, what each
actually gives the `code-block-assemble` task, and their costs.

## What counts as data

One example = `(task text, shortlist, gold_block, gold_params)` with exact gold.
Only the deterministic renderer can certify gold params. Anything scraped from
GitHub is at best **silver** (structure is real, the task text and the block
segmentation are inferred) and must be tagged as such, split by repo (never by
file) and kept out of the held-out gold set.

## Source matrix

| source | what it gives | gold quality | effort | notes |
| --- | --- | --- | --- | --- |
| existing pack corpus (73) | real packs, exact fields | gold | done | the ceiling of this corpus alone is what runs 1-5 measured |
| GitHub Actions workflows (`.github/workflows/*.yml`) | jobs/blocks, `needs` deps, artifacts, timeouts, runner resources | silver | medium | closest analogue to a pack; license filter (MIT/Apache/BSD only), `gh` code search needs auth |
| GitLab CI / Argo / Airflow DAGs | same pipeline shape, different schema | silver | medium | more schema variety; parse each dialect separately |
| Ansible playbooks (incl. this workspace's `ansible/`) | task blocks, modules, `become`, `register`, `when` | silver (own corpus = clean license) | low-medium | local corpus is license-clean; module names form a natural block vocabulary |
| systemd units / quadlets / docker-compose | block-like directives, resources, ordering | silver | low | useful for structure pretraining more than for role choice |
| generated from the block catalog (program synthesis) | unlimited `(task, block, params)` with exact gold from the deterministic renderer | gold by construction | medium | risks learning the generator's template; must be validated on real held-out packs |
| self-supervised pretraining on any code/YAML corpus | a better encoder, no labels | unlabeled | low-medium | masked-token objective on the existing corpus first; standard answer when labels are scarce |
| human/agent designer requirements | real requirement text for existing packs | gold text | low | write requirement docs per pack from the spec (designer contract) |

## Reading

- **GitHub alone does not scale this task.** It scales the *encoder corpus* and
  the *structure vocabulary*; it does not produce requirement text or block
  labels. The cheapest use is pretraining + a silver pipeline over workflow
  YAML, not dumping repos into the gold set.
- **Best first moves:** (1) masked-token self-supervised pretraining on the
  existing 73 packs + workflow YAML corpora; (2) generate exact-gold examples
  from the block catalog and test transfer on real held-out packs; (3) write
  real requirement text for the 73 existing packs (designer contract).
- **Licensing/provenance:** record source URL, license, commit hash and
  content hash per silver example; exclude non-permissive licenses; never
  commit third-party payloads, only derived features or pinned metadata.
- **Leakage:** split by repo/project for any scraped source; a pack's variants
  and near-duplicates stay in one split. Report gold and silver metrics
  separately, never pooled.

## Open question before any of this

The task target itself may need to change: "predict role from structure" has a
label-noise ceiling because the role is derived from the pack *name*. A task
defined on the pipeline itself (predict the next block given the prefix + a
requirement) scales much better with public workflow corpora. Decide the task
definition first; then pick the corpus.
