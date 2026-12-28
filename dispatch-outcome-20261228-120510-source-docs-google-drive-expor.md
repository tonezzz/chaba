# Dispatch outcome — nestcode-research-corpus (OPS-3521)

Branch: `dispatch/20261228-120510-source-docs-google-drive-expor` (commit
`668e0ca83b7`, not pushed — dispatch closeout owns the merge).

## What was done

1. **Re-extracted all 7 source docs.** The `/tmp/gemini-exports/*.md`
   extracts were gone; pulled the `.docx` files from `gdrive:` via rclone
   (`Chaba_AI_Async_Communication/01_Inbox_From_AI/` for 4, Drive root for
   3) and unzipped `word/document.xml` → plain text. All 7 recovered;
   the Jev doc's comparison table was re-parsed cell-by-cell.

2. **`docs/kb/nestcode-research-corpus.md`** (new, ~200 lines) — one
   section per idea group with claim / source doc / credibility note /
   proposed eval hook, plus a provenance-and-credibility floor (these are
   Gemini *summary* exports, not transcripts — every model name and
   benchmark number is flagged as a lead to verify), a cross-asset map,
   and an open-verification-items list.

3. **`docs/ssot/infrastructure/ssot.nest-bench.yml`** — added a `nestcode`
   domain (chose the domain-entry option over a new `ssot.nestcode.yml`
   stub: the bench registry already exists, the sibling eval card
   OPS-3522 explicitly plans to register there, and it avoids touching
   the ssot registries). The domain carries corpus spec, planned scorer,
   eval home (`evals/nestcode/` + `scripts/bench/nestcode/`), an
   `ideas:` map of all 8 idea groups → status → evidence → next
   experiment, and a `verification_debt` note. Also added the KB doc to
   `related:`.

## Idea statuses assigned

| Idea | Status | Eval home pointer |
|---|---|---|
| pseudocode→code tools (Pseudo2Code, pseudoc, PseuToPy, OCR-Pseudocode-to-Python, Lex/Yacc) | reference | `evals/nestcode/tools/` optional arm |
| NCM coarse-to-fine stage-1 | eval'd — NCM proper rejected (OPS-1325 tokenizer collapse, retired 2026-11-30); hypothesis reframed as composition lane → candidate | `ncm-code-blocks/` packets; OPS-3522 stage-1 |
| SLM prompt strategies | candidate | prompt-arm ablation in nestcode suite |
| Rust model picks + compiler-in-loop | candidate | `evals/nestcode/rust/` arms × OPS-3522 metrics |
| BitNet b1.58 1.58-bit / 4GB CPU | candidate | bitnet.cpp unit (ansible) → `evals/nestcode/` arm |
| Laya 395M decision model | candidate | `scripts/bench/card-judgment/` scorer entity or stage-0 router |
| Jev vs Mammoth/Elephant (+Perplexity Decider, Nimble, Joey-1, Kev) | eval'd (Jev side live: jevos idc03:8017, jev-student, card-judgment T3 pass); open-weight alternatives candidate | card-judgment scorer entities; hosted arms need spend gate |
| CI/CD + static-analysis + test strategy | reference | maps to existing tier/packet/merge gates |

## Verification

- `python3 -c yaml.safe_load` on the edited SSOT: OK; `domains:` now
  lists `nestcode`.
- `node scripts/ssot-validate-all.mjs`: 11320 files, 0 errors (124s run).
- Pre-commit hooks (SSOT validation + ssot-optimize gate): passed.
- Card comms posted at start; final comms posted at end.

## spec_coverage

- item: "Write docs/kb/nestcode-research-corpus.md — one section per idea (pseudocode->code tools, NCM stage-1, SLM prompts, Rust+compiler-loop, BitNet, Laya, Jev vs Mammoth/Elephant); each entry: claim, source doc, credibility note, proposed eval hook"
  status: done
  note: docs/kb/nestcode-research-corpus.md — 8 sections covering all named ideas + the CI/CD doc; every entry has claim/source/credibility/eval-hook; CI/CD guide added as an 8th section since it was a distinct source doc.
- item: "Add ssot.nestcode.yml stub OR a nestcode domain entry in ssot.nest-bench.yml listing ideas -> status -> evidence -> next experiment"
  status: done
  note: domain entry added to docs/ssot/infrastructure/ssot.nest-bench.yml (chose entry over stub — registry already exists, OPS-3522 plans to register there); ideas map has status/evidence/next per idea.
- item: "Cross-link existing assets: ncm-code-blocks/ (OPS-1325), ssot.nest-training.yml loop, ssot.devnest-lanes.yml, evals/"
  status: done
  note: dedicated Cross-asset map section in the KB doc + related: link in the SSOT domain; each idea's eval hook names its concrete home.
- item: "Done when: kb doc committed + ssot entry merged; every idea has a status and a pointer to where its eval would live"
  status: partial
  note: kb doc + ssot entry committed on the dispatch branch (668e0ca83b7); "merged" happens at dispatch closeout, not by this session (no push per rails). Every idea has status + eval pointer.

## lessons

- Gemini Canvas "Output.md" docx exports are summary docs, not transcripts — catalog claims as leads; several 2026 model names (Mammoth-1, Elephant-1, Laya, BitRL, Kev) may be unverifiable syntheses and are flagged as verification debt rather than fact.
- docx text extraction: unzip word/document.xml and regex `<w:t>` per `<w:p>`; for tables, `<w:tc>` cell extraction needs the tcPr-stripped variant — the Jev comparison table only decoded cleanly cell-by-cell.
- rclone `gdrive:` remote on this host reaches the whole Drive; the "~/GoogleDrive/" paths in card specs map to Drive root or named folders — `rclone lsf --recursive --include` finds them fast.
- ssot.nest-bench.yml lives under docs/ssot/infrastructure/ (not docs/ssot/ root) — card spec paths can be slightly off; grep before assuming a file is missing.
- Flow-style YAML maps need a space after the key colon (`key: {…}`); `key:{…}` fails with "mapping values are not allowed here".
