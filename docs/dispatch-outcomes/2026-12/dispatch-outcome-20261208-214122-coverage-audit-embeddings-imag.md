# dispatch-outcome — colab-t4-next-jobs coverage audit (pass 8)

## What changed

Commit `ccdb986ff52` on `dispatch/20261208-214122-coverage-audit-embeddings-imag` (worktree only, not pushed):

- `scripts/colab/packs/vlm-caption-probe/pack.yml` — NEW pack, staged to
  `gdrive:ada-nest/packs/vlm-caption-probe/`. Qwen2.5-VL-7B-Instruct in
  bnb nf4-4bit (T4 16GB can't hold bf16; pins transformers 4.51.3 +
  bitsandbytes 0.50.2 per the cuda130 lesson) captions the doc-pilot
  `review/v3-assets/` NASA stills + ship/cockpit plates in EN and TH →
  `out/captions.{json,md}`.
- `scripts/colab/packs/thai-ocr-bench/` — NEW CPU pack (gpu_gb 0,
  fleet-runnable), staged to Drive. No scanned Thai fixtures exist, so
  it renders 29 synthetic Thai "documents" (`inputs/corpus.yml`: the 10
  voice-bench th transcripts + digits/price/date/mixed-EN/long-line
  cases) with Sarabun (google/fonts, fetched in prep) at 34/48px,
  OCRs via tesseract `tha+eng`, scores CER. Also OCRs the one real doc
  on the store (`ada-documents` receipt png) unscored.
- `scripts/colab/colab-lane-doctor.sh` — NEW executable. Read-only
  prereq checker automating `docs/kb/colab-t4-connect-lane.md`:
  keyring lock (busctl), playlive-chrome unit + CDP :9228, colab /
  accounts.google.com tab detection, playlived :9231, connect unit +
  last state event, Drive auto-queue marker. `--json`, `--deep`,
  non-zero exit on FAIL.
- `docs/ssot/jobs/devnest/2026-12-08-colab-t4-next-jobs-coverage-packs.yml`
  — job trail with per-item coverage status.

## Coverage status vs spec

| spec item | state |
|---|---|
| 1. Thai ASR bench | DONE prior pass — `thai-asr-bench` pack submitted 2026-12-07 (faster-whisper large-v3, CER vs manifest) |
| 2. VLM caption probe | STAGED this pass (`vlm-caption-probe`) |
| 3. Embedding bake-off | Already carded separately: `colab-embed-bakeoff-thai` (BEN-2062, backlog) — not duplicated |
| 4. Thai OCR bench | STAGED this pass (`thai-ocr-bench`) |
| lane doctor script | DONE — `colab-lane-doctor.sh` |
| img-gen-bench-t4 | Still blocked: needs Colab high-RAM runtime (pass-7 finding, carded) |

## Result / how to verify

- `rclone lsf gdrive:ada-nest/packs/vlm-caption-probe/` → `pack.yml`;
  `.../thai-ocr-bench/` → `pack.yml` + `inputs/corpus.yml`.
- Both passed `nest-pack-submit.py` validation and were pushed from
  mn01 (rclone `gdrive:` works here — the "dell/canonical" note in the
  script docstring is advisory, not a hard requirement).
- Packs are discovered on the next queue-runner boot (packs scan once
  at launch) — results land at `packs/<name>/out/` on Drive.
- `scripts/colab/colab-lane-doctor.sh` ran on mn01: correctly reports
  FAIL for keyring/chrome/CDP (lane lives on tony-macbook) — exit 1.
- Card comms posted (progress + final). No `pipeline: ci` on the card.

lessons:
- nest-pack-submit "dell/con01 canonical" is advisory — mn01's rclone gdrive: remote stages packs fine.
- YAML literal blocks (`run: |`, `prep: |`) break if a `\`-continued line lands at column 0 — keep continuation lines indented or single-line the command.
- Pack `artifacts:` globs must match a non-empty file for done-marking — always write probe outputs even when the fetch is absent.
- curl `-w '%{http_code}'` prints `000` on connect failure AND `|| echo` appends a second code — capture once, no fallback echo.
- bge-m3 is already MDDB's default embed model (/v1/embedding-configs) — "bake-off vs current" specs may be stale; check live config before building.
