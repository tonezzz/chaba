# DevJev — a DevNest branch for spec-driven code production from prepared blocks

**Status:** concept for review (not a commitment, no adoption, no spend).
**Date:** 2026-12-01
**Name:** "DevJev" is the working name the author chose; this document keeps it.
**Where it sits in the existing naming** (from `docs/ssot/ssot.terminology.yml`
and `docs/kb/jevnest-kk-mac-capacity-procedure.md` in chaba):

```text
DevNest                          fleet / job queue / runners / packs / board
└── JevTeam                      decision family (not a single executor)
    ├── JEV                      original decision engine (Choice / Noul / Score)
    ├── Jev alternatives         jev-student, jevos, Laya, deterministic matchers
    └── JevNest                  bounded sub-nest: queue + worker + verifier +
        │                        artifacts + feedback loop for one work family
        └── DevJev (proposed)    a JevTeam-fed sub-nest whose work family is
            │                    CODE PRODUCTION from prepared code blocks
            └── DevJev unit      one trained worker inside DevJev (see §7)
```

Honor the user's term **DevJev**; read it as "a JevNest specialized for code
production," fed and governed by JevTeam, running as a branch of DevNest. A
**"DevJev unit"** is one trained decision/scoring worker; **"more DevJev
units"** = more units trained per task family, scaled out (§9).

---

## 1. The concept, restated precisely

The concept as given, normalized into testable claims:

1. **Simulate very specific tasks.** Build synthetic, narrowly-scoped training
   tasks. For each, DevJev must **write code by choosing prepared code blocks
   and adding the correct parameters**. ("Prepared code blocks" = a versioned
   block catalog; "correct parameters" = typed slot fills.)
2. **Closed training loop.** Simulate → train → verify → log → retrain; not a
   one-shot.
3. **Scale out.** Later, expand to **multiple specific task families** and
   **train more DevJev units** (one unit per family, or a mixture; §9).
4. **Capability spec.** Publish a **spec of what current DevJev can do**:
   supported blocks, parameter schema, guarantees, measured performance,
   known failure modes, limits. Versioned; the single source of truth.
5. **Designer according to spec.** A **designer** (human or agent) writes
   **requirements against the spec** — only within declared capability; asks
   outside it are flagged/rejected, not silently attempted.
6. **Add parameters → DevJev produces code.** The designer supplies
   parameters; DevJev emits runnable code artifacts (§6) inside a verified,
   bounded, retryable, escalatable pipeline; outputs are executed on DevNest
   and fed back.
7. **Complete the loop for review.** What's missing in the current sketch is
   made explicit: the artifacts, the parameter model, the verifier, the
   designer contract, the feedback edge, the gates, and the honest limits.

---

## 2. What already exists in this workspace (honest baseline)

Grounding; nothing below implies adoption. Measured results are from
pre-registered packets in `ncm-code-blocks/` and chaba KB; **cite before
reusing numbers.**

### 2.1 JevTeam / JEV substrate

- **open-jev** (`openjev`, `/home/tony/CascadeProjects/open-jev`): one-pass
  option scoring with a local **Gemma 3 4B**. Given context + pre-written
  options, prefill once, score every option in one padded forward pass; no
  decoding. Softmax over scores = probability per option. Serves
  `/score` and TypeSafe-style `/v1/systemone`. **JevTeam members already in
  use:** JEV (hosted `api.typesafe.ai/v1/systemone`, needs key **KNB-0822**),
  **open-jev** (local `open-jev` lane `idc02:8777` / `tony-omen:8777`),
  **JevOS** (`jevos`, supervised `jev serve`, `jevos-v5`, `idc03:8017`),
  **jev-student** (local student; **noul proven, choice broken**, no OOD
  generalization; JevOS v5 supervision 12/12 Choice OK in the ncm packet).
- **System One question types:** `choice`, `noul`, `score`. These are exactly
  the atomic decisions a DevJev unit would be trained for.
- **Per-task fine-tuning design** (`open-jev/docs/design/per-task-finetuning-with-gemma.md`):
  frozen encoder + **one small head per task** (~2M params); JSONL
  `{"context","options","label"}`; listwise / binary CE; identical rendering
  at train & serve; **ECE** calibration + **shuffled-context control**;
  `zero-shot` vs `head:<name>` serving; **LoRA Route C** only after head
  plateaus + thousands of examples; a few hundred examples = signal check, a
  few thousand = usable head. *This is the concrete mechanism for "train more
  DevJev units."*

### 2.2 Jev code-decision layer (OPS-0825, phase-1 delivered 2026-11-24)

- `scripts/jev/code-decision.py` `{task, code, constraints, candidates}` →
  **Choice + 3 Nouls** (semantics / convention / minimality); CLI + `decide()`
  + `POST /decide` (port 8890); backend routing; `degraded[]`; `assume_winner`.
- `.agents/skills/code-decision/SKILL.md`; eval pack
  `scripts/jev/code-decision-corpus.jsonl` (19 human-verified cases) +
  `scripts/jev/code-decision-eval.py`.
- **Stated rule:** *"let Jev route/verify/guard; let the LLM write inside the
  boundaries your code enforces."* **"Jev never writes code."**
- **v2 composition-first:** catalog → **Choice(next block)** over a **pruned
  shortlist** (agent-proposed, **255-option ceiling**; done blocks removed) →
  **compat check → queue execution**; glue stays with the LLM.
- **Measured finding:** with today's backends the layer *cannot decide*
  (jev-student choice stub 0/13; noul OOD ~p=0.005); every slot needs real
  Jev API or a **declared jevos unit**. Compat should be **deterministic**,
  not model-scored (composer probes v2–v4; student & jevos noul both fail
  pipeline semantics).
- **Phase-0 composer probe:** local model can't fill any slot; composer *shape*
  works, decisions need calibration + deterministic checker.

### 2.3 DevNest execution substrate

- **DevNest** lane catalog (`ssot.devnest-lanes.yml`): token-savings routing;
  runners claim packs; queue-time classify; artifacts; `packs/` under
  `NEST_ROOT`. **JevNest** = specialized DevNest sub-nest fed/governed by
  JevTeam; first JevNest = KK-Mac local queue.
- **Packs** (`pack.yml`, see `ncm-code-blocks` + chaba `experiments/.../packs`):
  a **prepared code block** is already a unit. Canonical fields:
  `name`, `hf_repos`, `needs` (e.g. `gpu_gb`, `disk_gb`, `ram_gb`,
  `egress_only_ok`, …), `timeout_s`, `artifacts`, `prep` (shell), `run`
  (python/shell), optional `fetch`, `venv`, `# timeout`. `NEST_ROOT`,
  `PACK_DIR` injected. Real packs embed real code + real parameter values;
  generated skeletons currently carry **placeholder** needs.

### 2.4 NCM code-block composer (this workspace; OPS-1325, bounded `watch`)

- **Block library / structured tokenization:** L0 block role → L1 needs keys →
  L2 artifact kinds → L3 schema + content; **81 detail tokens** per block;
  24 pack roles; fixed order vs learned order ~equal; **structure/content
  split** (ChainCoder-style two-stage +0.096 structure F1); shallow hierarchy
  preferred (**error compounding**); deterministic rerank/compat.
- **Role-conditioned detail generator** (`packet-rolecond`): small supervised
  MLP, **only block role in** → **all 81 detail tokens out**; held-out detail
  F1 **0.6765**, produce rate **0.4545**; gates PASS; **not NCM**.
- **Composition lane** (`packet-composition`, hardened): JevOS Choice + role
  detail + **deterministic compat** + strict contract (7 keys, non-empty
  produces, ≤2 retries) + **clean provider-free replay**; 36 packs × 3 reps;
  **lane 0.6389 vs glue 0.2222; median advantage +0.4167**; coverage 0.9907;
  contract 1.000; **guard 0**; **zero guard violations**; **not executable
  code** (deterministic non-executing `pack.yml`; `needs` placeholders).
- **Scaling:** `packet-variantb-scaled` 30 packs × 3 reps lane 0.6333;
  **KK-Mac** qwen3:8b cross-check PASS; **in-sample confound ~0.10** removed
  by **`packet-heldout-gold`** (lane 0.5385, still +0.3847 / +0.2308); frontier
  arm just under non-degeneracy floor → **no promotion claim**.
- **NCM proper retired** (`packet-util-*`, `packet-pack-v2`, `packet-gpu`,
  `packet-supervised-tokenizer[-v2]`): **VQ tokenizer codebook collapse**;
  training-recipe fix recovered utilisation but missed margin; retired. Our
  collapse ≠ NCM refutation (official checkpoint healthy; `ncm-v2-fixed` best
  known). **No generated pack is executable; no adoption.**
- **Review packet:** `ncm-trained/packet-review-20261225/review.md`.

### 2.5 Honest current capability of DevJev = **none yet as a named unit**

Everything above is **substrate**. There is **no trained "DevJev" unit**, no
DevJev capability spec, no requirement schema, no measured "add correct
parameters" accuracy. The concept **builds** on: JevTeam scoring + a
**deterministic renderer/verifier** + DevNest execution + **prepared blocks**
+ **already-measured** block-choice and role→detail results. Claims in §6–§10
are **design hypotheses to be tested with pre-registered gates**, not results.

---

## 3. Glossary

- **DevNest** — fleet/job-queue infrastructure; runs packs; artifacts; board.
- **JevTeam** — decision family; JEV + alternatives + pre-gates + evaluators +
  routing + JevNest sub-nests.
- **DevJev** — proposed JevNest sub-nest; work family = code production from
  prepared blocks + parameter fill. *(user's name)*
- **DevJev unit** — one trained worker (scoring head / small model / LoRA);
  registered with version + measured capability.
- **Prepared code block** — versioned, schema-described, parameterized unit of
  code; renders to concrete code; never runs until verified.
- **Parameter** — typed slot in a block (§4).
- **Capability spec** — versioned statement of what current DevJev can do.
- **Requirement** — designer-written request, validated against the spec.
- **Task (simulation case)** — one narrow job + inputs + gold output; training
  / eval unit.
- **Task family** — a set of tasks sharing blocks + parameter schema + gates.
- **Render** — deterministic materialization of filled blocks → code artifact.
- **Verifier** — deterministic + behavioral checks (§6.4); gate before run.
- **Escalation** — bounded retry → LLM/frontier → human; always logged.
- **Feedback / corpus growth** — verdicts + corrections → new training cases.

---

## 4. The prepared-code-block model

Each block is versioned data, not ad-hoc snippets. Minimal schema (superset of
current `pack.yml`; keep `pack.yml` as the executable subset):

```yaml
id: ltx-video-render            # stable id + version
version: 3
role: render-video              # one of a fixed role vocabulary (24 today)
kind: code-block                # code-block | pack | skeleton
summary: "Render frames with LTX-Video to an mp4; record verdict."
language: python                # + shell for prep/run
consumes:                       # inputs required before this block can run
  - embeds_dir
produces:                       # outputs guaranteed on success
  - probe_result_md
  - mp4
requires:                       # ordering preconditions (deterministic compat)
  - role: make-embeds
parameters:                     # see §5; rendered into template slots
  - {name: width,   type: int,      default: 640,  min: 16, max: 2048, multiple_of: 16}
  - {name: height,  type: int,      default: 384,  min: 16, max: 2048, multiple_of: 16}
  - {name: num_frames, type: int,   default: 97,   min: 1}
  - {name: num_inference_steps, type: int, default: 40, min: 1}
  - {name: frame_rate,  type: int,  default: 24,   min: 1}
  - {name: model,   type: string,   default: "Lightricks/LTX-Video", enum_source: hf_model}
  - {name: embeds_dir, type: path,  required: true}
  - {name: out_dir,    type: path,  default: "packs/{name}/out"}
  - {name: gpu_gb,   type: int,     default: 14,   dest: needs}     # resource params
  - {name: disk_gb,  type: int,     default: 30,   dest: needs}
  - {name: egress_only_ok, type: bool, default: true, dest: needs}
  - {name: timeout_s, type: int,    default: 1200,  dest: timeout_s}
  - {name: verdict_required, type: bool, default: true}             # guard param
template:                       # rendered; {slot} = parameter
  prep: "..."
  run:  "..."
guards:                         # invariants the renderer + verifier enforce
  - "never set authority keys"
  - "writes verdict either way (success/failure both deliverable)"
  - "no network beyond declared egress"
compat:                         # deterministic edge rules
  produces_consumes_match: true
provenance: {source: chaba, commit: "...", license: "..."}
```

Block **kinds**, shallow-first (error-compounding warning): prefer flat
shortlist + deterministic rerank over deep sequential generation.

- **L0 role** (which block) → **L1 needs** → **L2 artifacts/produces** →
  **L3 schema + content/parameters**. Current measured split: L0 hand-given;
  role→detail (L1–L3) learnable; tokenizer collapse avoided by *no* learned
  VQ tokenizer (role-conditioned MLP).
- **Structure vs content** split: choose structure (which blocks, which keys,
  which kinds) first; fill content (paths, numbers, model names) second.
- A block is **parameter-complete** when every required parameter has a value
  and passes validation; **`needs` values must be real** for execution (today
  skeletons emit placeholders — a gap, §11).

---

## 5. The parameter model

**Parameter = typed slot.** Current packs already have parameter-like fields
(`needs`, `timeout_s`, `artifacts`, `fetch`, `venv`, `model`, paths). DevJev
formalizes them.

### 5.1 Parameter kinds

| kind | examples | filled from |
|---|---|---|
| **structural** | which block, which keys, `produces`, `consumes` | DevJev Choice + compat |
| **resource** | `gpu_gb`, `disk_gb`, `ram_gb`, `egress_only_ok`, `venv` | block default + task input + capacity (DevNest) |
| **path** | `embeds_dir`, `out_dir`, `NEST_ROOT`, `PACK_DIR`, `artifacts` | task input + naming + catalog |
| **scalar** | `width`, `height`, `num_frames`, `timeout_s`, `num_inference_steps` | default + task input + DevJev fill + validation |
| **enum** | `model`, `role`, `timeout` class, `frame_rate` choices | closed set (Choice over enum) |
| **string/content** | model name, repo, prompt, label | task input + catalog + DevJev |
| **secret reference** | token *name*, env var, key file path | **never the secret value**; injected at runtime |
| **flag/guard** | `verdict_required`, `no_network`, `authority_keys_forbidden` | block default + verifier |

### 5.2 Parameter sources (precedence, highest wins)

1. **Hard block invariants / guards** (cannot be overridden).
2. **Designer requirement** (explicit parameter; validated against spec).
3. **Task inputs** (simulation case / runtime input).
4. **DevJev-inferred value** (trained fill; calibrated; logged; verified).
5. **Catalog default**.
6. **Placeholder** (skeleton only; **must be resolved before execution**).

### 5.3 Rules

- **Typed + validated**; `required`, `default`, `min/max`, `enum`, `multiple_of`,
  `pattern`, `dest` (which pack field it renders to).
- **Two-phase:** structure first, then content (measured +0.096 structure F1).
- **Deterministic compat** for edges (`produces`↔`consumes`, `requires`,
  `needs` satisfiable by target host) — **not model-scored** (measured).
- **No secrets in parameters**; secret *names* only; never logged.
- **Placeholders ≠ values**; `needs` placeholders today are intentionally
  non-executing; execution requires resolved values + verifier.
- **Every fill is logged** with source + confidence; ambiguous → **escalate**.

### 5.4 "Add parameters" — the designer's actual job

The designer does **not** write code; per spec they **select allowed blocks
and supply allowed parameters + acceptance criteria**; DevJev fills the rest
within schema; deterministic verifier + behavioral test + (human) review gate
the output. Out-of-spec asks are **flagged**, not silently attempted.

---

## 6. What "DevJev produces code" actually means (four tiers; recommendation)

Reconcile the user's "DevJev writes code" with the **measured rule "Jev
never writes code."** Honest options, ordered safest→most ambitious:

| tier | what DevJev emits | who makes code text | status |
|---|---|---|---|
| **T0** | a **choice** over prepared blocks + **parameter values** | **deterministic renderer** materializes code from `template` + params | **measured core** (composition lane; role→detail) — recommended baseline |
| **T1** | T0 + **small bounded slots** inside a block (a regex, a path, a small expression, one line) | DevJev fills slot; renderer keeps scaffold; verifier checks | hypothesis; needs pre-registered eval vs T0 |
| **T2** | T0/T1 + **glue** between blocks | **LLM/agent** writes glue *after* DevJev picks plan; verifier + replay | current "glue stays with LLM"; not DevJev itself |
| **T3** | **free-form code** (whole block / function / file) | **DevJev itself** (trained text generator / LoRA / NCM) | **not established**; NCM proper retired; needs new pre-registered eval vs T0 baseline + verifier + human review; never auto-execute |

### Recommendation

- **Make T0 the DevJev core.** DevJev = *decision + parameter-fill*; code
  emission = **deterministic render**; safety = **verifier**. This matches
  every measured result and the ecosystem rule.
- **User's phrase "DevJev produce codes somehow"** = satisfied at T0 (it
  produces a complete code artifact *by assembling + parameterizing prepared
  blocks*, not by free-form typing). Offer T1/T2 as bounded extensions;
  treat T3 as a separate, pre-registered research question, **not** part of
  the baseline loop.
- **"somehow" is really "a deterministic renderer + a verifier."** Define
  them explicitly (§6.3–6.4); that's the missing piece in the sketch.

### 6.3 The renderer (deterministic, no model)

`render(blocks, params) → artifact`. Substitutes slots; composes `prep` +
`run`; fills `needs`/`artifacts`/`timeout`; emits **`pack.yml` + code files**
(or a single block artifact). **Same input → same output**; **clean
provider-free replay**; records provenance; **never** sets authority keys;
**never** emits secrets; output is **non-executing until verified**.

### 6.4 The verifier (gate before run; deterministic first, behavioral second)

Ordered; any failure → bounded retry → escalate; **never** silently run.

1. **Schema** — artifact validates against block + pack schema; required
   params present; types/ranges/enums; `needs` real (no placeholders).
2. **Compat** — `produces`↔`consumes`, `requires`, ordering, no cycles;
   `needs` satisfiable on target host (DevNest capacity).
3. **Guard** — no authority keys; no secrets; no network beyond declared
   egress; resource limits; timeout set; verdict-on-failure where required.
4. **Static** — lint / type-check / `python -m py_compile` / shell `-n`.
5. **Behavioral (when cheap)** — run in sandbox/dry-run; check `artifacts`
   produced; verdict file written; replay reproduces; (optional) test case.
6. **Contract** — the existing strict contract (7 keys, non-empty produces,
   ≤2 retries) generalized.

**Measured lesson to keep:** contract success ≠ executable; **replay-clean**
≠ semantically correct; verify against real execution before any promotion;
**third verifier change must be pre-registered** (review-packet caveat).

### 6.5 Role split (who does what)

| decision / action | who (measured) |
|---|---|
| which block next (Choice, pruned shortlist) | JevTeam unit (jevos/JEV; local after training) |
| edge compatible | **deterministic checker** (not model) |
| block **role** | given or trained L0; JevTeam Choice |
| **parameters / detail tokens** | trained DevJev detail head **or** deterministic + LLM; verified |
| **code text** | **deterministic renderer** (T0); bounded slot (T1); LLM glue (T2); DevJev T3 not established |
| **execution** | **DevNest** queue |
| **accept / reject / escalate** | verifier + (human) review |
| **what Jev can't do** | invent blocks, write free-form code reliably, calibrate OOD choice, read semantics OOD → escalate |

---

## 7. What a DevJev unit is

A **DevJev unit** = one registered trained worker for a **task family**.

- **Base:** frozen local encoder (Gemma 3 4B / jevos / jev-student backbone)
  + **small head** (~2M) **or LoRA**; or a fully small **role-conditioned
  MLP** (measured `packet-rolecond` shape) for structured detail tokens.
- **One head per task** (choice / noul / score / parameter-fill per slot);
  shared encoder features; **identical rendering train & serve**.
- **Output:** calibrated probability + answer; **escalate on low confidence
  / OOD / degraded**; never silently emit.
- **Not** a free-form code generator at baseline (T3 separate).
- **Registry:** `id`, `version`, `task_family`, `base_model`, `head`,
  `renderer_version`, `block_catalog_version`, `dataset_version`,
  **measured capability** (accuracy/F1/ECE/floors), `known_failure_modes`,
  `limits`, `license`, `guardrails`, `eval_packet`. Served `zero-shot` vs
  `head:<name>`; **A/B** vs zero-shot + **shuffled-context control**.

---

## 8. Capability spec ("what current DevJev can do")

Versioned, SSOT, reviewable. **Designer reads this; requirements are written
against it.** Generated from measured eval packets, not aspiration.

```yaml
# devjev.spec.yml (versioned)
schema_version: 1
devjev_spec_version: "0.1.0"
unit_registry_ref: devjev-units.yml
generated_from: [list of eval packets + dates]   # honest provenance

identity:
  name: DevJev
  kind: JevNest-subnest
  family: JevTeam
  parent: DevNest
  tier: T0                                       # default production tier
  produces_code_by: deterministic-render-of-prepared-blocks + verified params

supported_task_families:                         # one per trained unit
  - id: code-block-assemble
    unit: devjev-assemble@vX
    ...

block_catalog:
  source: blocks.json | packs/ | code-decision corpus
  version: "..."
  roles: [24 pack roles + ...]
  shortlist_max: 255
  block_count: N

capabilities:                                    # what it CAN do
  - choose block (choice, calibrated, pruned shortlist)
  - check edge compatibility (deterministic)
  - fill typed parameters within schema
  - render verified artifact
  - escalate
non_capabilities:                                # what it CANNOT do (honest)
  - free-form code writing (T3) not established
  - no OOD choice reliability without deterministic checker / trained unit
  - no semantic correctness guarantee; verifier + review required
  - no execution guarantee; DevNest runs; outputs verified
  - no secrets; no authority keys; no adoption/promotion implied

parameters:
  schema: <parameter schema ref>
  sources: [designer, task, inferred, default, ...]
  placeholders_resolved_before_execution: true

guarantees:
  - deterministic render; clean replay
  - zero guard violations (measured on eval; not a hard proof)
  - schema-valid output or escalation (never silently invalid)
  - secrets never emitted; no authority keys

measured:                                        # honest numbers, with source
  - {metric: block-choice accuracy, value: ..., source: packet, floor: ...}
  - {metric: param-fill F1, value: ..., source: packet, floor: ...}
  - {metric: detail F1, value: 0.6765, source: packet-rolecond, floor: 0.50}
  - {metric: produce rate, value: 0.4545, source: packet-rolecond, floor: 0.05}
  - {metric: lane advantage, value: +0.4167, source: packet-composition, ...}
  - {metric: heldout-gold lane, value: 0.5385, source: packet-heldout-gold, ...}
  - {metric: ECE / calibration, value: ..., source: packet, ...}
  - {metric: replay mismatches, value: 0, source: packet-composition, ...}

limits:
  shortlist_max: 255
  confidence_floor: ...
  in_sample_advantage_note: "~0.10 in-sample; bounded, not promotion"
  no_claim_against_frontier_without_nondegeneracy_floor: true

gates:                                           # required before any "can do"
  pre_registered: true
  no_retune_after_seeing_results: true
  heldout_unseen_gold: true
  clean_replay: true
  zero_guard_violations: true
  ...
```

A requirement that asks outside `capabilities`, beyond `parameters`, or for a
`non_capability` is **rejected / flagged / escalated**, never silently run.

---

## 9. The designer contract ("requirements according to spec")

**Designer** = human or agent. Reads `devjev.spec.yml`; emits a
**requirement**; does **not** write code; supplies parameters + acceptance
criteria; can add conditions; note field for extra constraints.

```yaml
# requirement (validated against devjev.spec.yml)
schema_version: 1
id: REQ-...                                       # stable
designer: ...
task_family: code-block-assemble                  # must be supported
spec_version: devjev-0.1.0                        # pinned
goal: "Render a 97-frame LTX probe video; record verdict either way."
constraints:                                      # only allowed knobs
  - role: render-video
  - model: Lightricks/LTX-Video
  - egress_only_ok: true
parameters:                                       # typed; validated
  width: 640
  height: 384
  num_frames: 97
  num_inference_steps: 40
  frame_rate: 24
  gpu_gb: 14
  timeout_s: 1200
blocks_allowed: [...]                             # subset of catalog; else spec default
blocks_forbidden: [...]
acceptance:                                       # checkable
  - artifacts produced: [probe_result_md, mp4]
  - verdict recorded on success AND failure
  - verifier passes; replay clean; zero guard violations
  - needs resolved (no placeholders); no secrets; no authority keys
output_form: pack.yml+code                        # T0
escalation: {retry_max: 2, on_fail: LLM, then: human}
notes: ""                                         # free text, still validated
```

**Rules:** requirement ⊆ spec; unknown param → error; out-of-range → error;
out-of-spec capability → **escalate / reject**; ambiguity → **one short
question**, else sensible default + state it; output pinned to
`spec_version`; **reviewable diff**; nothing runs without verifier.

---

## 10. **The complete loop** (closed; this is the "complete the loop" ask)

Names for the phases; **feedback edge closes it.** Everything versioned;
every decision logged; **no retune after seeing results**; **pre-registered
gates** per phase; honest `watch/stop`, no adoption by default.

```text
        ┌─────────────────────────────────────────────────────────────┐
        │  G0  Capability SPEC (versioned SSOT) ◄───────────────┐     │
        └───────────────┬───────────────────────────────────────│─────┘
                        ▼                                        │ update spec
  P1 simulate tasks → P2 train DevJev → P3 publish unit + spec   │
     │                                                          │
     │                                                          │
     ▼                                                          │
  P4 designer writes requirement (against spec, +params)         │
     │                                                          │
     ▼                                                          │
  P5 assembly run: Choice→fill params→render→VERIFY→retry/escalate
     │                                                          │
     ▼                                                          │
  P6 execute on DevNest; collect artifacts + verdicts            │
     │                                                          │
     ▼                                                          │
  P7 FEEDBACK: verdicts+corrections+accepted → corpus growth ────┘
        (→ retrain / new unit version → re-publish spec → loop)
```

### P1 — Simulate very specific tasks (training simulation)

- **Task family** = narrow, checkable goal sharing blocks + param schema.
- **Simulation case** = `(task, constraints, inputs, available blocks,
  target artifact, gold choice, gold params, negatives)`. Gold from
  **real packs/commits** + **synthetic** variants; **held-out unseen** set;
  **negatives** (wrong block, wrong param, incompatible edge, OOD ask).
- **Two-phase gold:** gold structure + gold content separately.
- **Scale:** start **one** very specific task (user's stage 1) → **expand to
  multiple** families (user's stage 2). Generate many variants per family
  (placeholders→values sweeps; pack augmentation; seen in `packet-pack`).
- **Pre-registered** before training: metrics, floors, split, no-retune,
  replay, guard=0. (Their discipline; reuse.)
- **Clean replay**; provider-free; record everything.

### P2 — Train DevJev unit(s)

- Per task family, train **one head per decision** (choice/noul/score/param
  slot) on cached features; **calibration ECE**; **shuffled-context control**;
  keep best checkpoint; **A/B vs zero-shot**; **held-out unseen gold**;
  **in-sample check** (measured ~0.10 leakage risk); **no retune after
  failure** (frozen verdict).
- **Data sources:** simulated cases + real packs + real commits + verifier
  outputs + human corrections + strong-model-as-judge (distillation) +
  **feedback logs (P7)**.
- **More units:** per-family heads; **mixture**; router picks unit; ensemble;
  **JevTeam alternatives** per slot; **LoRA** only after frozen-head plateau.
- **Frozen tokenizer note:** NCM proper retired; **don't** rebuild a learned
  VQ tokenizer; use role-conditioned + deterministic render (measured).
- Output: **registered DevJev unit** + eval packet.

### P3 — Publish capability spec

- Generate `devjev.spec.yml` **from measured eval packets**; list
  capabilities, non-capabilities, parameter schema, measured numbers + floors,
  limits, gates, provenance; **version** it; it's the contract for designers.
- Update on **unit version bump** or **catalog version bump**; never claim
  unmeasured capability.

### P4 — Designer writes requirements (according to spec)

- Designer reads spec; writes requirement (§9); **schema-validated**;
  **out-of-spec → reject/flag/escalate**; **one short question if ambiguous**;
  **add parameters**; acceptance criteria; **nothing runs unvalidated**.

### P5 — Assembly run (DevJev produces code)

1. **Shortlist** (agent/deterministic pruning; remove done; ≤255).
2. **Choice** next block (DevJev unit; calibrated; `assume_winner` fallback
   → escalate, not silently wrong).
3. **Fill parameters** (schema; sources §5.2; **resolve placeholders**;
   structure→content).
4. **Deterministic render** → artifact (T0; §6.3).
5. **Verify** (§6.4) → **bounded retry (≤N; existing ≤2)** → **escalate**
   (LLM → human); **never silently run invalid**; log everything; **replay**.
6. Emit **reviewable diff** + verdict; **no auto-promotion**.

### P6 — Execute on DevNest

- Queue pack; claim/run; **`needs` resolved**; artifacts; verdict-on-failure;
  capacity-aware dispatch (JevTeam JevNest); no authority keys; no secrets;
  replay record. **Contract-clean ≠ executable; verify execution.**

### P7 — Feedback & corpus growth (closes loop)

- Log **verdicts, per-stage accuracy, failures, escalations, corrections,
  accepted outputs, reviewer edits, execution results**.
- Convert to **new training cases** (incl. negatives; held-out refresh);
  **retrain / version bump** unit; **re-run pre-registered eval**; **re-publish
  spec (P3)**; **feed P1**.
- **No retune after seeing results** on a frozen packet; new work =
  **new pre-registration**; **no adoption** without promotion gate.
- **Corpus hygiene:** no in-sample leakage; refresh held-out; measure ECE;
  guard=0; replay-clean.

---

## 11. "Somehow" made concrete — parameter → code, end to end

Minimal worked shape (T0). One very specific task (user's stage 1):

```yaml
task:
  id: SIM-001
  family: code-block-assemble
  goal: "Render LTX 97f probe; record verdict either way."
  available_blocks: [make-embeds, ltx-video-render]
  inputs: {name: ltx-probe-97f, embeds_dir: ".../renders/ltx-embeds-s1", ...}
gold:
  choice: [make-embeds, ltx-video-render]        # order
  params: {width: 640, height: 384, num_frames: 97, num_inference_steps: 40,
           frame_rate: 24, model: "Lightricks/LTX-Video", gpu_gb: 14,
           disk_gb: 30, egress_only_ok: true, timeout_s: 1200,
           artifacts: [probe-result.md, "*.mp4"]}
  output_form: pack.yml+code
```

DevJev: shortlist → Choice(order) → fill params (schema; real values) →
deterministic render → **verify** (schema/compat/guard/static/behavioral/
contract) → emit **pack.yml + code** → **DevNest runs** → verdict →
**feedback**. "Add parameters" = supply + infer + validate + render. This is
exactly the measured composition-lane shape; **T3 free-form code is not
claimed.**

---

## 12. Metrics & pre-registered gates (honest; reuse existing discipline)

Per phase; **floors set before data; no retune; `watch/stop`; no adoption.**

- **P1/P2 block choice:** top-1 / top-3 accuracy; calibration **ECE**;
  **shuffled-context control** drop; OOD rate; vs zero-shot floor; held-out
  unseen; in-sample check. (mirror open-jev eval + code-decision-eval).
- **Parameter fill:** per-slot precision/recall/F1; **schema-valid rate**;
  **no-placeholder rate**; resolved-needs rate; type/range correctness;
  **produce-token rate** (floor 0.05 measured); **detail F1** (floor 0.50
  measured 0.6765); structure F1 + content F1 separately.
- **Compat:** deterministic checker accuracy (target 1.000; it's a rule
  checker, not a model); edge validity.
- **Artifact:** contract rate (1.000 measured); **replay mismatches 0**;
  **guard/authority 0**; **secret-leak 0**; static/lint pass; **execution
  success**; artifacts produced; verdict-on-failure.
- **Lane vs baseline:** advantage floor (+0.10 measured +0.4167); **non-
  degeneracy floor** on *both* arms (0.30); **held-out unseen gold**; in-
  sample correction; no third verifier shop without pre-registration.
- **Calibration/escalation:** ECE; escalation rate; **never silently invalid**;
  human-review catch rate.
- **Scale:** per-family numbers; no aggregate hiding a weak family.

---

## 13. Phased rollout (cheap first; pre-registered; no adoption)

| phase | what | gate | reuses / builds |
|---|---|---|---|
| **P0** | **Reproduce + bound**: rerun composition lane on clean host; confirm replay; confirm zero-guard; **pre-register**. | replay 0; guard 0; numbers reproduce | `packet-composition`, `assemble_one`, `composition_lane` |
| **P0b** | **Capability spec v0** + **requirement schema** + **renderer + verifier skeleton** (no model yet; hand-filled params). | schema-valid; no-placeholder; verifier catches injected bad cases | new; pack schema |
| **P1** | **One very specific simulated task** (user stage 1): synthetic + real-pack gold; train **first DevJev unit** (block-choice and/or param-fill); **pre-registered**. | floors met on held-out; ECE; control; no retune | open-jev per-task FT; `packet-rolecond`; `code-decision-corpus` |
| **P2** | **Deterministic render + verify + retry + escalate**; produce executable artifact; **execute on DevNest** in sandbox. | execution success; replay; guard 0; verdict-on-failure | `assemble_one`; DevNest queue |
| **P3** | **Publish `devjev.spec.yml`** from measured packets; **designer loop** end-to-end. | spec validates requirement; out-of-spec rejected; versioned | new |
| **P4** | **Expand to multiple task families** (user stage 2); **train more DevJev units**; router; mixture; **JevTeam alternatives**. | per-family floors; no regression; calibration; replay | open-jev per-task; scaling packets |
| **P5** | **Feedback loop**: logs → corpus growth → retrain → version → re-spec; **new pre-registered** evals. | closed loop measured; no in-sample leak; no retune; promotion gate | new; existing discipline |
| **P6** *(research, separate)* | **T3 free-form code** / **NCM proper**; **LoRA**; joint tokenizer+generator. | **new pre-registration**; beat T0 baseline; verifier; human review; (NCM proper currently **retired**) | note existing collapse findings |

Existing scaffolding to reuse: `code-decision.py` + skill + eval;
`blocks.json`; `assemble_one.py`; `composition_lane.py`; `packet-*` discipline;
JevOS `jevos`; open-jev; `packet-review-20261225`. **Card context: OPS-0825
/ OPS-1325** (not new adoption).

---

## 14. Honest limits & risks (grounded in measured evidence here)

- **Jev/JevTeam is not a code writer.** Rule + measured: route/verify/guard;
  LLM writes; deterministic checks. **T3 not established.** (OPS-0825; probes
  v2–v4; Phase-0.)
- **Local choice/jev-student choice is weak OOD.** jev-student choice broken;
  jevos imperfect; needs precondition-rich criteria + **shortlist pruning** +
  **deterministic compat** + **trained unit** + **escalation**. (measured.)
- **Calibration.** Zero-shot softmax over scores isn't calibrated; trained
  head + **ECE**; confidence floor; escalate. (open-jev design.)
- **Contract ≠ correctness ≠ executable.** Schema/contract/replay-clean
  passed while `needs` placeholders + no execution; semantic + runtime
  verification required before any promotion. (review packet; P2.)
- **Skeleton ≠ code.** Current generated packs are **non-executing**; `needs`
  placeholders; **"produce code" requires parameter resolution + render +
  verify + run**. (`packet-composition` note.)
- **In-sample confound.** ~0.10 of advantage in-sample; **held-out unseen
  gold** required; no promotion claim without **non-degeneracy floor**.
  (`packet-heldout-gold`, `packet-fair-baseline`, `packet-rescore-normalized`.)
- **Error compounding.** Deep hierarchy + sequential generation compounds;
  **shallow** + **deterministic rerank** + **two-stage** preferred; P1′
  sequential failed. (hcr-core; our P1′/P1″; depth ablation no evidence.)
- **NCM proper retired.** VQ tokenizer codebook collapse; training-recipe
  failure ≠ refutation; don't rebuild learned tokenizer; **ncm-v2-fixed**
  best known; role-conditioned MLP instead. (`packet-util-*`, `packet-pack-v2`,
  `packet-gpu`, `packet-supervised-tokenizer[-v2]`, `packet-rolecond`.)
- **Baseline competency.** Compare only against **non-degenerate** baselines;
  frontier arm sat just under floor; local glue often fails *contract*, not
  just quality. (review packet; KK-Mac caveat.)
- **Small models / host reality.** timeouts, OOD collapse, host saturation,
  swap, CPU/GPU limits; supervise services (JevOS); deterministic fallback;
  honest `degraded`. (JevOS supervision; alt-hosts; standing caveats.)
- **Rubric-bound.** Decision quality ≤ criteria quality; precondition-rich
  rubric; garbage-in. (OPS-0825; composer probes.)
- **Scope of verdict.** `watch`, no adoption, no promotion, no spend by
  default; **pre-register**; **no retune**; **guard=0**; **replay**;
  **human review**. (whole `ncm-code-blocks` history.)
- **No adoption/spend** follows from this concept doc.

---

## 15. Open questions for review

1. **Name & placement:** keep **DevJev**; confirm it's a **JevNest**-style
   sub-nest under **JevTeam** under **DevNest**, or a separate DevNest
   **branch/lane**? ("DevJev as a branch of DevNest" vs "JevNest.")
2. **Tier:** confirm **T0** (deterministic render of prepared blocks +
   verified params) as baseline, with T1/T2 bounded extensions and **T3 as
   separate research** — or do you want DevJev to *literally* generate code
   text, and if so, against what pre-registered baseline?
3. **"Produce codes somehow":** is deterministic **render** acceptable, or
   must the **DevJev unit itself** emit code tokens (trained generator)?
4. **Unit granularity:** one DevJev unit **per task family** + router, or one
   **mixture** unit? "Train more DevJev units" — per-family heads (measured)
   vs LoRA per family vs full small model per family?
5. **First very specific task (P1):** which narrow task family to simulate
   first? (Existing ready-made: `code-block-assemble` on the 71-pack corpus;
   or `code-decision` construct-choice; or `ltx-probe` param fill.)
6. **Gold source:** real packs + real commits + synthetic + strong-model-
   judge + **feedback**; held-out refresh; in-sample check; any licensing
   constraints on training corpus?
7. **Parameter schema:** adopt proposed typed schema (§4/§5); which knobs
   are **designer-allowed** vs **block-invariant** vs **DevJev-inferred**;
   secret policy; authority-key ban?
8. **Verifier scope:** which checks are **hard gates** vs advisory; sandbox
   execution; behavioral test requirements; human review gate placement;
   **third-verifier** rule.
9. **Capability spec format:** `devjev.spec.yml`; what's **mandatory
   measured** before listing a capability; versioning; who can promote.
10. **Designer tooling:** how does the designer read spec + emit requirement
    (schema-validated); agent vs human; conditions/note; escalation UX.
11. **Feedback loop:** what's logged; corpus growth; retraining cadence;
    **no-retune** enforcement; version bumps; **no in-sample leakage**.
12. **Gates/adoption:** reuse `watch/stop`, pre-registration, no-retune,
    guard=0, replay, non-degeneracy, held-out; what's the **promotion gate**
    to "DevJev can do X" in the spec? Any adoption path?
13. **JevTeam backend:** require **KNB-0822** real Jev API for Choice, or
    **declared jevos unit**, or trained DevJev unit, or local + deterministic
    fallback + escalation? Hosted cost vs local.
14. **Relationship to existing OPS-0825 (code-decision) & OPS-1325
    (composition lane):** extend/reuse vs new DevJev track; board/card?
15. **"more DevJev units" scale-out:** registry; per-family eval packs;
    shared encoder; mixture; routing; evaluation across units.
16. **Code output language/scope:** Python + shell (packs) first; other
    languages; full files vs blocks vs snippets; **executable** vs
    **non-executing** skeleton first.
17. **Safety:** no secrets; no authority keys; no network unless declared;
    sandbox; replay; human-in-loop; no auto-publish/spend; nothing irreversible.
18. **What's missing in your sketch** that we should add? (Renderer,
    verifier, parameter schema, feedback edge, gates, spec format,
    requirement schema, registry, escalation — is that the right completion?)

---

## 16. Relationship to existing artifacts (pointers)

- `ncm-code-blocks/README.md`, `LEARNING.md`, `ncm-code-blocks-external-ideas.md`
- `ncm-code-blocks/ncm-trained/packet-composition/` (+ `packs/`, `report.md`)
- `ncm-code-blocks/ncm-trained/packet-rolecond/`
- `ncm-code-blocks/ncm-trained/packet-heldout-gold/`
- `ncm-code-blocks/ncm-trained/packet-fair-baseline/`, `packet-rescore-normalized/`
- `ncm-code-blocks/ncm-trained/packet-review-20261225/review.md`
- `ncm-code-blocks/ncm-trained/packet-util-*`, `packet-pack-v2`, `packet-gpu`,
  `packet-supervised-tokenizer*`, `packet-kkmac-crosscheck`, `packet-variantb*`
- `ncm-code-blocks/ncm-trained/assemble_one.py`,
  `ncm-code-blocks/ncm-trained/composition_lane.py`,
  `ncm-code-blocks/structure_content.py`, `next_detail_order.py`,
  `shallow_ablation.py`, `bestofk.py`
- chaba `docs/kb/jev-code-decision.md` (OPS-0825; v1 + v2 + probes + phase-1)
- chaba `scripts/jev/code-decision.py`, `.agents/skills/code-decision/SKILL.md`,
  `scripts/jev/code-decision-corpus.jsonl`, `code-decision-eval.py`
- chaba `docs/kb/jevnest-kk-mac-capacity-procedure.md`,
  `docs/ssot/ssot.terminology.yml` (DevNest / JevTeam / JEV / JevNest),
  `docs/ssot/infrastructure/ssot.devnest-lanes.yml`
- chaba `docs/kb/devnest-capacity-aware-dispatch-procedure.md`
- `/home/tony/CascadeProjects/open-jev/` (`openjev`, one-pass scoring,
  `docs/design/per-task-finetuning-with-gemma.md`,
  `docs/design/one-pass-option-scoring.md`, `/v1/systemone`, `jevos` lane)
- `/home/tony/jev-student`, `/home/tony/jev-bench`, `/home/tony/CascadeProjects/open-jev`
- `ncm-code-blocks/official-ncm/`, `ncm-v2-fixed`, `packet-util-fix`

---

## 17. Proposed next steps (concrete, cheap first, pre-registered)

1. **Write `devjev.spec.yml` v0** + **requirement schema** + **parameter
   schema** (no model yet).
2. **Build deterministic renderer + verifier skeleton**; inject bad cases;
   prove verifier catches them; **clean replay**.
3. **P0 reproduce** composition lane on a quiet host; confirm numbers +
   replay + guard=0; **pre-register**.
4. **P1 first very specific simulated task family**; gold; **train first
   DevJev unit**; **pre-registered** floors; ECE; control; held-out; no
   retune; eval packet.
5. **P2 execute rendered artifact on DevNest sandbox**; verdict-on-failure;
   replay.
6. **P3 publish spec from measured packets**; run **designer loop** E2E.
7. **P4 expand families; train more units; router; JevTeam fallback;
   escalation.**
8. **P5 close feedback loop**; corpus growth; versioning; re-spec.
9. Keep **no adoption / no spend / no promotion** default; human review.

---

## 18. One-paragraph summary (for review)

**DevJev** is a proposed **JevTeam-fed DevNest sub-nest** (JevNest-style
branch; user's name **DevJev**) whose job is **code production from prepared,
versioned, typed code blocks**. The complete loop is: **(0)** publish a
**versioned capability spec** of what current DevJev can do; **(1)** **simulate
very specific tasks** per **task family** with gold choice + gold parameters,
negatives, held-out unseen split, **pre-registered** gates; **(2)** **train
DevJev unit(s)** — frozen local encoder + small per-task head or LoRA (or
role-conditioned MLP), **calibrated**, **one head per decision**, **clean
replay**, **no retune**, **no in-sample leak**; **(3)** re-publish spec;
**(4)** a **designer** writes a **requirement against the spec** (only allowed
blocks + **add parameters** + acceptance; out-of-spec flagged); **(5)** DevJev
**chooses blocks** (calibrated Choice, pruned shortlist), **fills typed
parameters**, a **deterministic renderer** materializes code, a **verifier**
(schema/compat/guard/static/behavioral/contract) gates it with **bounded retry
+ escalation**; **(6)** **DevNest** executes; **(7)** **feedback** (verdicts +
corrections + accepted outputs) grows the corpus, **retrains/versions** units,
**re-publishes spec**, and **scales to multiple tasks + more DevJev units**.
**Crucially, honest baseline = T0: DevJev does not write free-form code; it
assembles prepared blocks + correct parameters and a deterministic renderer
emits verified code.** Everything measured in this workspace supports the
*shape* (block choice + role→detail + deterministic compat + contract + clean
replay; e.g. +0.4167, F1 0.6765, produce 0.4545, held-out 0.5385) while
**NCM proper is retired**, **composition lane is bounded `watch`, not
promoted**, **contract ≠ executable**, **local choice is OOD-weak**, and
**no DevJev unit/spec exists yet**. This doc is **for review**; open questions
in §15; **no adoption, no spend.**
