# OPS-1325 — review packet for 2026-12-25

Prepared 2026-11-30 from completed, pre-registered packets. No new runs, no key,
no GPU and no spend were used to prepare this packet. Card status: **in `lab`,
no adoption, no promotion**. A one-time scheduler task
(`1ea05fdc-d440-422e-8b2b-c70834b37bf5`) will reopen this review in the current
session at 09:00 Asia/Bangkok on 2026-12-25. Total paid spend across the whole investigation:
**$0.2837** of an approved $2.00 cap, from one frontier-baseline run; every
other experiment was $0.

## Executive summary

- **NCM proper is retired.** The corrected 250-update tokenizer reached 0.5260
  utilisation and 1.000 reconstruction on 2,000 unseen boards, missing the
  registered 0.55 margin gate. An aggressive coarse restart hit the coverage
  gates but destroyed reconstruction (0.57016) and was reverted. A final
  pre-registered 500-update run made utilisation **worse** (0.4010) with
  reconstruction intact, so the frozen decision retired the hypothesis.
  `ncm-v2-fixed` remains the best known tokenizer. This is a training-recipe
  failure, not a refutation of NCM: the official checkpoint scores 0.8073 on
  the same slice.
- **The composition lane is bounded, not validated for promotion.** It beat a
  local `qwen3:8b` glue arm by +0.4167 on 36 packs × 3 reps, and beat a pinned
  frontier arm by +0.5000 under an otherwise identical protocol. But the
  frontier arm missed the registered non-degeneracy floor (0.1389 < 0.30), and
  a normalized rescore left that unchanged. A pre-registered unseen-gold test
  showed about 0.10 of the lane's published rate was in-sample: the lane fell
  from 0.6389 to 0.5385, but still beat local by +0.3847 and frontier by
  +0.2308. The frontier arm rose to 0.2949, again just under the 0.30 floor,
  so no win claim is permitted.
- **No guard violations anywhere.** All replay checks passed with zero
  provider calls. Generated pack skeletons never set authority keys.

## Evidence timeline

| packet | date | key result | registered decision |
| --- | --- | --- | --- |
| `packet-util-compare/` | 2026-11-27 | official 0.7917 vs toy 0.0990 | collapse is a training-recipe failure |
| `packet-util-fix/` | 2026-11-27 | 0.5000 / 1.000 on 200 unseen | both gates passed, knife-edge |
| `packet-util-confirm/` | 2026-11-29 | 0.5260 / 1.000 on 2,000 unseen | 0.55 margin failed; stay parked |
| `packet-util-coarse/` | 2026-11-30 | 0.6250 util, 0.2500 coarse, recon 0.57016 | revert to `ncm-v2-fixed` |
| `packet-util-ext/` | 2026-11-30 | 0.4010 / 1.000 at 500 updates | **retire NCM proper** |
| `packet-composition/` | 2026-11-27 | 0.6389 lane vs 0.2222 local, +0.4167 | watch; no promotion |
| `packet-fair-baseline/` | 2026-11-30 | 0.6389 vs 0.1389 frontier, +0.5000 | inconclusive; no claim |
| `packet-rescore-normalized/` | 2026-11-30 | frontier still 0.1389; F1 0.3993 | inconclusive again |
| `packet-heldout-gold/` | 2026-11-30 | lane 0.5385, frontier 0.2949 | no win claim; advantage bounded |

## Established vs not established

**Established:** the official NCM tokenizer avoids collapse; our toy collapse
was caused by missing k-means init and dead-code restart; reconstruction can be
held at 1.000 with a repaired recipe; the composition lane's JevOS choice →
role-conditioned detail → deterministic compat architecture produces valid
contracts with zero guard violations and clean replay; the in-sample portion
of the lane's advantage is roughly 0.10, and the remaining advantage persists
on unseen gold records.

**Not established:** that the lane would beat a competent frontier baseline —
the frontier arm sits just below the registered competency floor under both
the original and normalized verifiers; that the lane is ready for promotion —
its absolute out-of-sample rate is 0.5385 against a narrow token verifier; that
NCM can generate the intended layered code blocks from our own training recipe;
that any generated pack is executable code — all pack skeletons are
deterministic, non-executing `pack.yml` files.

## Caveats worth carrying into the review

- Two verifier designs were tested, and both left the frontier arm near the
  same floor. A third verifier change would risk shopping for a favorable
  measure and must be pre-registered for both arms if ever attempted.
- `packet-heldout-gold`'s decision table omitted an explicit branch for
  frontier non-degeneracy failure; it was handled conservatively as no claim,
  and the registration was not edited after results were seen.
- The approved $2.00 cap was lowered from an initially registered $5.00 before
  any call. Cost is the registered token-rate estimate, not an invoice.
- All new files remain untracked in git across chaba and ada-ocb; they are
  intact in the filesystem and in the stable workspace.

## Board asks for 2026-12-25

1. Keep OPS-1325 in `lab`; do not promote the composition lane and do not
   reopen NCM proper under the current recipe.
2. Treat the composition lane as a reusable *pattern* (choice → conditioned
   detail → deterministic compat), not as a validated code generator.
3. If further evidence is wanted, pre-register one new question before any
   run — e.g. functional pack validity or selective composition from already
   recorded outputs — and require both arms to be scored under the same rule.
4. Any new frontier run needs explicit approval of model id and cap, plus a
   private key supplied on a secret card. No such approval is pending.

## Evidence index

- Stable workspace: `/home/tony/tony-projects/ncm-code-blocks/` (`README.md`,
  `LEARNING.md`, harnesses, checkpoints, all packets listed above).
- Canonical note: `/home/tony/CascadeProjects/chaba/docs/kb/ncm-code-blocks-learnings.md`.
- Cross-repo pointer: `ada-ocb/docs/kb/ncm-code-block-composer-pointer.md`.
- Machine-readable summary: `packet-review-20261225/evidence.json`.
