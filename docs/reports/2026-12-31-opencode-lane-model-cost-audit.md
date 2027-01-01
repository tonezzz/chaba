# OpenCode Lane-Model Cost Audit — December 2026 (`AUD-3883`)

- **Date**: 2026-12-31 (verified against live data through `2027-01-01`)
- **Card**: `AUD-3883` (`opencode-lane-model-cost-audit`)
- **Status**: **Report + Proposed Diff Only — NO routing behavior changes applied until Tony approves**
- **Data sources**:
  - `docs/ssot/kanban/cards/*.yml` + `docs/ssot/kanban/card-archive/*.yml` (799 December 2026 cards)
  - `scripts/board/lane-savings.py --month 2026-12`
  - `idc02` Postgres `LiteLLM_SpendLogs` joined with `LiteLLM_VerificationToken` (`2026-12-02`..`2027-01-01`, 336,418 calls)
  - `~/.local/state/opencode-lane/metrics.jsonl` across all 5 pool hosts (`idc02`, `con01`, `mn01`, `tony-omen`, `tony-dell`)
  - `idc03:~/.local/state/dispatch-iteration/iterations.jsonl` (iter #59, `2027-01-01T09:51:30+07:00`)
  - `scripts/board/dispatch_repos.py`, `scripts/board/runner-agent.py`, `stacks/idc02/litellm/config.yaml`, `evals/opencode-lane/profiles/*/profile.yml`

---

## 1. Executive Summary & Key Findings

1. **`LANE_KW["paid_frontier"]` is already inert in `classify_lane()`** (removed from auto-classification by `OPS-2555`).
   - Only **1 card** in December 2026 (`BEN-2373`, legacy `lane_source: kw`) carried `action.lane: paid_frontier`.
   - Yet `paid-frontier-report` (`litellm/or-claude-fable-5.1`) still drove **$18.4020 (91.7%)** of all OpenCode lane spend on `idc02` ($19.1205 in LiteLLM `SpendLogs` under **`ada-sec1286`**) — with only **1 verifier pass in 22 runs** (4.5% pass rate, 7 retries/escalations).
   - **Action**: Dedicated virtual key isolation (`SEC-0081`) prevents `paid_frontier` from starving shared keys (`ada-sec1286`/`devnest`), and no code should ever re-enable auto-routing into `paid_frontier`.

2. **All non-`paid-frontier-report` OpenCode lane runs across the 5-host pool cost only `$1.8914` total in December 2026.**
   - `agent-local` (`ollama_chat/qwen3:8b` on `kk-mac`) hit **100% pass rates** on `mn01` (5/5), `tony-omen` (8/8), and `tony-dell` (6/6), and 75% on `con01` (6/8), all at **`$0.0000`**.
   - On `idc02`, 460+ of the 554 `ops-readonly / agent-local` failure rows were **pre-inference stage-gate dry-run/reject records** (`wrong_stage:job=S3 lane=S2` ×251, `lane=S1` ×163, `lane=S0` ×46), not LLM failures or spend.
   - `ops-bounded-report` (`gemini-3.5-flash-lite`) passed **12/12** across `idc02` (3/3), `con01` (2/2), `mn01` (4/4), and `tony-omen` (3/3) at `~$0.0088/pass`.

3. **Real LiteLLM spend anomaly: `gemini-3.5-flash-lite-free` is accounting `$37.9845` (39.2% of the $96.9937 30-day ledger).**
   - LiteLLM applies Google's standard paid rate card to `gemini-3.5-flash-lite-free` (and `$2.4961` to `gemini-3.5-flash-free`) even though those deployments hit the AI Studio free pool.
   - Excluding `-free` phantom pricing and `paid-frontier-report` ($19.13), actual paid proxy spend is dominated by `or-gemini-3.5-flash-lite` (**$14.7024**) and `gemini-3.5-flash-lite` (**$13.5544**, **31,995 errors / 13,659 ok** — 70% error rate!), plus `google/gemini-3.5-flash-lite` (**$4.1266**) and `or-claude-haiku-5.5` (**$2.3846**).

4. **The real uncaptured token-savings lever is NOT `paid_frontier` keywords — it is three policy gaps:**
   - **Gap A — `agent-local` fallback chain in `stacks/idc02/litellm/config.yaml`**: `agent-local` failed **1,178 / 1,689** raw calls in `SpendLogs` (69.7%, mostly `kk-mac` offline/thermal-held) and immediately falls through `gemini-3.5-flash-lite-free` -> **paid** `gemini-3.5-flash-lite` **before** free Cloudflare legs (`cf-qwen38-27b`, `cf-gpt-oss-120b`).
   - **Gap B — `LANE_COMPARE` + borderline `LANE_KW["devin"]` stems**: Live `idc03` iteration #59 shows **`devin` blocked with 44 queued cards** (`devin-lane gate: daily_cap`) while **`free-opencode` sits idle with 0 queued / 4 open slots**. Simulating `classify_lane()` across 799 December cards sends 361 to `devin`, including **7 `LANE_COMPARE` hits** and **44 cards** matching only borderline `devin` stems (`experiment*`, `provision*`, `diagnos*`, `feature*`, `backfill*`, `pipeline*`, `roster*`, `protocol*`, `re-embed*`).
   - **Gap C — Profile `model.default` and `on_fail: retry_stronger`**: Out of 16 profiles under `evals/opencode-lane/profiles/`, **only `doc-draft`** uses `on_fail: retry_stronger`. Nine read-only/report profiles default directly to `litellm/gemini-3.5-flash-lite` with `on_fail: manual` instead of cheap-first (`litellm/agent-local`) + `retry_stronger`.

---

## 2. December 2026 Card Breakdown (799 Cards, Active + Archive)

### 2.1 Live `action.lane` Distribution

| `action.lane` | Cards | `lane_source` breakdown |
|---|---:|---|
| `(unset)` | 663 | explicit/unrouted |
| `free_lane` | 75 | explicit: 32, `timer-alert`: 22, `kw`: 18, `jevos`: 2, `manual`: 1 |
| `devin` | 43 | `fallback`: 32, `kw`: 7, `jevos`: 4 |
| `codemod` | 9 | `kw`: 6, explicit: 3 |
| `manual` | 8 | `kw`: 5, explicit: 2, `jevos`: 1 |
| `paid_frontier` | 1 | `kw`: 1 (`BEN-2373`, done) |

`scripts/board/lane-savings.py --month 2026-12` confirms evidence-bound completions:

| lane | cards | done | verified | token-evidenced | tokens (in/out) |
|---|---:|---:|---:|---:|---|
| `codemod` | 9 | 8 | 5 | 0 | 0/0 |
| `devin` | 103 | 77 | 29 | 0 | 0/0 |
| `free-opencode` | 3 | 3 | 1 | 0 | 0/0 |
| `free_lane` | 75 | 66 | 45 | 0 | 0/0 |
| `kk_mac_local` | 5 | 5 | 1 | 1 | 165/242 |
| `manual` | 53 | 18 | 0 | 0 | 0/0 |
| `paid_frontier` | 1 | 1 | 1 | 0 | 0/0 |

*Note*: `dispatch-outcome-*.md` count for December 2026 = **191** (Devin-lane session stream). Most board card completions do not copy token totals back into `action.result`, so cost accounting relies on `LiteLLM_SpendLogs` and `metrics.jsonl` below.

### 2.2 Simulated `classify_lane()` (Unpinned) on December Cards

- `free_lane`: **379**
- `devin`: **361**
- `codemod`: **37**
- `manual`: **22**
- `paid_frontier`: **0** (confirms `OPS-2555` removed auto-routing)

Top `LANE_KW["devin"]` triggers on `devin`-classified cards:
`failing` (25), `experiment*` (17), `provision*` (11), `quadlet*` (7), `backfill*` (7), `pipeline*` (7), `feature*` (6), `diagnos*` (6), `wiring` (4), `automation*` (4), `end-to-end` (4), `roster*` (2), `dependency` (2), `warm standby` (1), `repoint*` (1), `shims` (1).

`LANE_COMPARE` hits forcing `devin` (7 cards): `KNB-3834`, `KNB-2728`, `SEC-1705`, `OPS-3869`, `OPS-3588`, `OPS-3553`, `SYS-3508`.

Borderline `devin`-only cards matching `{experiment*, provision*, diagnos*, feature*, backfill*, pipeline*, roster*, protocol*, re-embed*}`: **44 cards** (sample: `OPS-3618`, `OPS-3507`, `OPS-2829`, `SYS-2743`, `OPS-3763`, `OPS-2698`, `MED-3885`).

---

## 3. 30-Day LiteLLM `SpendLogs` (`2026-12-02`..`2027-01-01`)

**Global totals**: 336,418 calls | **$96.9937** logged USD | 749,281,638 prompt tokens | 20,224,567 completion tokens.

### 3.1 By Key Alias

| Key alias | Calls | Logged USD | Prompt tok | Completion tok |
|---|---:|---:|---:|---:|
| `ada-sec1286` | 229,664 | $30.5449 | 115,386,000 | 1,594,046 |
| `ada-dev-2` | 19,939 | $23.6565 | 261,306,265 | 6,209,941 |
| `chaba` | 68,613 | $19.9431 | 123,365,414 | 3,158,703 |
| `ocb` | 6,173 | $14.6369 | 199,513,030 | 1,282,172 |
| `mddb` | 3,897 | $4.1613 | 2,915,749 | 1,925,061 |
| `bench` | 3,747 | $2.9975 | 27,568,005 | 5,924,987 |
| `michael` | 994 | $0.6410 | 5,892,530 | 39,243 |
| `devnest` | 359 | **$0.3750** | 13,256,844 | 80,323 |
| `kk` | 30 | $0.0187 | 32,319 | 5,490 |
| `litellm-probe` | 2,784 | $0.0129 | 22,967 | 3,393 |
| `ada-consult` | 6 | $0.0035 | 90 | 216 |
| `(unknown)` | 189 | $0.0024 | 3,196 | 987 |

### 3.2 Top Models by Logged USD

| Model / group | Calls | OK | Err | Logged USD | Note |
|---|---:|---:|---:|---:|---|
| `gemini-3.5-flash-lite-free` | 53,147 | 51,124 | 2,023 | $37.9845 | **Free pool — likely phantom rate-card pricing** |
| `or-claude-fable-5.1` | 4,851 | 1,984 | 2,867 | $19.1271 | $19.1205 billed to `ada-sec1286` (`SEC-0081`) |
| `or-gemini-3.5-flash-lite` | 13,578 | 10,713 | 2,865 | $14.7024 | Real paid OR fallback spend (`ada-dev-2`/`ocb`/`ada-sec1286`) |
| `gemini-3.5-flash-lite` | 45,654 | 13,659 | 31,995 | $13.5544 | Paid Gemini; 70% error rate (`chaba` 41.8k calls) |
| `google/gemini-3.5-flash-lite` | 1,502 | 1,502 | 0 | $4.1266 | Direct paid Gemini (`ada-dev-2` $3.94) |
| `gemini-3.5-flash-free` | 6,182 | 1,625 | 4,557 | $2.4961 | **Free pool — likely phantom rate-card pricing** |
| `or-claude-haiku-5.5` | 1,308 | 1,127 | 181 | $2.3846 | Mostly `bench` ($1.97) + `chaba` ($0.42) |
| `consult-claude` | 4,826 | 3,662 | 1,164 | $1.4426 | `ada-sec1286` |
| `agent-local` (`qwen3:8b`) | 1,689 | 511 | 1,178 | $0.0000 | 69.7% fail/fallback when `kk-mac` offline/held |
| `chat-local` | 14,012 | 11,453 | 2,559 | $0.0000 | Local $0 |

---

## 4. OpenCode Lane Gate Ledger (`metrics.jsonl`, Dec 2026)

| Host | Total | Verifier pass | Artifact landed | Escalated | Retried | Cost USD | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| `idc02` | 916 | 199 | 271 | 135 | 34 | $20.0784 | $18.4020 = `paid-frontier-report` (1/22 pass, 7 retries) |
| `con01` | 40 | 29 | 34 | 7 | 2 | $0.1584 | `artifact-write` 7/9 ($0.1013); `ops-readonly` `agent-local` 6/8 ($0) |
| `mn01` | 12 | 10 | 10 | 1 | 1 | $0.0330 | `ops-readonly` `agent-local` 5/5 ($0); `doc-draft` `agent-local` 0/2 |
| `tony-omen` | 11 | 11 | 11 | 0 | 0 | $0.0236 | `ops-readonly` `agent-local` 8/8 ($0); `ops-bounded-report` 3/3 ($0.0236) |
| `tony-dell` | 6 | 6 | 6 | 0 | 0 | $0.0000 | `ops-readonly` `agent-local` 6/6 ($0) |

Key profile × model performance (`idc02`):

| Profile | Model | n | Pass | Landed | Esc | Ret | USD |
|---|---|---:|---:|---:|---:|---:|---:|
| `paid-frontier-report` | `litellm/or-claude-fable-5.1` | 22 | 1 | 2 | 7 | 7 | **$18.4020** |
| `storage-dryrun` | `litellm/gemini-3.5-flash-lite` | 32 | 4 | 26 | 28 | 0 | $0.5565 |
| `ssot-research` | `litellm/gemini-3.5-flash-lite` | 16 | 4 | 13 | 4 | 4 | $0.4349 |
| `mddb-sequence` | `litellm/or-claude-haiku-5.5` | 8 | 2 | 4 | 1 | 1 | $0.2274 |
| `ops-readonly` | `litellm/gemini-3.5-flash-lite` | 12 | 9 | 10 | 1 | 0 | $0.0463 |
| `ops-bounded-report` | `litellm/gemini-3.5-flash-lite` | 3 | 3 | 3 | 0 | 0 | $0.0373 |
| `ops-readonly` | `litellm/agent-local` | 554 | 25 | 25 | 4 | 4 | $0.0000 |

Top `idc02` `failure_reason` entries (mostly stage-gate probes, not LLM execution):
`wrong_stage:job=S3 lane=S2;weak_verifier...` (251), `wrong_stage:job=S3 lane=S1` (163), `missing_artifact` (96), `wrong_stage:job=S3 lane=S0...` (46), `unverified_exit` (42), `wrong_stage:job=S2 lane=S1` (26), `tool_denial` (21).

---

## 5. Proposed Routing Diff (PROPOSED ONLY — NOT APPLIED; Awaiting Tony Approval)

> **Do not apply without Tony's explicit sign-off.** Note: any change to `scripts/board/dispatch_repos.py` or `scripts/board/runner-agent.py` must keep `LANE_KW` in lockstep (`tests/board/test_codemod_lane_gate.py`) and bump sha256 pins in `scripts/devin/runner-tooling.manifest.json`.

### 5.1 `scripts/board/dispatch_repos.py` & `scripts/board/runner-agent.py`

1. Remove dead `LANE_KW["paid_frontier"]` key (already unused since `OPS-2555`) to eliminate drift/confusion.
2. Narrow `LANE_COMPARE` / move read-only `diagnos*` out of `LANE_KW["devin"]` so read-only diagnosis cards try `free_lane` (`ops-readonly`) first and escalate on failure instead of queueing behind `devin`'s daily cap (44 queued cards in iter #59).

```diff
--- a/scripts/board/dispatch_repos.py
+++ b/scripts/board/dispatch_repos.py
@@ -606,12 +606,6 @@ LANE_KW = {
                "costs money", "order the", "blocked on tony", "rotation",
                "rekey", "lease teardown", "sudo-gated",
                "restore.*macbook", "enroll.*macbook",
                "macbook.*restore", "macbook.*enroll"],
-    "paid_frontier": ["test hook", "stagnation gate", "decision layer",
-                      "construct", "register_post_type", "rename", "design a",
-                      "implement a", "code fix", "op=list", "add /lesson",
-                      "versus", "benchmark", "bench ", "productionize",
-                      "promotion gate", "hardening", "hybrid recall",
-                      "discussion board", "work bridge"],
     # codemod = deterministic pattern change, known transform, no
@@ -637,7 +631,7 @@ LANE_KW = {
     "devin": ["shims", "wiring", "multi-repo", "backfill*", "re-embed*",
               "roster*", "protocol*", "provision*", "feature*",
-              "automation*", "diagnos*", "experiment*", "pipeline*",
+              "automation*", "experiment*", "pipeline*",
               "end-to-end", "quadlet*", "warm standby", "repoint*",
               "failing", "dep fix", "dependency"],
@@ -659,7 +653,7 @@ LANE_KW = {
 RESEARCH_LANE_EXEMPT_TAGS = frozenset(
     {"lab", "research", "event-study", "anomaly"})
-LANE_COMPARE = r"(vs|versus|or)\s+(\w+\s+)?(lane|option|choice|path|approach)"
+LANE_COMPARE = r"\b(vs|versus)\s+(\w+\s+)?(lane|option|choice|path|approach)\b"
@@ -795,10 +789,6 @@ def classify_lane(card: dict, use_jevos: bool = True,
     if kw:
         return ("manual", f"kw:{kw}", 1.0) if with_detail else "manual"
-    if re.search(LANE_COMPARE, text):
-        # OPS-2555: compare/versus used to auto-route paid_frontier —
-        # the billable lane is explicit-pin + paid_approved only now.
-        return ("devin", "kw:compare", 1.0) if with_detail else "devin"
     codemod_kw = _codemod_hit(title, text)
     # Read-only audit-class lead-in — evaluated at the free_lane slot
@@ -825,6 +815,8 @@ def classify_lane(card: dict, use_jevos: bool = True,
         if kw:
             return (lane, f"kw:{kw}", 1.0) if with_detail else lane
+    if re.search(LANE_COMPARE, text):
+        return ("devin", "kw:compare", 1.0) if with_detail else "devin"
```

*(Mirror identical edits in `scripts/board/runner-agent.py` lines 522–546 and 668–688.)*

### 5.2 `stacks/idc02/litellm/config.yaml` (`agent-local` fallback order + `-free` pricing)

Move the $0 Cloudflare tool-call-verified legs **ahead of** paid `gemini-3.5-flash-lite`, and set `input_cost_per_token: 0` / `output_cost_per_token: 0` on `-free` pool models so LiteLLM spend dashboards reflect true USD liability instead of inflating `$37.98 + $2.50 = $40.48`.

```diff
--- a/stacks/idc02/litellm/config.yaml
+++ b/stacks/idc02/litellm/config.yaml
@@ -709,11 +709,11 @@ router_settings:
     - agent-local:
       - gemini-3.5-flash-lite-free
+      - cf-qwen38-27b
+      - cf-gpt-oss-120b
       - model: gemini-3.5-flash-lite
         disable_fallbacks: true
-      - cf-qwen38-27b
-      - cf-gpt-oss-120b
       - or-gemini-3.5-flash-lite
       - ollama-qwen7b
       - ollama-llama3.2
```

### 5.3 `evals/opencode-lane/profiles/*/profile.yml` (Cheap-First + `retry_stronger`)

Pilot cheap-first (`litellm/agent-local` default, `on_fail: retry_stronger`, `max_retries: 1`) on `ops-readonly` (already **25/25** on `mn01`/`tony-omen`/`tony-dell` + `con01` 6/8 at $0.00) and `ops-bounded-report` before widening to write profiles (`doc-draft` already has `retry_stronger`; note `doc-draft` went 0/2 on `agent-local` on `mn01`, so `retry_stronger` recovers those automatically onto `gemini-3.5-flash-lite`).

```diff
--- a/evals/opencode-lane/profiles/ops-readonly/profile.yml
+++ b/evals/opencode-lane/profiles/ops-readonly/profile.yml
 model:
-  default: litellm/gemini-3.5-flash-lite
+  default: litellm/agent-local
 escalation:
-  on_fail: manual
-  allowed_on_fail: [manual, devin, retry_then_manual, hold]
+  on_fail: retry_stronger
+  allowed_on_fail: [retry_stronger, manual, devin, retry_then_manual, hold]
   max_retries: 1
```

---

## 6. Recommended Next Steps (Awaiting Approval)

1. Approve (or cherry-pick) Sections 5.1–5.3 above.
2. Land `SEC-0081` (dedicated `paid-frontier` LiteLLM virtual key) so no future `paid-frontier-report` run can starve `ada-sec1286` or `devnest`.
3. Investigate why `gemini-3.5-flash-lite` logged **31,995 errors** (70% error rate) on `chaba` in December — likely rate-limit/timeout retries churning latency and fallback traffic onto `or-gemini-3.5-flash-lite`.
