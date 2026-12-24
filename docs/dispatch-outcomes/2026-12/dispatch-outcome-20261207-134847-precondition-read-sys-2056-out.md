# dispatch-outcome: llm-admission-shim-prod-wiring (SYS-2056 follow-on)

Wired the live llm-admission-shim on idc03 into LiteLLM's local ollama
legs — staged, reversible cutover of prod chat/embed traffic through the
load/mem shed gate. Result: **6 of 7 local legs gated; 1 leg deliberately
reverted after a real failure mode was found live.**

## What changed

Live `~/.config/litellm/config.yaml` on idc02 + repo copy
`stacks/idc02/litellm/config.yaml` (kept byte-identical, md5-verified
after every step; 3 litellm.service restarts total incl. one recovery):

- **:11451 tony-dell-ollama** — `chat-local` primary,
  `ollama-qwen7b` fallback leg, `ollama-nomic-embed` deployment 2
- **:11452 omen-ollama** — `ollama-llama3.2`, `ollama-moondream`,
  `cache-pilot`
- **Direct (unchanged):** `ollama-nomic-embed` deployment 1 → `:11434`
  (EXCEPTION, below); all kk-mac legs → `:11447` (own shim, no
  double-gating); colab → `:11448`; `:11450` idc03 listener bound but
  has no LiteLLM consumer.

SSOT: `docs/ssot/infrastructure/ssot.llm-admission.yml` (consumer map +
exception), `docs/ssot/infrastructure/ssot.llm-gateway.yml` (providers:
rewrote stale `ollama`, added `ollama-tonydell`/`ollama-omen` gated
entries). Job doc:
`docs/ssot/jobs/infrastructure/2026-12-07-llm-admission-prod-wiring.yml`
— per-leg rollback, incidents, follow-ups.

## Verification (all live)

- Pilot leg soaked ~2h: 1066 proxied requests, zero upstream_errors in
  final 80min; a real load_high deny at 14:27 shed ~32 requests and
  chains fell through correctly (503→fallback verified via force-deny).
- `chat-local` EN 200 / TH 200 through shim; streaming SSE end-to-end OK;
  ~1ms overhead admit, deny-503 ~5-12ms cached.
- Post-full-cutover: llama3.2/moondream/embed calls 200; post-revert
  embeds 200 dim=768 consistently.
- `verify-litellm-gateway.yml` NOT run — it still asserts
  `inventory_hostname == 'idc03'` against `stacks/idc03/litellm/` (the
  pre-migration stack); litellm lives on idc02 now. Needs an idc02
  variant — flagged in job doc followups.

## Key finding — idc03 nomic leg reverted

`ollama-nomic-embed` deployment 1 was wired to `:11450` then reverted to
direct `:11434` (~16:11 +07). idc03 is chronically load1/core >1.5 so the
gate denies ~always, and LiteLLM does NOT fail over between
same-`model_name` deployments for `/v1/embeddings` — the denied leg's
503 reached callers (observed 2×503 then 200 after 60s cooldown).
`embed-lane.py` pins the model and fails hard → intermittent client 503s
for zero shed benefit. Documented in both SSOT files + job doc.

## Incidents

- idc02 host was severely loaded (load ~13/4c, mem ~14.5G/16G); litellm
  wedged once ~16:04 (MemoryMax=5G OOM-flap, port unbound, CancelledError
  storm) — pre-existing class, recovered on restart. Not caused by the
  rewiring, but idc02 capacity deserves a card if not already covered.
- Omen shim `upstream_errors:18` during window — multimodal 400s are
  pre-existing, unrelated.

## Rollback

Per leg-group: api_base → direct URL in live idc02 config + repo copy +
`systemctl --user restart litellm.service`. Directs: dell
`http://100.68.142.13:11446`, omen `http://100.75.102.88:11434`, idc03
`http://100.102.134.91:11434`. Full pre-change copy:
`config.yaml.pre-admission-wiring-20261207-135407` on idc02.

## Commits (dispatch branch, not pushed)

- `be284e19740` llm-admission prod wiring: gate local ollama legs
- `7779355ab55` job doc

lessons:
- LiteLLM does NOT fail over between same-`model_name` deployments for `/v1/embeddings` — a denied/gated leg's 503 reaches embedding callers (chat models fail over fine). Never gate an always-deny host behind a pinned embedding model.
- idc03 is chronically load1/core >1.5 → its :11450 gate denies ~always; a gated leg on an always-deny upstream is strictly worse than direct (adds 503s with no shed benefit).
- litellm.service can wedge under host memory pressure (cgroup MemoryMax hit → port unbound, CancelledError storm); a second `systemctl --user restart` after ~1min usually recovers — budget 3 restarts per restart cycle.
- ssh-probe cache-miss denies cost ~0.4-0.6s vs ~1ms admit / ~5-12ms cached deny — matters if a host stays saturated for long stretches.
- verify-litellm-gateway.yml is stale post-litellm-migration: it asserts idc03 + stacks/idc03 paths; needs an idc02 variant before it can gate this repo's config.yaml.
