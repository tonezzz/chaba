# Hermes OPS-1477 Shadow Lesson-Polish Pilot (v2 Surgical) — 2026-12-29

**Verdict: `GO` — All 3 promotion gates passed (`18/18` PASS, `0` Thai drops, `0` unsolicited edits, `51.53s` avg per 6-lesson batch).**

| Metric | v1 (full-body echo) | **v2 (surgical tools + flag-gated prompt)** | Change |
|---|---:|---:|---:|
| **Pass rate (`n = 18`)** | 17/18 (94.4%) | **18/18 (100%)** | +1 fixed (0 fails) |
| **`R1/R3/R4` cleared** | 18/18 | **18/18 (100%)** | 100% |
| **No unsolicited body edit** | Failed on R1-only | **18/18 (100%)** | Byte-exact bodies on 12/12 `R1` runs |
| **Thai preserved** | 17/18 (1 drop) | **18/18 (100%)** | Structurally impossible on `R1` |
| **p50 latency / lesson** | 24.94s | **8.01s** | **3.1× faster** |
| **6-lesson batch avg wall** | 190.8s | **51.53s** | **3.7× faster (11.6× vs Devin ~600s)** |
| **Tokens (in / out, 18 runs)** | 338,595 / 58,960 | **236,970 / 9,695** | **-30% in / -84% out (6.1×)** |

- **Mode:** `R0` shadow-only v2 (`lesson_touch_meta` + `lesson_insert_pointer`, isolated `HERMES_HOME=/tmp/hermes-lesson-polish-pilot`)
- **Host / Model / Key alias:** `idc02` / `gemini-3.5-flash-lite` via `http://100.123.163.11:4000/v1` (`litellm-chaba`)
- **Toolset filter:** `mcp-lesson-polish-shadow`
- **Reps:** `3` · **Lessons:** `6` (5 real live + 1 synthetic `R4:orphan`)
- **Total wall:** `154.58s` (`51.53s` avg per batch) · **Tokens in/out:** `236970 / 9695`

## Summary

| Slice | Runs | Pass | `R1/R3/R4` Cleared | No Unsolicited Edit | Thai Preserved | Pointer Preserved | Ptr Before Thai | Non-Destructive Len | Valid `next_review` | p50 | Total Wall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **All** | 18 | 18/18 (100%) | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 | 8.01s | 154.58s |
| **Real Live (OPS-1477)** | 15 | 15/15 (100%) | 15/15 | 15/15 | 15/15 | 15/15 | 15/15 | 15/15 | 15/15 | 8.21s | 134.1s |
| **Synthetic R4:orphan** | 3 | 3/3 (100%) | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 6.69s | 20.48s |

## Per-Run Results

| Rep | Slug | Syn? | Flags Before | Flags After | Tools Called | Pass | Latency | Tokens (in/out) | Body Chars | Summary / Error |
|---:|---|---|---|---|---|---|---:|---:|---:|---|
| 1 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | `lesson_get,lesson_insert_pointer` | PASS | 10.3s | 13820/742 | 16015→16103 | Inserted SSOT pointer before Thai section. |
| 1 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 10.9s | 11784/592 | 1961→1961 | Updated next_review to 2027-01-19 due to R1:overdue |
| 1 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 8.0s | 12646/552 | 3552→3552 | Updated next_review for R1:overdue resolution |
| 1 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 8.2s | 11453/533 | 2080→2080 | Updated next_review to 2027-01-19 per R1:overdue |
| 1 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 9.8s | 11731/651 | 2666→2666 | Updated next_review to 2027-01-19 per R1:overdue |
| 1 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | `lesson_get,lesson_insert_pointer` | PASS | 6.4s | 10064/480 | 7993→8031 | insert family hub pointer for orphan resolution |
| 2 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | `lesson_get,lesson_insert_pointer` | PASS | 6.6s | 13819/596 | 16015→16103 | Inserted SSOT pointer before Thai content |
| 2 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 9.4s | 11783/501 | 1961→1961 | Updated next_review to 2027-01-19 per R1:overdue |
| 2 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 8.0s | 12646/591 | 3552→3552 | update next_review due to R1:overdue |
| 2 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 10.9s | 11453/678 | 2080→2080 | Updated next_review to 2027-01-19 per R1:overdue |
| 2 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 12.8s | 14533/518 | 2666→2666 | Resolved R1:overdue by updating next_review to 2027-01-19 |
| 2 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | `lesson_get,lesson_insert_pointer` | PASS | 6.7s | 12866/226 | 7993→8031 | Inserted family hub pointer before thai section |
| 3 | `lesson-61a68f0ff43e` | no | `R3:no-pointer,R5:consider-thai` | `R5:consider-thai` | `lesson_get,lesson_insert_pointer` | PASS | 7.7s | 22844/647 | 16015→16103 | Inserted SSOT/KB pointer line for R3:no-pointer. |
| 3 | `lesson-00750611bace` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 9.2s | 11783/596 | 1961→1961 | Updated next_review to 2027-01-19 for R1:overdue |
| 3 | `lesson-021a96fe34da` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 7.5s | 12661/484 | 3552→3552 | Resolved R1:overdue by touching metadata and setting next_review to 2027-01-19 |
| 3 | `lesson-0123c7195a0e` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 7.2s | 11453/509 | 2080→2080 | Updated next_review to 2027-01-19 per R1:overdue |
| 3 | `lesson-01ce25840fd0` | no | `R1:overdue` | `CLEAN` | `lesson_get,lesson_touch_meta` | PASS | 7.6s | 11731/558 | 2666→2666 | Updated next_review to 2027-01-19 per R1:overdue |
| 3 | `lesson-0e26056ed2dd` | yes | `R4:orphan` | `CLEAN` | `lesson_get,lesson_insert_pointer` | PASS | 7.4s | 17900/241 | 7993→8031 | Added family hub pointer ada-nest series — hub: ada-nest-map |
