# Trading Skill-Gym — info catalog + usage evidence (2026-12-31)

Catalog of everything the DEV-2430 program has produced, where it
lives, and the verified evidence of whether the pieces are actually
being used. Compiled from origin/master + live state on tony-dell.

## 1. Program identity & governance

| item | where |
|---|---|
| master card | `trading-skill-gym-tools-for-clawbot-herm-2eef71` (DEV-2430) |
| protocol doc | `docs/kb/skill-gym.md` (194 lines — schema, ladder, sealed protocol) |
| reweighting card | `vi-score-reweight-evidence-based` (OPS-2441) |
| cost-realism fix | OPS-3297 (base cost 0.15% → 0.30% RT, PR #478) |
| parallel program | `experiments/trading-strategy-eval/` — price-based SET strategies, own registry + PIT discipline (neglect-liquidity retired on lookahead artifact 2026-12-14) |

## 2. Code assets (scripts/)

| asset | role | status |
|---|---|---|
| `vi-evaluate.py` | harness core — metrics contract, stats layer, regime/products spec, skill-registry merge, sealed-window auto-detect | active, evolved to v2 (PR #364) |
| `vi-skill-eval.py` | single-skill CLI evaluation (ladder stages 1-2) | active |
| `vi-skill-eval-door.py` | HTTP door — POST skill YAML → verdict JSON; single-flight; cannot produce sealed verdicts by design | deployed |
| `vi-eval-feedback.py` | monthly delta detector → board-api comments | in job chain |
| `vi-eval-commit.sh` | governed pathspec artifact commit+push | in job chain |
| `vi-variant-gen.py` / `vi-observer.py` | LLM variant generation + failure attribution (first slice-4 shape) | **superseded** by skill registry; observer never operationalized |
| `ansible/playbooks/vi-eval-run.yml` | actuator — prep/apply modes, verified end-to-end 2026-12-14 | available for dispatch runs |

## 3. Skills registry (skills/*.yml)

| skill | v | author_agent | created |
|---|---|---|---|
| dividend-owner | 1 | devin | 2026-12-15 |
| vi-v1-no-quality | 1 | devin | 2026-12-15 |
| vi-no-consistency | 1 | devin | 2026-12-16 |
| vi-reweight-b | 1 | devin | 2026-12-16 |

All four are devin-authored dogfood encodings of scoreboard findings.
**Zero skills authored by clawbot or hermes** — the target users have
not produced anything yet.

## 4. Data artifacts (gitignored, job-local on tony-dell)

| artifact | content |
|---|---|
| `data/vi-eval/panel-th.json` | PIT panel cache — 1421 rows, 79 syms × 18 quarterly dates |
| `data/vi-eval/sealed/sealed-2026-12-16.json` | sealed-OOS artifact (the only one) |
| `data/vi-eval/sealed-audit.jsonl` | audit trail — 1 entry, correct job-cgroup provenance |
| `data/vi-eval/door-logs/` | door verdicts — **exactly 1** (see §6) |
| `data/vi-backtest/{timeseries,bars}` | upstream Yahoo caches shared with vi-paper/vi-backtest |

## 5. Committed reports (docs/reports/)

- `vi-eval-2026-12-14/16/28.{md,json}` — monthly scoreboards; the 12-16
  artifact proves the scheduled cadence fires unattended
- `vi-eval-cand-2026-12-15.json` — candidate reweighting eval (OPS-2441 input)
- `vi-eval-skills/` — **does not exist**: the observer loop never ran
  for real, so the generator has no negative-knowledge feedback

## 6. Usage evidence — the honest verdict

| question | evidence | verdict |
|---|---|---|
| Does the cadence run unattended? | vi-eval-2026-12-16 artifact exists; sealed audit entry 2026-12-16T00:33 job-cgroup provenance | ✅ YES |
| Is the HTTP door up? | `vi-skill-eval-door.service` active on tony-dell since 2026-12-25 | ✅ running |
| Has any agent used the door? | door-logs contains exactly ONE verdict — dividend-owner dogfood eval 2026-12-16 02:02 by the builder dispatch | ❌ **no external use ever** |
| Have clawbot/hermes authored skills? | all 4 skills `author_agent: devin` | ❌ NO |
| Does the learning loop close? | no observer output, no generation since 12-14 test variants | ❌ OPEN |
| Sealed-OOS producing truth? | sealed-2026-12-16.json, 17 strategies × 8 sealed dates | ✅ YES |

**Bottom line: the infrastructure is built, deployed, and the cadence
produces real artifacts — but the agents it was built for have never
walked through the door. The gym is open; nobody is training in it.**

## 7. The numbers worth knowing (sealed window 2024-12-31..2026-09-30,
   strategies never tuned on these dates — first true out-of-sample read)

| strategy | sealed IC12 | verdict |
|---|---|---|
| valuation-only | **0.329** | strongest OOS |
| vi-v1-no-quality / skill-vi-v1-no-quality | 0.326 | removal of quality pillars confirmed OOS |
| dividend-owner | 0.256 | tuning-window leader HOLDS UP OOS — rare and valuable |
| skill-vi-reweight-b | 0.240 | reweighting direction supported |
| skill-vi-no-consistency | 0.163 | positive OOS |
| vi-v1 (production) | 0.120 | survives but dominated by alternatives |
| balance-sheet-only | 0.044 | weak |
| low-vol | 0.038 | ~noise |
| random-control | 0.003 | null validates the harness |
| mom-12-1 / mom-6-1 | −0.074 / −0.071 | momentum dead OOS — regime claim confirmed |
| consistency-only | −0.085 | negative confirmed OOS |
| quality-profitability | −0.070 | negative OOS |

Decision-relevant synthesis: OOS evidence supports (a) removing
quality/consistency pillars from production vi-score, (b) valuation +
dividend-owner as the core edge carriers. vi-v1-no-quality roughly
TRIPLES production vi-v1's OOS IC (0.326 vs 0.120).

## 8. Gaps (next work, in priority order)

1. **Agent adoption** — the door is undocumented in clawbot/hermes's
   own tool surfaces; they need the endpoint + a usage example in
   their system context, or a bridge job that feeds them periodic
   "gym assignments".
2. **Observer loop** — `vi-observer.py` never operationalized; without
   it, no negative-knowledge accumulation.
3. **sealed verdicts consumption** — sealed artifact exists but no
   report surface compares tuning-vs-sealed per skill (overfitting
   gap measurement).
4. **vi-eval-skills/ directory absent** — skill notes never persisted.
