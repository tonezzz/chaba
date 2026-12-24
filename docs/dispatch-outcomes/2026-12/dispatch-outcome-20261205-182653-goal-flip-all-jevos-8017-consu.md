# Dispatch outcome — jevos-consumer-flip-idc03 (2026-12-05 18:27 +07)

## Result: GATED — no changes made, stopped per spec

The card's hard gate was not met, so no flip, no SSOT edits, no unit changes were performed.

### Gate evaluation

1. **Prep card merged?** YES — `jevos-authority-flip-idc03-prep` is `column: done`, auto-merged `e3329ffc` at 2026-12-05 16:27 +07. Evidence doc: `docs/ssot/jobs/infrastructure/2026-12-05-jevos-idc03-authority-prep.yml`.
2. **>=24h clean dual-run soak?** NO — soak started ~2026-12-05 16:20 +07 (per the prep doc's `soak:` block); at check time (18:27 +07) only ~2h had elapsed. Required window ends ~2026-12-06 16:20 +07.

### Live spot-check (read-only, from con01)

Both jevos instances currently healthy — dual-run is live and clean so far:

- idc02 `http://100.123.163.11:8017/health` → 200 ready, model `jevos-v5`, fingerprint `d6c9958f…`
- idc03 `http://100.102.134.91:8017/health` → 200 ready, model `jevos-v5`, same fingerprint `d6c9958f…`

### Actions taken

- Posted gate-check comment to card `jevos-consumer-flip-idc03` via board-api (`POST /comment`) stating ineligibility, the soak math, and the earliest eligible re-dispatch window (~2026-12-06 16:20 +07).
- No repo changes; worktree diff is clean apart from this outcome file.

### How to verify / next step

- Re-dispatch this card after 2026-12-06 ~16:20 +07. At that point the flip itself follows `docs/ssot/jobs/infrastructure/2026-12-05-jev-relocation-eval.yml` `migration_plan_followup_card` phases 2-4: JEVOS_URL drop-ins + code-default change, jev-lane-probe retarget, SSOT declare-verify updates, surface verification, then idc02 jevos disable (keep unit + ~/jev-bench as 7d warm rollback).
- Soak evidence anchor: `soak:` block in `2026-12-05-jevos-idc03-authority-prep.yml` + live `/health` on both IPs + jev-lane-probe stats staying at baseline.

lessons:
- Gated dispatch cards can fire hours before their gate window — always check wall-clock vs the gate's stated duration (prep merged 16:27, soak needs 24h, dispatch fired 18:26 same day).
- Card comms timestamps are +07 local; dispatch worktree names embed local HHMMSS too — compare directly, don't convert.
- A cheap read-only dual-/health curl from any tailnet host is enough to confirm soak is live while waiting out the window.
