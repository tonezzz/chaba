# Kanban Processing Lanes Restructure Plan (2026-12-31)

Canonical planning & baseline reference for the Kanban processing lanes restructure executed from `tony-dell`.

## 1. Live Baseline Snapshot (2026-12-31)

- **Queue state:** `63` queued cards / `0` active runs across all 8 hosts.
  - `21` `lane=devin` (default)
  - `18` `free_lane + executor=devin` (`KNB-2301` leak banner; `1` in `review`, `17` in `backlog`)
  - `13` `executor=opencode` (`11` in `backlog` with `model=litellm/or-free-nemotron-ultra` and no `lane_envelope` -> deadlocked; `2` in `review`)
  - `6` `lane=codemod` (`script`)
  - `3` `executor=claude` (billing-dead; `8` failed + `3` queued in backlog)
  - `2` bare `executor=devin`
  - `0` `executor=antigravity`
- **Idle backlog:** `113` unclassified/idle cards.
- **7-day `done` throughput (`updated >= 2026-12-24`):**
  - `devin`: 577 (89%) — `daily_cap=22`/day, `87,536` `denied_daily_cap` hits today, `6–18` 429s/day decaying `effective_cap: 3 -> 1`
  - `claude`: 31 (5%) — exhausted credits (`billing_hold`)
  - `opencode`: 21 (3%) — S3 read-only/report pool
  - `codemod` (`script`): 12 (2%)
  - `kk_mac_local`: 3 (0.5%) — `kk-mac` claim-denied since 2026-12-29
  - `antigravity`: 0 — live on `tony-dell` only prior to auto-route

### Root Cause of the 18 `free_lane + executor=devin` Cards
1. **9 `report_triage` cards rejected by `ops-readonly`** (`SYS-3759` *(review)*, `OPS-3692`, `OPS-3733`, `OPS-2935`, `MEM-3684`, `MEM-3683`, `OPS-2641`, `KNB-2858`, `OPS-2681`): `_lane_envelope_plan()` hardcoded `ops-readonly` (no `class_map` for `report_triage`) instead of `ops-bounded-report` -> `task-class-rejected` -> `lane_envelope_fallback()` pinned `executor=devin` while leaving `lane=free_lane` intact and omitting `executor_source="queue"`.
2. **9 broad keyword hits + mutation/code veto** (`KNB-3778`, `DEV-3779`, `KNB-3792`, `AUD-3734`, `AUD-3782`, `KNB-3643`, `OPS-2975`, `OPS-3725`, `ADA-3238`): rejected by `_lane_envelope_plan()` for `mutating-intent`/`code-intent`/`task-class-rejected`, fell back to `executor=devin` without clearing `lane=free_lane`.

### 3 Zombie `column=review` Cards in `/queue`
- `SYS-3759`, `OPS-3768`, `OPS-3765` still carried `action.status=queued` after moving to `review`.

## 2. Target 4-Tier Lane Architecture

| Tier | Work Class | Primary Executor(s) | Cost / Constraint | Target Share |
| :--- | :--- | :--- | :--- | :---: |
| **T0 — Deterministic** | Pattern-lib transforms, mechanical SSOT/config flips, deterministic host checks | `script` (`codemod`) | $0, <10s, bypasses CPU load gate | ~10% |
| **T1 — Bounded Read-Only & Reports** | `report_triage`, `read_only`, audits, digests, doc drafts, research Q&A | `opencode` (S3 staged pool), `nlm_batch`, `kk_mac_local` *(when online)* | ~$0 (LiteLLM free / NLM Pro / Ollama) | ~25–30% |
| **T2 — Bounded Code Fixes & Verifiable Work** | Single-repo `repo_fix` (with verify cmd), tests, script/Ansible edits, `verify_only`, OpenCode spillover | **`antigravity`** (BYOK Gemini Flash/Hydrogen) | Low BYOK Gemini API cost, zero Devin cap | ~40–45% |
| **T3 — Frontier / Multi-Step** | Cross-repo wiring, complex infra debugging, `R3` ops, T2 escalations | **`devin`** *(protected)*, `claude` *(when funded & unbraked)*, `paid_frontier` *(explicit `paid_approved`)* | Scarce Devin quota / frontier tokens | ~15–20% |

## 3. Target Fleet Slot & Role Matrix

| Host | Role | Target `runner_cap` / `max_load_pc` | Enabled Lanes |
| :--- | :--- | :---: | :--- |
| `con01` | Always-on VPS workhorse | `4` / `1.6` *(current `3` / `1.6`)* | `script`, `opencode`, `antigravity` *(deferred)*, `devin` |
| `idc02` | Always-on heavy server | `4` / `1.5` *(current `3` / `1.5`)* | `script`, `opencode`, `antigravity` *(deferred)*, `devin` |
| `tony-omen` | Always-on GPU/workstation | `3` / `0.9` *(current `3` / `0.8`)* | `script`, `opencode`, `antigravity` *(deferred)*, `devin`, `nlm_batch` |
| `tony-dell` | Interactive workstation + controller | `2` / `1.0` *(bumped from `0.7`)* | `script`, `opencode`, `antigravity`, `nlm_batch` |
| `tony-macbook` | Portable Mac burst | `3` / `1.0` *(current `4` / `1.0`)* | `script`, `antigravity` *(deferred)* |
| `mn01` | Portable opportunistic | `1` / `0.75` | `script`, `opencode`, `antigravity` *(deferred)* |
| `idc03` | Control plane (`board-api` + writer) | `1` / `0.7` | `script` / `target_host=idc03` |
| `kk-mac` | Dedicated local Ollama (when re-enabled) | `2` / `1.2` | `kk_mac_local` only (deferral spam suppressed) |

## 4. Deferred Follow-Ups (Operator Input / Provisioning)

- Dedicated billed Gemini API key (`~/.config/secrets/agy-gemini.env`) decoupled from `ada-pi-pwa.env` with GCP spend alert/cap + Ansible vault distribution.
- Multi-host unmodified `agy` CLI install + `AGY_LANES=1` drop-in on `con01`, `idc02`, `tony-omen` (and optionally `tony-macbook`).
- Claude billing decision: pause/brake (diverting to `antigravity`) vs fund alongside `antigravity`.
- Fleet slot bumps (`con01`/`idc02` `runner_cap: 3 -> 4`, `tony-omen` `max_load_pc: 0.8 -> 0.9`, `idc03` script-only specialization).
- Automated weekly 7d/30d lane scorecard replacing stale `docs/reports/lane-savings-2026-10.md`.
