# Dispatch outcome — litellm router fallbacks for raw paid gemini model_names

Card: litellm-router-fallbacks-for-raw-paid-ge-4e2ece (OPS-2731 evidence)
Branch: dispatch/20261228-182453-evidence-2026-12-23-card-gemin
Commits: 9b6567003df (config+ssot), ab049e7063b (job doc)

## What changed

`stacks/idc02/litellm/config.yaml` `router_settings.fallbacks` gained three
entries so raw paid Gemini model_names degrade instead of hard-failing with
"no fallback model group was found":

- `gemini-3.5-flash` → chat-class chain verbatim (same paid primary
  deployment as the `chat` alias): flash-free, cf-qwen38-27b,
  cf-gpt-oss-120b, or-gemini-3.5-flash, flash-lite-free,
  or-gemini-3.5-flash-lite, summary, colab-gemma3, ollama-llama3.2.
- `gemini-3.1-pro` → `[gemini-3.1-pro-free, cf-qwen38-27b, cf-gpt-oss-120b,
  or-gemini-3.1-pro-preview, gemini-3.5-flash-lite-free,
  or-gemini-3.5-flash-lite, summary, colab-gemma3, ollama-llama3.2]`.
  Spec note: the card said "no free gemini leg" but `gemini-3.1-pro-free`
  DOES exist in model_list (8 free-key legs) — included as the first $0
  same-model leg; it is daily-capped often but cooldown-parked.
- `gemini-3.1-flash-lite-image` → image-class chain minus itself:
  `{model: gemini-3.1-flash-image, disable_fallbacks: true}` then
  `or-gemini-3.1-flash-image`. The pin is required — flash-image has its
  own fallbacks entry ([lite-image, or-image]) and bare legs recurse.

`docs/ssot/infrastructure/ssot.llm-gateway.yml` `real_name_deployments`
updated to match. Job record:
`docs/ssot/jobs/infrastructure/2026-12-28-litellm-raw-paid-fallbacks.yml`.

## Deploy + verify (live on idc02)

- Pre-change: live `~/.config/litellm/config.yaml` was byte-identical to
  repo HEAD (md5 99f4ef8c…). Backed up to
  `config.yaml.bak-20261228-rawfallbacks`, scp'd the new file
  (md5 f0441778… == repo), `systemctl --user restart litellm.service`,
  liveliness 200 after ~70s.
- Before probes (paid project gen-lang-client-0854236591 spend-capped
  AGAIN): all 3 raw names → HTTP 429 + "no fallback model group was
  found".
- After probes via unrestricted LITELLM_KEY_ADA on idc02:4000 — all HTTP
  200 served by fallback legs, SpendLogs shows every hop:
  - gemini-3.5-flash → or-gemini-3.5-flash (success, $7.05e-05)
  - gemini-3.1-pro → or-gemini-3.1-pro-preview (success, $9.4e-05)
  - gemini-3.1-flash-lite-image (v1beta generateContent) →
    or-gemini-3.1-flash-image (success)
- Regression: `chat` alias 200 in 5.9s, `image` alias 200 in 10.7s —
  the image class's bare lite-image leg now expands the new chain and
  still terminates at the OR image leg.

## spec_coverage

- item: "add router_settings.fallbacks entries in stacks/idc02/litellm/config.yaml for gemini-3.5-flash / gemini-3.1-pro / gemini-3.1-flash-lite-image"
  status: done
  note: 3 entries committed in 9b6567003df; chains per spec ($0-first chat mirror, pro same-model legs + OR pro + degrade tail, image-class chain)
- item: "Follow the existing dict-leg disable_fallbacks:true convention so legs do not recursively expand"
  status: done
  note: flash-image leg pinned; verified no other leg in the new chains has its own fallbacks entry (summary bare = intended recursion, same as chat)
- item: "Redeploy litellm on idc02 (repo-managed, surgical .bak precedent)"
  status: done
  note: config.yaml scp'd md5-verified, .bak-20261228-rawfallbacks kept, litellm.service restarted, liveliness 200
- item: "verify: a raw gemini-3.1-pro call through the gateway returns a fallback-served 200 (or a clean error) instead of the no-fallback error, and SpendLogs shows the fallback leg served"
  status: done
  note: gemini-3.1-pro → 200 via or-gemini-3.1-pro-preview; SpendLogs rows show gemini-3.1-pro + pro-free failures then OR success. All 3 groups probed.
- item: "ssot.llm-gateway.yml fallback section updated to match"
  status: done
  note: real_name_deployments gained gemini-3.5-flash + gemini-3.1-pro entries; gemini-3.1-flash-lite-image chain updated

## How to verify

```
ssh idc02 'KEY=$(grep ^LITELLM_KEY_ADA= ~/.config/secrets/litellm-keys.env|cut -d= -f2-);
curl -s http://100.123.163.11:4000/chat/completions -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"gemini-3.1-pro\",\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}],\"max_tokens\":5}"'
# -> 200 served by a fallback leg while paid project is capped;
#   SpendLogs: podman exec litellm-db psql -U litellm -d litellm -c \
#   'select "startTime",model,model_group,status from "LiteLLM_SpendLogs" order by 1 desc limit 10;'
```

## Lessons

- Raw paid model_name callers hard-fail only when the paid leg fails AND
  no fallbacks entry exists — the error string "no fallback model group
  was found for it" now lists every configured group, handy for spotting
  the next unprotected name.
- Adding a fallbacks entry to a model_name that is itself a leg in other
  chains (gemini-3.1-flash-lite-image inside `image`) silently changes
  those chains — they recurse into the new sub-chain. Here it was
  benign (same effective legs) but check leg-membership before adding.
- dict-leg `disable_fallbacks: true` is required whenever a fallback leg
  is a model_name that has its own fallbacks entry (flash-image <->
  lite-image would otherwise ping-pong).
- litellm container restart takes ~70s to health on idc02; paid
  deployments already in cooldown are skipped outright, so post-change
  probes can serve from fallback legs without re-failing the primary.
- The GCP spend cap re-engaged within days of the 2026-12-23 lift —
  gemini-wallet-watch quota transitions remain the early-warning source.
