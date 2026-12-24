# Dispatch outcome — inference-box-spec (2026-12-10)

## What was done

Card `inference-box-spec` asked for a purchase decision on a dedicated
always-on Ollama node (3 tiers spec'd 2026-12-08). Purchase is a spend
gate, so this dispatch did decision-assist, not procurement:

1. **Verified live fleet state** (tailnet probes from mn01, ~10:15 +07):
   - kk-mac `100.108.217.17:11434` unreachable (timeout);
     admission shim `100.102.134.91:11447` → 503. The kk-mac leg-1 of
     agent-local/summary/classify/bench/tool-call/eval-judge chains is
     DOWN right now — the card's premise is live, not stale.
   - omen/dell/idc02/idc03 ollama all 200; litellm liveliness 200.
   - Side-finding: tony-dell `/api/tags` lists undeclared `bge-m3:latest`
     under `extras_policy: strict` — possible catalog drift, noted as a
     followup in the job doc.
2. **Re-verified TH prices**: RTX 3090 used ฿20.5k–28.9k (Priceza/BigGo
   listings: Zotac ฿20,500, Manli ฿23,390, Dell ฿25,500, Strix ฿26.9–28.9k);
   Mac mini M4 24GB GCS ฿34,900 / Quiz ฿31,960+VAT; AOOSTAR WTR Pro N100
   barebones ~$316, 16/512 ~$370, 32G/1T ~$433. Spec figures hold.
3. **Wrote decision doc**:
   `docs/ssot/jobs/infrastructure/2026-12-10-inference-box-purchase-decision.yml`
   — live-state evidence, price re-verification, per-tier analysis
   (incl. electricity opex the spec omitted: 3090 tower ~฿450–900/mo vs
   ~฿50–90 for N100/Mac mini), recommendation (Tier 1), ordered
   post-purchase ansible checklist (inventory groups, ssot.ollama-models
   host block, ollama-tune env, litellm deployment + chain repoint with
   kk-mac kept as overflow, hw-census pickup).
4. **Raised board request** `inference-tier-decision` on the card with
   5 clickable options (tier1-3090 ★suggested / tier2-macmini /
   tier3-n100 / tier1+3 combo / defer). Purchase options carry
   `action: queue` so Tony's answer auto-re-dispatches the card for the
   build phase; `defer` carries `action: hold`.

## Result

Awaiting Tony's tier/budget answer — spend is his gate. Analysis +
checklist are durable in the job SSOT; the request carries the
recommendation (Tier 1 RTX 3090 tower, ~฿40k ceiling).

## How to verify

- Card comms show the raised request; board UI renders the options.
- `python3 -c "import yaml; yaml.safe_load(...)"` on the job file —
  already run + `ssot-validate-all.mjs` reports Valid.
- Live evidence commands in the job doc's `live_state_verified` block.

## Commits

- `docs/ssot/jobs/infrastructure/2026-12-10-inference-box-purchase-decision.yml`
  (new) + this outcome file — on the dispatch branch, not pushed.

lessons:
- LiteLLM `/health/liveliness` is 200 even when every ollama leg upstream is down — liveliness proves the proxy, not the lanes; probe the ollama endpoints/shim directly for lane truth.
- kk-mac admission shim health endpoint is on idc03 loopback :11447 but reachable tailnet-wide via `100.102.134.91:11447` (upstream-fwd proxyd) — `/api/tags` 503 = deny path live.
- TH used-3090 street price (฿20.5–28.9k Shopee/IT shops) still matches the 2026-12-08 spec — the card's numbers did not decay in 2 days.
- tony-dell ollama serves undeclared `bge-m3:latest` under `extras_policy: strict` — catalog drift the next ollama-models.yml converge run will flag.
