# Bot, Agent & Pilot Catalog — Real Kanban Card Processing Assessment

**Date:** 2026-12-28 *(refreshed 2026-12-30 — delta in §1; 2027-01-01 Hermes live promotion below)*

## 2027-01-01 Live Promotion Update (`hermesbot` → `lanes.hermes`)

- **`hermesbot` is now live in production on `idc02`** for `OPS-1477` (`lesson-polish-run`), replacing Devin on that recurring card.
- **PR trail:** `#531` (catalog baseline), `#604` (pilots v1 17/18 → v2 18/18 + `executor=hermes` wiring + shadow canary), `#615` (`taskdir/exit_code` closeout persistence), `#617` (`merge-sweep` non-git skip), `#620` (live `OPS-1477` cutover, `rt_launch` env propagation, `/lesson` `format=wikitext` + `no_th=true`, `runner_lane_only` Ansible selector), `#702` (default `--max-lessons` `10` → `30`).
- **Live proof:** shadow canaries `OPS-3822` & `OPS-3829` both passed `1/1` (`exit_code=0`, `done`); first live production run `OPS-3910` (`2027-01-01 07:45`) cleared **`10/10`** `R1:overdue` lessons to `CLEAN` in `live-upsert` mode (median `9.2s`/lesson, spot-checked `lesson-049482bc8bc7`: `thai_count=1`, `flags=[]`).
- **Operations guide:** `docs/kb/hermes-lesson-polish-lane.md` (indexed in MDDB `kb-operations`). `clawbot`, `cline-kanban`, `copilot --acp`, `open-swe`, and `openmausbot` remain unchanged.  
**Branch:** `feat/bot-kanban-catalog-assessment`  
**Scope:** Fleet-wide catalog of live Kanban executors, decision-plane routers, assistant/lifecycle bots, and pilot/evaluated external bots (`clawbot`/OpenClaw, `hermesbot`/Hermes Agent, `cline-kanban`, `copilot --acp`, `open-swe`, `openmausbot`), evaluated against Chaba's live Kanban workload and single-writer execution rails.  
**Related SSOT:** `docs/ssot/infrastructure/ssot.devnest-lanes.yml`, `docs/ssot/kanban/ssot.kanban.yml`, `docs/ssot/infrastructure/ssot.ada-participation.yml`, `docs/kb/cheap-agent-cascade.md`, `docs/kb/opencode-lane-model-notes.md`.

---

## 1. Executive Verdict

**The bottleneck on real Kanban cards is not a lack of bots — it is missing card contracts, `timer-alert` backlog noise, and cheap-lane closeout/model-routing reliability.**

- On the live `board-api` snapshot (`2026-12-28`, `709` live cards), **`0/324` backlog cards** carry structured `verify:`, `expected_goals`, or `recoverability:`, and **`108/324` (33%)** are auto-generated `timer-alert` / `by:timer-sentinel` cards.
- Across the last 30 days (`n = 2,955` cards touched across live + archive), **real Kanban card execution is already handled by Chaba's native executor fleet** (`devin`, `claude`, `opencode`, `kk_mac_local`, `script`/`codemod`, `nlm_batch`).
- **`clawbot` (OpenClaw)** and **`hermesbot` (Hermes Agent)** both have **active pilots on `idc02` today** under `edu-agent-benchmark` — both just hit **65/65, F1=1.00** on the 13-task mock lesson-store benchmark — **but neither is bridged to Chaba's `board-api` yet** (0 claims).
- **Important distinction on today's `clawbot` benchmark:** `clawbot-hardened-reps5` ran an *emulated in-process* OpenClaw-shaped tool loop on `idc02` over LiteLLM `gemini-3.5-flash-lite` (because `tony-omen:18789` is loopback-only and unreachable over tailnet), NOT the live OpenClaw gateway on `tony-omen`.
- **Recommended next moves:**
  1. **Scale Tier A first** (`opencode` staged-lane fixes `OPS-3530`/`OPS-3550`/`OPS-3553`/`KNB-3558`, `timer-alert` auto-close `KNB-3375`, `kk-mac` bootstrap/disk recovery `OPS-3546`).
  2. **Pilot `hermesbot` (`hermes-agent` on `idc02`) narrowly** for `R0`/`R1` non-git, MCP-tool, and learning-loop cards via a new `runner-agent` adapter — **never** via Hermes's internal `~/.hermes/kanban.db` as a second board.
  3. **Keep `clawbot`, `cline-kanban`, `copilot --acp`, `open-swe`, and `openmausbot` out of general Kanban execution** (each for concrete architectural, reliability, or cost reasons detailed below).

### 2026-12-30 refresh delta

- **`opencode` staged pool is now live at 5 hosts** — `mn01`/`tony-omen` promoted S0→S3 (OPS-3530, 2026-12-28) and `tony-dell` fast-tracked S3 (2026-12-29, PR #492); the row-3 "S0 inert" note below is superseded.
- **BenchNest tooling landed** (PRs #496–#498, 2026-12-29): `benchnest-probe/plan/run-one` + MDDB sidecar ingester + `docs/bench/benchnest-resources.yml` resource/queue catalog — the resource-aware grind loop for lane evaluation is built but not yet scheduled (no `benchnest` job-runs as of 2026-12-30). First post-catalog bench run (`bench-edu-manage-2026-12-29`, idc02) introduced a `local-colibri` lane that scored **0/65 — every task HTTP 404** (dead endpoint; fix or drop before it pollutes comparisons).
- **NestBot (`devnest-tg-relay`) gained a kanban mutation verb** — `RECLASS` (OPS-3632, PR #504, 2026-12-29): bare = dry-run lane re-class report, `RECLASS GO|RUN|SWE` = approver-gated live wave via `scripts/board/lane-reclass-sweep.py`; hourly `lane-reclass-sweep.timer` live on idc03. Relay healthy on `idc03:8919`, 83 unit tests green; known gaps recorded in §7.
- **`kk-mac` still unreachable** (ssh timeout; `runner-auto-kk-mac` open, OPS-3546 unresolved) — row-4 degradation continues.
- **Claim-churn root cause fixed** (PR #516, merged 2026-12-30): transient `/action` claim-POST errors no longer hot-loop the `/devin-lane` semaphore.

---

## 2. Master Bot & Pilot Catalog (20 Entries Across 4 Tiers)

Metrics sourced from live `board-api` (`https://idc03.taila0626a.ts.net:10000`, `709` live cards), `docs/ssot/kanban/cards/{,archive/}*.yml` (`n = 2,955` cards updated in last 30 days), `idc02` fleet catalogs (`reports/{fs,home,process}-catalog/latest.json`), and live host checks on `2026-12-28`.

> **BenchNest harness note (2026-12-30):** the Tier-4 pilot numbers below come from the BenchNest evaluation loop — `scripts/benchnest-{probe,plan,run-one,ingest-*}.py` + `scripts/bench-edu-manage.py`/`bench-kanban-triage.py` against `docs/bench/benchnest-resources.yml` (tooling landed 2026-12-29, PRs #496–#498). It is infrastructure, not a catalog entry; watch `reports/bench-edu-manage-*.md` for new lane results (the `local-colibri` lane is currently broken — 0/65, HTTP 404).

### Tier 1 — Live Kanban Execution Bots (`dispatch_repos.EXECUTORS`)

| # | Name / Executor | Hosts & Key Paths | Runtime / Model | Kanban Integration | 30d / Live Cards | Status |
|---:|---|---|---|---|---|---|
| 1 | `devin` | Linux runners (`tony-dell`, `con01`, `idc02`, `mn01`, `tony-omen`, `idc03`; `tony-macbook` dispatch suspended) · `scripts/devin/devin-dispatch.sh` | Devin CLI (`swe-2-high` default; `free_lane` → `swe-2-flash-medium`), `/devin-lane` semaphore | Native (`action.executor=devin` / default), worktrees + `close_out` + merge/test gate | **506** explicit (+ bulk of 1,894 default) / **43** live | Live (primary) |
| 2 | `claude` | Runners with `CLAUDE_LANES=1` + authed Claude CLI · `scripts/devin/claude-dispatch.sh` | Claude Code CLI (`claude_route` auto-routing for bounded code fixes) | Native (`action.executor=claude`), shares `devin-task-*` worktree/close-out rails | **147** / **13** live | Live (bounded code) |
| 3 | `opencode` | 5-host S3 staged pool: `idc02`, `con01` (fast-track 2026-12-23), `mn01` + `tony-omen` (OPS-3530, 2026-12-28), `tony-dell` (2026-12-29) · `runner-agent.py` `start_opencode_lane` + `evals/opencode-lane/profiles/*` | OpenCode CLI + LiteLLM (`free_lane` → `agent-local` [dead] / `doc-draft` → `gemini-3.5-flash-lite`; `paid_frontier` → `or-claude-fable-5.1`) | Native (`action.executor=opencode`) + `lane_envelope` + held-out `verify.py` | **34** / **9** live | Live (S3 pool complete 2026-12-29) |
| 4 | `kk_mac_local` | `kk-mac` (M4 Max 36 GiB, opportunistic) · `scripts/devnest/kk_mac_executor.py` | Ollama on `kk-mac:11434` (`qwen3:8b` / `qwen2.5:32b`), gated by heartbeat + 60%/50% mem guard | Native try-first (`action.executor=kk_mac_local`), read-only `summary`/`structured_extract`; falls back cleanly if unavailable | **17** / **4** live | Degraded — host unreachable since ~2026-12-29 (`OPS-3546` / `runner-auto-kk-mac` open) |
| 5 | `script` / `codemod` | Any runner (`systemd-run` / `launchd`) · `scripts/pattern-lib/router.py` | Deterministic scripts, zero LLM (t1 proven 7/7 in 0.7s) | Native (`action.type=script` or `action.lane=codemod`) | **11** script, **78** `codemod` | Live |
| 6 | `nlm_batch` | `tony-omen` only (`NLM_LANES=1`, `~/.notebooklm`) · `scripts/nlm/nlm_batch.py` | NotebookLM Pro quota (500 chats/day) | Native remote-async (`action.executor=nlm_batch`), non-git artifact | **1** / **0** live | Live (single-host auth) |
| 7 | `jules` | *(Purged `2026-11-20`, `OPS-0156`)* | Provider EOL | Tombstone — stale pins fail closed | **7** historical / **0** live | Retired |
| 8 | `manual` | Human (Tony) | N/A — hardware, spend, secrets, rotations, sudo-gated work | Never claimed by automation | **75** action-type / **37** live | Terminal |

### Tier 2 — Routing & Decision-Plane Bots

| # | Name | Hosts & Key Paths | Runtime / Role | Kanban Integration | 30d Activity | Status |
|---:|---|---|---|---|---|---|
| 9 | `jevos` + `LANE_KW` | `idc03:8017` (primary), `idc02:8777` (warm standby) · `dispatch_repos.classify_lane()` | Keyword-first deterministic router + `jevos` `/v1/systemone` fallback (`conf < 0.5` → `devin`) | Queue-time & claim-time lane assignment (`JEV_LANE=1`) | Lanes: `free_lane`=488, `devin`=400, `paid_frontier`=103, `codemod`=78, `manual`=13 | Live |
| 10 | `jev-student` | `tony-omen:8780` (migrated from `idc03` `2026-11-18`) | DistilBERT in-domain Noul pre-action confirm gate (choice head dead; zero OOD generalization) | Decision-plane gate only — never routes or writes cards | N/A (gating calls) | Live (narrow Noul only) |

### Tier 3 — Interactive Assistants & Autonomous Board-Lifecycle Bots

| # | Name | Hosts & Key Paths | Role & Authority | Kanban Integration | 30d Activity | Status |
|---:|---|---|---|---|---|---|
| 11 | **Ada** (`ada-voice`) | `idc03` (`ada_board_write`; origin scratch `idc03:~/ada-kanban-scratch`) | Household/voice assistant; **T0** observe, **T1** evidence comments & `[opinion]`, **T2** `requests[]`, **T3** `queue`/create (unlocked `2026-11-07`); **T4** (execute work) future | `board-api` (`from: ada`), bounded by card `autonomy:` & never deletes/archives | **280** comms | Live (T0–T3) |
| 12 | **Antigravity (`agy`) & OpenChamber (`ocb-pilot`)** | `tony-dell:~/ocb-pilot`, `idc02` (pinned) · `ada-control` FastMCP (31 tools) | Interactive operator/engineer sessions; Kanban sweeps, SSOT/memory context, confirm-gated board actions | `board-api` (under whitelisted `devin`/`tony` actors) | Interactive | Live |
| 13 | **Chaba Lifecycle Sweepers** | `idc03` + fleet timers · `scripts/ops/backlog-spec-enrich.py`, `scripts/board/{answer-sweep,merge-sweep,verify-closeout,request-sweep,archive-done,board-janitor}.py`, `scripts/ada/kanban-act.py` | End-to-end card hygiene: spec drafting (`backlog-spec-enrich` on Flash-Lite / KK-Mac), answer execution, merge/test gates, post-merge `verify:` checks, T2 `auto_done_when` closes, escalation, archiving, plus `*-auto-*` producers | Direct `board-api` / single-writer `idc03:~/CascadeProjects/chaba-tony-dell` (`from: chaba`) | **71,674** comms (**557** `backlog-spec-enrich`) | Live |
| 14 | **NestBot / DevNest TG relay** (`devnest-tg-relay`) | `idc03` `devnest-tg-relay.service` (`127.0.0.1:8919`, TonyDvnstBot) · `scripts/devnest/devnest-tg-relay.py` | Telegram group ingress → board-api commands; read verbs (`explain`/`status`, `dispatches`, 9 context follow-ups) + approver-gated mutations (`APPROVE`/`REJECT`, `RUN`/`QUEUE`/`DISPATCH [host=]`, `KILL`/`CANCEL`, `RECLASS [GO]` — added 2026-12-29 OPS-3632) | `board-api` HTTP only (never card YAML/shell); anchored whole-message verbs, per-topic card context (TTL), quarantined unknown threads, `audit.jsonl` | Interactive; hourly `lane-reclass-sweep.timer` companion job live | Live (83 unit tests green; gaps: RECLASS blocks poll loop ≤330s, no per-sender rate limit, board-api POST timeout 20s vs 30–60s write latency) |

### Tier 4 — Pilot & Evaluated External Bots (Not Live Chaba Kanban Executors)

| # | Name | Hosts & Catalog Paths | Runtime / Model | Kanban Bridge? | Latest Evidence (`2026-12-28`) | Status |
|---:|---|---|---|---|---|---|
| 15 | **`clawbot` (OpenClaw)** | `tony-omen:~/.openclaw` (`openclaw-gateway.service` `@myChabaBot` + `ghostroute-watcher.service`) · `idc02` `bench-edu-manage.py` `clawbot` lane | Gateway: loopback `127.0.0.1:18789`, OR `:free` rotation, 4 cron jobs (`nightly-digest`, `heartbeat:main`, `memory-dreaming-promotion`, `skill-collection-review`), `vi-skill-eval` MCP (`DEV-2430`); 401 `task_runs`, 0 `projects`/`worktrees` | **No** (alert escalation rung 3 + MCP client only; 0 Chaba claims) | `clawbot-hardened-reps5` (`idc02`, `2026-12-28 19:14`): **65/65, F1=1.00, dedupe/ops/recall=1.00, p50=4.40s, judge=4.55** — *emulated in-process loop on `gemini-3.5-flash-lite`*, NOT live gateway. Earlier `backlog-pilot-reps1` on `or-free-nemotron-35`: 12/13, F1=0.889, p50=2.6s. | Live for TG DM / digest / gym; **not** Kanban runner |
| 16 | **`hermesbot` (Hermes Agent)** | `idc02:~/.hermes/` (3.27 GB, `v0.23.3`, detached checkout) · `idc02:~/bench_hermes_edu.py`, `~/hermes_mockstore_mcp.py` · *(distinct from `hermes3:8b` Ollama model on `tony-omen:11434`)* | `NousResearch/hermes-agent` (Python 3.11) + LiteLLM gateway; built-in `~/.hermes/kanban.db` (**0 rows**, `kanban.review_dispatch: true`); gateway stopped `2026-11-21` (idle exit) | **No** (0 Chaba claims; internal `kanban.db` unbridged) | `hermes-gateway-reps5` (`idc02`, `2026-12-28 19:30`): **65/65, F1=1.00, dedupe/ops/recall=1.00, p50=5.22s, judge=4.74** on `local-gemini-3-5-flash-lite`. | Installed & bench-passing; **strongest conditional pilot** |
| 17 | **`cline-kanban-pilot`** | `con01:~/cline-kanban-pilot`, `~/.cache/nest-worker-cline-test-run` · `scripts/colab/packs/cline-kanban-nest-bridge/` (`KNB-0925`/`KNB-0932`/`DEV-1004`) | `podman exec cline-kanban` (disposable `/workspace`, BasicAuth proxy `:3484`) + Omen Ollama `qwen2.5:7b` / `qwen3:4b` | **Yes (pilot bridge):** `cline-intake.timer` → `intake.py` → `bridge.py` → `/comment` + move to `review` | Smoke (`2026-10-29`) & shadow proposal (`DEV-1004`) passed, but **live lane stalled** (>70m no pickup: timer/repo-sync arming + head-of-line starvation on unconfigured `cline`-tagged cards) | Stalled pilot |
| 18 | **GitHub Copilot CLI / ACP** | `tony-dell` & `tony-omen`: `~/.copilot`, `@github/copilot@1.0.129 --acp` (`SYS-1085`) | Copilot CLI / SDK (1,500 AI credits/mo cap; BYOK to LiteLLM verified) | **No** | Trivial turn burns ~35k input tokens (~10.9 AIU = 0.7% of monthly cap); see `docs/kb/github-copilot-pro-backend-eval.md` | Occasional `copilot -p` / PR review only |
| 19 | **OpenSWE / Robin** | `tony-dell:~/CascadeProjects/open-swe`, `~/.open-swe` (`dev-shim/litellm-shim.py`) | LangGraph + MDA coding agent (`lesson-8cfb4c96bfaf`) | **No** | LangSmith bootstrap dependency + unsandboxed CLI bridge risk | Parked eval |
| 20 | **OpenMausBot** | *(Evaluated only — `lesson-e5b8a63af847`, `2026-10-20`)* | Multi-bot chat UI wrapping local CLIs | **No** | Single-operator transcript store broke member isolation; replaced by `/apps/roster/` | Rejected |

---

## 3. Real Kanban Workload Profile (Live `board-api`, `2026-12-28`)

Total live cards on `board-api`: **`709`** (`backlog: 324`, `done: 315`, `review: 81`, `doing: 3`, `lab: 2`; `26` currently `action.status=queued`).

| Slice | `n` | Has `spec:` | Struct `verify:` | `expected_goals` | `recoverability:` | Open `requests[]` | Dominant Shapes |
|---|---:|---:|---:|---:|---:|---:|---|
| **Backlog** | 324 | 293 (90%) | **0** | **0** | **0** | 1 | `timer-alert`/`by:timer-sentinel` (**108**, 33%), `ops` (22), `dispatch` (21), `trading` (21), `process` (16), `spec-gap` (14), `ansible` (13), `infra` (12), `mddb` (11), `conformance` (11), `research` (10) |
| **Queued** | 26 | 26 (100%) | **0** | **0** | **0** | 0 | `chaba` (19), `ada-voice` (1), unset (6); **`spec-gap`/`process`/`dispatch` (14, 54%)**; lanes: `devin` (12), `free_lane` (7), unset (7) |
| **Review** | 81 | 34 (42%) | **0** | **0** | **0** | 5 | `chaba-ci` (19), `logs-digest` (17), `ops` (17), `jobs` (10), `trading` (9); executors: unset (66), `devin` (11), `kk_mac_local` (3), `opencode` (1) |

### Key Workload Takeaways
1. **A third of the backlog is alert noise, not coding work:** `108/324` backlog cards are `timer-alert` auto-cards. Routing those to LLM agents wastes tokens; deterministic auto-recovery self-close (`KNB-3375`) is the right lever.
2. **Contract coverage is the #1 blocker for cheap/autonomous bots:** `0/324` backlog cards declare structured `verify:`, `expected_goals`, or `recoverability:` (`R0`–`R4`). Cheap lanes (`opencode`, `kk_mac_local`, future `hermes`) require machine-checkable gates to avoid false-dones.
3. **Most queued work targets `chaba` repo plumbing:** `19/26` queued cards target `chaba`, and `14/26` are `spec-gap` / `process` / `dispatch` — well matched to `opencode` (once S3 fixes land), `claude`, and `devin`, not isolated single-directory containers like `cline-kanban`.
4. **Clear niche exists for `hermesbot`:** Research, Education ledger management, `trading` (`21` backlog cards, incl. `DEV-2430` Skill Gym), and `spec-gap` triage fit a Python MCP-tool/learning-loop harness without requiring multi-repo git surgery.

---

## 4. Real-Kanban Readiness Matrix

Scoring against Chaba's 7 hard execution requirements: **Pass** (`✅`), **Partial / Conditional** (`🟡`), **Fail / Missing** (`❌`).

| Candidate | 1. Git Worktree / Repo Isolation | 2. `board-api` Claim/Finish Contract | 3. Push Guard + `close_out` Merge/Test Gate | 4. Held-Out / Deterministic Verifier | 5. Cost & Reliability (Proven) | 6. Always-On Host & Footprint | 7. Security / `R0–R4` Boundary | Overall Verdict |
|---|---|---|---|---|---|---|---|---|
| **`devin`** | ✅ | ✅ | ✅ | 🟡 (card-dependent) | 🟡 (paid plan, reliable) | ✅ (6 Linux runners) | ✅ | **Live baseline** |
| **`claude`** | ✅ | ✅ | ✅ | 🟡 (card-dependent) | ✅ (best tok/verified-fix) | ✅ (`CLAUDE_LANES=1`) | ✅ | **Scale bounded code** |
| **`opencode`** | ✅ | ✅ | 🟡 (`OPS-3553` stage-floor fix in review) | ✅ (`verify.py` + anti-cheat) | 🟡 (`agent-local` dead; 3/8 Dec-20 pass, `doc-draft` fixed) | ✅ (`idc02`/`con01` S3; `mn01`/`omen` S0) | ✅ (read-only/profile allowlists) | **Fix & expand now** |
| **`kk_mac_local`** | N/A (artifact only) | ✅ | ✅ (`finish_kk_mac_lane`) | ✅ (schema/fact verifier) | ✅ (\$0 local `qwen3:8b`/`32b`) | 🟡 (opportunistic; `OPS-3546` alert) | ✅ (no shell/mutation) | **Repair & keep** |
| **`hermesbot`** | 🟡 (supported in harness, untested on Chaba) | ❌ (internal `kanban.db` unbridged) | ❌ | 🟡 (MCP mockstore proven; needs Chaba verifier) | ✅ (today `65/65`, F1 `1.00`, p50 `5.22s`, LiteLLM) | ✅ (always-on `idc02`, 3.27 GB) | ✅ (restrictive default perms) | **Best next R0/R1 pilot** |
| **`clawbot`** (OpenClaw) | ❌ | ❌ | ❌ | 🟡 (emulated bench only, not live gateway) | ❌ (OR `:free` GhostRoute churn + compaction) | ❌ (desktop `tony-omen`, loopback `:18789`) | 🟡 (relaxed defaults; 9 CVEs mid-2026) | **Keep on TG/alerts/gym** |
| **`cline-kanban`** | 🟡 (empty `/workspace`, needs context digest) | 🟡 (`intake.py` bridge built, starved) | ❌ (writes patch comment only) | 🟡 (manual review) | 🟡 (local 7B thin/hallucination-prone) | 🟡 (`con01` timer/sync unproven) | ✅ (no Chaba mounts/secrets) | **Leave stalled unless UI needed** |
| **`copilot --acp`** | 🟡 | ❌ | ❌ | ❌ | ❌ (~10.9 AIU / 0.7% mo cap per trivial turn) | 🟡 (`tony-dell`/`tony-omen`) | 🟡 (account scope) | **PR review / ad-hoc only** |
| **`open-swe`** | 🟡 | ❌ | ❌ | ❌ | ❌ (LangSmith dep) | 🟡 (`tony-dell` local eval) | ❌ (unsandboxed CLI bridge) | **Keep parked** |

---

## 5. Phased Recommendations

### Phase 1 — Scale Existing Throughput (Immediate, Highest ROI)
1. **Unblock `opencode` staged pool:** ~~Land `OPS-3530` (promote `mn01` & `tony-omen` S0 → S3)~~ **done 2026-12-28/29** — pool is 5 hosts incl. `tony-dell`. Remaining: `OPS-3553` (stage-floor closeout fix), `OPS-3550` (per-profile model routing off dead `litellm/agent-local`), `KNB-3558` (reverify held closeouts). Note Dec-20 pilot list-price equivalent was `\$0.1153` per passed leg (marginal `~\$0` on free tier) vs. `\$0.0233` on the earlier Oct-26 `free_lane` path — fixing retries (`I1`/`I2`/`I3`) cuts wasted attempts immediately.
2. **Clear `timer-alert` backlog noise (`KNB-3375`):** Auto-close recovering sentinel cards so 33% of backlog stops competing for attention and triage.
3. **Repair `kk-mac` runner (`OPS-3546`, `runner-auto-kk-mac`):** Restore opportunistic `\$0` `summary`/`structured_extract` throughput.
4. **Enforce minimal card contracts:** Require `recoverability:` (`R0`–`R4`) and structured `verify:` (or `expected_goals`) on newly generated backlog cards routed to cheap lanes.

### Phase 2 — Narrow `hermesbot` Pilot for Real Non-Git Kanban Cards
*Only after Phase 1 `opencode` fixes stabilize.*
- **Scope:** Strictly `R0`/`R1` non-mutating, MCP-backed workflows where Hermes's Python learning loop adds real value over `opencode`:
  - Education lesson triage / spaced-review updates (builds directly on today's `65/65` `hermes-gateway-reps5` pass)
  - Trading Skill Gym (`DEV-2430`) hypothesis submission & Stage 1–2 eval loops via `vi-skill-eval` MCP
  - Structured dossier / `spec-gap` draft enrichment
- **Architecture guardrails:**
  - **Single writer:** Do NOT activate or mirror cards into `~/.hermes/kanban.db` as a second board.
  - **Adapter:** Add a bounded `executor=hermes` handler inside `runner-agent.py` on `idc02` (same claim/finish/envelope pattern as `opencode` and `kk_mac_local`), calling Hermes headless (`hermes -z`) against LiteLLM with per-lane virtual key metering and a deterministic held-out verifier.
  - **Promotion gate:** ≥3-rep held-out pass rate on real anonymized card fixtures + zero unauthorized mutations + cost/latency parity against `opencode`.

### Phase 3 — Keep External Bots in Their Best Non-Kanban Lanes
- **`clawbot` (OpenClaw):** Keep on `tony-omen` for `@myChabaBot` TG DMs, escalation rung 3, deterministic `nightly-digest`, and interactive `vi-skill-eval` MCP exploration. Do not expose `:18789` or wire it to claim cards.
- **`cline-kanban`:** Do not invest in fixing `intake.py` starvation/timer arming unless Tony explicitly wants a visual proposal cockpit; `opencode` + `claude` cover the same tasks natively with proper merge/test gates.
- **`copilot --acp` / `open-swe` / `openmausbot`:** Keep at PR-review-only, parked eval, and rejected respectively.

---

## 6. Evidence Sources

- Live `board-api` query (`2026-12-28`): `https://idc03.taila0626a.ts.net:10000/cards` (`n = 709` live cards)
- Card YAML sweep (`2026-12-28`): `docs/ssot/kanban/cards/` + `archive/` (`n = 2,955` cards updated in last 30d)
- `idc02` fleet catalogs (`2026-12-27`/`28`): `reports/{fs,home,process}-catalog/latest.json`
- **Refresh evidence (`2026-12-29`/`30`):** `git log` on `scripts/devnest/devnest-tg-relay.py`, `scripts/board/lane-reclass-sweep.py`, `scripts/benchnest-*.py` (PRs #496–#498, #504, #516); `idc03` `journalctl -u lane-reclass-sweep.service` (hourly runs clean); `idc02:CascadeProjects/chaba/reports/bench-edu-manage-2026-12-29.md` (`local-colibri` 0/65, HTTP 404); `idc03` `/queue` verdicts (ansible-gate sweep ×20 stamped `na:`); `tests/test_devnest_tg_relay.py` (83 pass)
- `idc02` today's benchmark runs (`2026-12-28`): `reports/clawbot-hardened-reps5.md` (`19:14`), `reports/hermes-gateway-reps5.md` (`19:30`), `reports/backlog-pilot-reps1.md` (`18:39`)
- Prior pilots & evaluations: `docs/reports/opencode-lane-pilot-2026-12-20.md`, `docs/reports/2026-10-30-cline-proposal-pilot.md`, `docs/kb/github-copilot-pro-backend-eval.md`, `docs/kb/cheap-agent-cascade.md`, `docs/kb/opencode-lane-model-notes.md`
- MDDB lessons (`chaba-lessons`): `lesson-ba2db0f8e0a7` (How Chaba uses agents), `lesson-f9068ebe2181` (KK-Mac local inference for household bots), `lesson-8cfb4c96bfaf` (OpenSWE/Robin), `lesson-e5b8a63af847` (OpenMausBot), `lesson-722f5d1724d3` (Kanban processing lanes)
