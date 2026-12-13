# dispatch-outcome — llm-local-admission-shim (SYS-2056)

Card: `llm-local-admission-shim` — generalize the kkmac-admission-shim
load-gate to the local ollama LLM legs (idc03 :11434, tony-dell :11446,
omen :11434) behind the LiteLLM gateway. Motivation: 2026-12-07 omen
saturation (~67/12 cores) kept receiving traffic with no shed.

## What changed (commit 397a1ace27d on dispatch branch, not pushed)

- `scripts/litellm/llm-admission-shim.py` — multi-listener gated proxy.
  One tailnet listener per enabled upstream on idc03
  (`100.102.134.91:11450/11451/11452`) so each LiteLLM leg keeps its own
  api_base + independent fallback semantics. Gates per upstream:
  load1/core ceiling (1.5), ollama `/api/ps` resident-model count,
  mem/disk floors, temp where readable; probes `local` /proc or
  read-only `ssh <host> sh -s`; fail-closed on probe failure; deny =
  fast 503 `llm_admission_denied` with reasons+signals (same contract
  class as kkmac :11447); streaming pass-through preserved; `/health`
  on any listener returns per-upstream snapshot + counters and
  refreshes stale gates; per-upstream force-deny file under
  `$XDG_RUNTIME_DIR/llm-admission-shim/<name>.deny`.
- `docs/ssot/infrastructure/ssot.llm-admission.yml` — SSOT registry:
  shim block + 5 host entries (3 enabled; colab-ollama and kk-mac-ollama
  declared-disabled with reasons — kk-mac already gated at :11447).
- `scripts/llm-admission-render.py` — renderer (embed-pool-render
  pattern); `--check` prints `OK shim=idc03 upstreams=3 hosts=5`.
- `ansible/files/idc03/user-units/llm-admission-shim.service` +
  `ansible/playbooks/llm-admission-converge.yml` — user unit + gated
  converge (`-e llm_admission_apply=true`); applied live on idc03
  (PLAY RECAP ok=10 changed=7, all asserts passed).
- Registrations: `llm_admission_shim` inventory group,
  converge-check pair, `llm-admission-shim: inference` governance class,
  audit.hosts expected_services entry, ssot.index entries.
- `scripts/litellm/admission-bench.py` — bench/verify driver.
- `reports/llm-admission-bench-2026-12-07.json` — bench artifact
  (force-added past reports/* gitignore — it is the card deliverable).
- `docs/ssot/jobs/infrastructure/2026-12-07-llm-local-admission-shim.yml`
  — job doc incl. soak finding + follow-up rollout recommendation.

## Verified live

- Shim active on idc03, all 3 listeners bound, `/health` correct.
- **idc03-ollama**: denied `load_high` under REAL load (load1 ~22-36 on
  4 cores, lpc 5.4-9.0 vs 1.5) — genuine shed, not synthetic.
- **tony-dell-ollama**: full cycle — admit → 12 induced CPU hogs →
  deny `load_high` (load1 ~15, lpc 1.65-1.84) → hogs killed → load
  decayed → admit. 503 body carries reasons + full signals.
- **omen-ollama**: admit → force-deny file → 503 → rm → admit.
  (load_high path on ssh probe proven by dell — same code path; omen
  not CPU-stressed, it's a personal workstation.)
- Deny latency from idc02 (real consumer): 5-12ms cached; ~0.65s on
  cache miss (one synchronous ssh probe, bounded by 4s timeout).
- Pass-through adds ~1ms p50 (con01 direct-vs-shim /api/version bench).
- **LiteLLM soak (one leg, then REVERTED)**: temp `bench-dell-shim`
  alias added to live idc02 config.yaml (backup taken), litellm
  restarted → admit 200 `SHIM-OK` via :11451 (shim stats proxied+1) →
  force-deny → same request returned 200 `FALLBACK-OK` via the
  `summary` chain (shim denied+2, proxied+0 — fallback engaged
  correctly) → deny removed → admit → config restored + restarted;
  `bench-dell-shim` absent from /v1/models, gateway healthy 200.

## Key finding for the rollout card

Fallback chains can route AROUND the gate: the denied dell leg's
fallback walked `summary` and landed on a qwen2.5:7b deployment that
reaches tony-dell ollama DIRECT (:11446, ungated). Prod repointing must
either gate/reorder fallback targets or accept saturated hosts stay
reachable via sibling legs. Also: deny-state ssh probes cost ~0.4-0.6s
on cache miss — consider longer deny TTL if probe rate matters.

## Follow-up card recommendation (llm-local-admission-rollout)

Repoint prod local legs one class at a time: `ollama` embed legs +
`ollama-llama3.2`/`ollama-moondream` omen legs → :11452; `ollama-qwen7b`
+ `chat-local` dell leg → :11451; idc03 `ollama/*` llama3.2/nomic
legs → :11450 (expect mostly-deny — idc03 is chronically >1.5/core;
review which chains can tolerate always-fallback first). Tune
`max_load_per_core` per host from netdata history (1.5 is the incident
ceiling; omen ran ~5.6/core). Gate or reorder fallback targets per the
soak finding. Keep kkmac legs on :11447 — do not double-gate.

## Observations (pre-existing, not this card)

- audit-hosts on idc03 shows unrelated drift: retired `litellm.service`
  + `litellm-db.service` are ACTIVE on idc03 (declared inactive — the
  rollback copy is running and consuming the already-loaded box),
  `embed-pool-shim.service` expected-but-missing, assorted failed
  oneshot units. Worth a hygiene card.
- con01→idc03 tailnet rides a DERP relay (~490ms RTT) — wire latency
  measurements from con01 are environmental; idc02→idc03 is direct.

## How to verify

- `python3 scripts/llm-admission-render.py --check`
- `ssh idc03 'systemctl --user is-active llm-admission-shim; curl -s
  http://100.102.134.91:11451/health'`
- `curl -s http://100.102.134.91:1145{0,1,2}/health` — per-upstream
  eligible/reasons/signals/stats.
- Re-converge: `scripts/ansible-run.sh playbooks/llm-admission-converge.yml
  --check --diff -e llm_admission_apply=true`.

lessons:
- litellm proxy has no /reload endpoint — config changes need
  `systemctl --user restart litellm.service` on idc02 (~2-3min boot).
- Editing live idc02 config.yaml directly is required for soak tests —
  the migration playbook's drift guard would refuse repo-vs-live
  overwrite; always cp a timestamped backup first and restore after.
- The shim's deny_file lives under $XDG_RUNTIME_DIR (tmpfs), not
  ~/.config — check STATE_DIR default before touch-testing drains.
- ssh probes make cache-miss denies ~0.5s; steady-state cached denies
  are 5-12ms — measure from the consumer host (idc02), not con01
  (DERP relay inflates everything ~490ms).
- Fallback chains can bypass a gate entirely via ungated sibling legs
  to the same host — soak tests must check WHERE the fallback landed,
  not just that a 200 returned.
