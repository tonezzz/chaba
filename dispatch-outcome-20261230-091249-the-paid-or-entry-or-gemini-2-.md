# Dispatch outcome — or-gemini-2.5-flash upstream deprecated (or-gemini-25-flash-upstream-deprecated)

## What was done

Chose spec option **(b) remove** — the dead paid `or-*` entry
`or-gemini-2.5-flash` is deleted from `stacks/idc02/litellm/config.yaml`,
with its paid-OR slot in the `gemini-2.5-flash` dead-name fallback chain
repointed to `or-gemini-3.5-flash` (the live OR flash lane on the same
bench key).

### Why (b) over (a)/(c)

- OR's live `/api/v1/models` catalog (491 entries, fetched 2026-12-30)
  still lists `google/gemini-2.5-flash-lite` but has **no**
  `google/gemini-2.5-flash` — there is no "gemini-2.5 successor slug" to
  repoint to; successors are the already-wired 3.x family.
- Direct gateway probe (litellm-probe key): `model=or-gemini-2.5-flash`
  → `litellm.NotFoundError … google/gemini-2.5-flash is no longer
  available on OpenRouter: no provider serves this model anymore` —
  key-independent, matching the card.
- `LiteLLM_SpendLogs`: 6 calls/30d, last 2026-12-05 — dead weight.
- `LiteLLM_VerificationToken.models`: **zero** restricted keys carry
  `or-gemini-2.5-flash` (`= ANY(models)` empty) — the spec's "drop it
  from virtual-key allowlists" was a no-op; unrestricted keys need no
  edit (route 404s once gone).
- Reference audit before removing: only live reference was the
  `gemini-2.5-flash` fallback chain leg; no `evals/opencode-lane`
  profile allowlists it; `bench.py` uses `-lite` (still live);
  `stacks/idc03/litellm/config.yaml` is the FROZEN rollback snapshot —
  deliberately untouched (route truth = idc02 only).
- Both host picker maps (`~/.config/opencode*/opencode.json` on idc02)
  already had the entry `disabled: true`; the hourly
  `opencode-models-sync --write` job prunes the serve-picker row once
  the exec checkout picks up the merged config (verified: `--check`
  now reports only the expected `serve_route_missing` for that row).

## Files changed (commit on dispatch/20261230-091249-…)

- `stacks/idc02/litellm/config.yaml` — model_list entry removed
  (removal comment per or-free-north-code precedent); chain leg
  `or-gemini-2.5-flash` → `or-gemini-3.5-flash`.
- `scripts/devnest/verify-opencode-models.py` — dropped the name from
  `SLOW_PROBE_MODELS`.
- `docs/ssot/infrastructure/ssot.llm-gateway.yml` — bench-key or-*
  enumeration 7→6 + removal note; `gemini-2.5-flash` chain tag updated.
- `docs/ssot/jobs/infrastructure/2026-12-30-or-gemini-25-flash-route-removal.yml`
  — decision/evidence/deploy trail.

## Verification

- `yaml.safe_load` + fallback-leg resolution: 55 model_names, 25
  chains, **zero unresolved legs**.
- `sync-opencode-models.py --from-config <edited> --check`: no
  `profile_route_missing`; only new finding is the expected serve
  picker row the sync job self-prunes post-merge.
- `verify-opencode-models.py` live run on idc02 2026-12-30T02:18Z:
  `gateway_ok=true`, counts `ok=29 fail=15 key_denied=6 off=65`,
  `toggled=[]` — clean; MDDB `ocb-model-verify/idc02` refreshed.
- Live 404 probe above = pre-deploy baseline. **Deploy is repo-only**:
  live `~/.config/litellm/config.yaml` converges via gated
  `litellm-idc02-migration.yml` (`-e litellm_migration_approved=true
  -e card_id=…`, file copy, no restart) and takes effect on the next
  litellm restart (weekly `litellm-restart.timer` Sun 06:30 +07 or
  manual). Post-deploy check: `GET /v1/models` lacks the name;
  `model=gemini-2.5-flash` still walks its chain onto
  `or-gemini-3.5-flash`.

## Deploy follow-up (not done — gated apply + restart required)

Route stays live-but-404 until the migration playbook runs and litellm
restarts. If a faster removal is wanted, run the playbook +
`systemctl --user restart litellm` on idc02 — both are gated/manual by
design.

spec_coverage:
  - item: "Decide among (a) repoint to live gemini-2.5 successor slug, (b) remove entry + drop from vkey allowlists, (c) leave documented-dead"
    status: done
    note: "Chose (b); (a) impossible — OR catalog has no gemini-2.5-flash successor slug (non-lite 2.5 gone, only 3.x). Allowlist drop verified unnecessary: zero restricted keys carry the name."
  - item: "Check whether any fallback chain or picker entry still references it before removing"
    status: done
    note: "Only ref was gemini-2.5-flash fallback chain — repointed to or-gemini-3.5-flash; picker entries already disabled, serve row self-prunes via hourly sync; no profile allowlists it."
  - item: "Verify via verify-opencode-models run"
    status: done
    note: "Live run on idc02 2026-12-30T02:18Z clean (gateway_ok, no toggles); direct probe confirms current 404 baseline."

lessons:
  - "OR /api/v1/models is public — GET it before assuming a successor slug exists; google/gemini-2.5-flash had NO successor (only flash-lite survived), which made option (a) a non-starter."
  - "LiteLLM_VerificationToken.models is a Postgres array — query `'name' = ANY(models)` for exact membership; LIKE '%name%' also matches -lite variants."
  - "litellm-probe.env exposes LITELLM_PROBE_KEY (not LITELLM_KEY) — sourcing it and using $LITELLM_KEY yields a 401 malformed-key, not a route verdict."
  - "stacks/idc03/litellm/config.yaml still contains the dead route — it is the FROZEN rollback snapshot; do not 'fix' it, route truth is idc02 only."
  - "Pre-commit ssot-optimize gate runs dev-system-assess.py --metrics-only which does `git rev-list --count master..<b>` over ALL ~895 local branches — expect ~15-25min hook time on this repo; not hung, just slow."
