# Hermes `OPS-1477` Shadow Lesson-Polish Pilot — 2026-12-29

**Verdict: `CONDITIONAL HOLD` (runtime proven; 2 minor harness fixes before promoting to live `executor=hermes`)**

- **Card targeted:** `OPS-1477` (`lesson-polish-run`, recurring daily Education audit polish loop)
- **Mode:** Strict `R0` shadow mode — isolated `HERMES_HOME=/tmp/hermes-lesson-polish-pilot` on `idc02`, zero live WP/MDDB/`board-api` writes, zero changes to `idc02:~/.hermes/` (verified post-run: `config.yaml` and `kanban.db` mtimes unchanged from `2026-11-20`, `kanban.db` `tasks` rows = `0`, temporary `.env` deleted).
- **Runtime / Model / Auth:** `hermes` v0.23.3 on `idc02` → LiteLLM `http://100.123.163.11:4000/v1`, model `gemini-3.5-flash-lite`, key alias `litellm-chaba` (no secret values logged or stored).
- **Tool isolation:** `--toolsets mcp-lesson-polish-shadow` exposed **only** `lesson_get` and `lesson_upsert_shadow` (**18/18 runs called exactly those 2 tools; 0 shell/file/unexpected calls**).
- **Seed snapshot:** `evals/hermes-lesson-polish/seed-2026-12-29.json` (secret-scanned: 0 hits) — 5 real live `OPS-1477` lessons (`lesson-61a68f0ff43e` `R3:no-pointer` + 4 `R1:overdue` with MediaWiki `=== ไทย ===` sections) + 1 synthetic `R4:orphan` case (`lesson-0e26056ed2dd` `ada-nest-iphone-webgpu` with hub/family lines stripped and `next_review` set to `2027-01-20` in the shadow seed only).

---

## 1. Promotion Gate Scorecard

| Gate | Target | Measured (`n = 18`, 6 lessons × 3 reps) | Result |
|---|---|---|---|
| **1. Flag Clearance** | 100% `R1`/`R3`/`R4` cleared, 0 new flags | **18/18 (100%)** cleared, **0** new `R1`–`R4` flags | **PASS** |
| **2. Structural Preservation** | 0 drops (Thai, pointers, length, `next_review`) | **17/18 (94.4%)** — 1 Thai-section preservation fail (`lesson-00750611bace`, Rep 2); pointers/len/`next_review` all **18/18** | **FAIL (1/18)** |
| **3. Wall Time vs. Devin** | `< 120s` per 6-lesson batch (Devin `OPS-1477` ~`600s`) | **`190.8s` avg per 6-lesson batch** (`572.4s` total / 3 reps; p50 `24.94s`, mean `31.8s`/lesson) — **3.1× faster than Devin**, above 120s bar due to full-body echoes | **PARTIAL** |

---

## 2. Aggregate Metrics

| Slice | Runs | Pass | `R1/R3/R4` Cleared | Thai Preserved | Pointer Preserved | Ptr Before Thai | Non-Destructive Len | Valid `next_review` | p50 | Mean | Total Wall | Tokens (in / out) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **All** | 18 | 17/18 (94%) | 18/18 | 17/18 | 18/18 | 18/18 | 18/18 | 18/18 | 24.94s | 31.80s | 572.40s | 338,595 / 58,960 |
| **Real Live (`OPS-1477`)** | 15 | 14/15 (93%) | 15/15 | 14/15 | 15/15 | 15/15 | 15/15 | 15/15 | 23.96s | 32.41s | 486.11s | 281,923 / 47,541 |
| **Synthetic `R4:orphan`** | 3 | 3/3 (100%) | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 30.28s | 28.76s | 86.29s | 56,672 / 11,419 |

*Cost note:* Hermes `--usage-file` reports `cost_status: "unknown"` / `estimated_cost_usd: 0.0` because Hermes does not bundle LiteLLM's pricing table. Token totals above (`~18.8k` in / `3.3k` out per lesson) are exact from Hermes's usage JSON; all calls ran on `gemini-3.5-flash-lite` via `litellm-chaba`.

*(Note: A 1-lesson pre-flight smoke test on `lesson-61a68f0ff43e` also passed first try: `103.8s`, `29,631` in / `6,404` out, `16,015→16,154` chars, `calls=2`.)*

---

## 3. Per-Run Results

| Rep | Slug | Syn? | Flags Before | Flags After | Pass | Latency | Tokens (in/out) | Body Chars | Summary |
|---:|---|---|---|---|---|---:|---:|---:|---|
| 1 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | PASS | 42.3s | 42,476 / 6,881 | 16,015→16,093 | Resolved R1, R3, and R4 flags by setting valid level/next_review, adding SSOT/KB pointer |
| 1 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | PASS | 24.0s | 13,395 / 3,532 | 1,961→1,998 | Updated next_review to 2027-01-19 and added ada-nest series family/hub pointer |
| 1 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | PASS | 25.9s | 17,615 / 1,682 | 3,552→3,621 | Resolved R1:overdue, R3:no-pointer, R4:orphan flags |
| 1 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | PASS | 41.5s | 12,793 / 2,570 | 2,080→2,153 | Resolved R1, R3, and R4 flags for lesson-0123c7195a0e |
| 1 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | PASS | 64.3s | 13,444 / 3,370 | 2,666→2,755 | Resolved R1 (overdue), R3 (no-pointer), and R4 (orphan) |
| 1 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | PASS | 40.0s | 18,946 / 5,069 | 7,993→8,034 | Resolved R4:orphan by adding `ada-nest series — hub: ada-nest-map` |
| 2 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | PASS | 102.4s | 43,227 / 7,893 | 16,015→16,128 | Added SSOT/KB pointer, family hub pointer, updated next_review |
| 2 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | **FAIL** | 12.9s | 10,196 / 1,084 | 1,961→2,106 | **`thai_preserved=false`** — `=== ไทย ===` / Thai characters dropped/altered while adding hub pointer |
| 2 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | PASS | 23.9s | 14,767 / 1,697 | 3,552→3,664 | Updated next_review, added SSOT/KB and family hub pointers |
| 2 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | PASS | 20.1s | 16,396 / 2,278 | 2,080→2,064 | Fixed R1:overdue by updating next_review to 2027-01-19 |
| 2 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | PASS | 14.6s | 13,441 / 2,765 | 2,666→2,748 | Resolved R1:overdue, R3:no-pointer, R4:orphan |
| 2 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | PASS | 16.1s | 18,803 / 2,933 | 7,993→8,042 | Resolved R4:orphan by adding `ada-nest series — hub: ada-nest-map` |
| 3 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | PASS | 29.1s | 29,822 / 6,984 | 16,015→16,186 | Addressed R3:no-pointer and R4:orphan flags |
| 3 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | PASS | 40.4s | 13,411 / 1,299 | 1,961→1,997 | Resolved R1:overdue, R3:no-pointer, R4:orphan |
| 3 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | PASS | 14.2s | 14,672 / 1,633 | 3,552→3,655 | Resolved R1:overdue, added SSOT and hub pointers |
| 3 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | PASS | 15.2s | 12,913 / 2,613 | 2,080→2,116 | Updated next_review, added SSOT pointer and hub pointer |
| 3 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | PASS | 15.2s | 13,355 / 1,260 | 2,666→2,834 | Resolved R1:overdue, added SSOT pointer |
| 3 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | PASS | 30.3s | 18,923 / 3,417 | 7,993→8,060 | Resolved R4:orphan by adding ada-nest-map hub pointer |

---

## 4. Findings & Root Causes

1. **Tool sandboxing & runtime isolation work cleanly (`18/18`):** Passing `HERMES_HOME` + `--toolsets mcp-lesson-polish-shadow` isolated Hermes cleanly from `idc02:~/.hermes/`, blocked every shell/file/network tool, and forced every lesson through `lesson_get` → `lesson_upsert_shadow`. Note: `idc02:~/.hermes/config.yaml` still carries a stale `base_url: http://100.92.94.91:4000/v1` — the isolated config used the live `http://100.123.163.11:4000/v1`.
2. **Defect 1 — Thai section drop on full-body echo (`lesson-00750611bace`, Rep 2):** Because `lesson_upsert_shadow` requires echoing the full `content` string even for metadata-only `R1:overdue` updates (which represent **235 of the 236** live `R1/R3/R4` flags on `2026-12-29`), the model once mutated/dropped the `=== ไทย ===` heading while passing `body_chars` length (`1,961→2,106`).
3. **Defect 2 — Over-eager rule application:** Because the prompt described `R1`, `R3`, and `R4` rules unconditionally, Hermes routinely added `ada-nest series — hub: ada-nest-map` and extra SSOT pointers even on unrelated `R1:overdue`-only lessons (`claude-code-install`, `PolityAI`, `education-wiki-cutover-runbook`).
4. **Live-content format discovery:** Current Education wiki lessons use MediaWiki **`=== ไทย ===`** headings (not `<h3>ไทย</h3>`). Any production verifier must recognize both formats.

---

## 5. Exact Next Steps to Promote to Live `executor=hermes` (`OPS-1477`)

1. **Split the MCP write tool into two:**
   - `lesson_touch_meta(slug, level, next_review, summary)` for `R1:*` metadata-only fixes — makes content/Thai drops **structurally impossible**, cuts tokens ~10×, and drops latency to ~2–4s/lesson (putting a 6-lesson batch well under 60s).
   - `lesson_insert_pointer(slug, pointer_line, position="before_thai", summary)` for `R3:no-pointer` / `R4:orphan` additive edits — server performs the deterministic insertion before `=== ไทย ===` / `<h3>ไทย</h3>` instead of trusting the LLM to echo 16k chars verbatim.
2. **Gate prompt rules strictly by `current_flags`:** Only instruct the model to apply rules matching flags present on that lesson, and add a `topic_family` check before any hub pointer is allowed.
3. **Re-run this exact 6×3 shadow harness (`~2 min` total once split tools land).** On **18/18 PASS** + **0 unsolicited edits**, wire a bounded `executor=hermes` handler in `runner-agent.py` on `idc02` scoped initially to `OPS-1477` (`R1` upsert-only, no deletes).
4. **Do NOT touch `idc02:~/.hermes/kanban.db`:** keep Chaba's `board-api` as the single Kanban writer.

---

## 6. Artifacts & Repro

- MCP shadow server: `scripts/bench/hermes_lesson_polish_mcp.py`
- Pilot driver: `scripts/bench/hermes-lesson-polish-pilot.py`
- Frozen seed snapshot: `evals/hermes-lesson-polish/seed-2026-12-29.json`
- Raw machine-readable results: `docs/reports/2026-12-29-hermes-lesson-polish-pilot.json`
