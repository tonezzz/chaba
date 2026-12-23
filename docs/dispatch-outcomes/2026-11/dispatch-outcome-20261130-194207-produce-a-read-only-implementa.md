# Dispatch outcome — notebook 663ef269 repair plan (read-only)

## What was produced

`docs/ssot/jobs/ada/2026-11-30-notebook-663ef269-repair-plan.yml` — a
read-only implementation plan covering exactly what the task asked:

- **Failure model (verified against source, not assumed):**
  `RPCResponseTooLargeError` is teng-lin/notebooklm-py's streamed-RPC byte
  cap. `MAX_RPC_RESPONSE_BYTES = 50 MiB` covers every RPC; only `chat.ask`
  gets the raised 256 MiB `chat_response_max_bytes` (upstream fix for
  issue #1836, ~270+ sources). Confirmed the pinned `notebooklm-py==0.8.2`
  already contains that fix and that **latest 0.8.6 still caps non-chat
  RPCs at 50 MiB** — so a plain version bump does not repair this.
- **Exact repoint list:** repo (`scripts/ada/lane-retention.py:98`
  `NB_MEMORY` serving lanes tony/kk/chaba/dev; SSOT group-map text in
  `ssot.apps.ada_ha.yml:112`; history note in the 2026-11-17 lane-retention
  job doc) + ~11 host env files under `~/.config/secrets/` on idc03
  (tony-ha, kk-ha, ada-ha, ada-chaba, ada-dev, ada-kk-dev backend.envs +
  ada-chaba.env), tony-omen (ada-dev, ada-kk-dev), mn01 standby
  (ada-ha-tony/michael.env), con01 standby (self-heals via secrets tarball)
  + `NOTEBOOKLM_REST_KEY_SCOPES` on idc02 `notebooklm-rest-api.env` (the
  ada-tony key allowlist — without it every call to a new notebook 403s).
  Var names to grep: `NOTEBOOKLM_NOTEBOOK_IDS_JSON`, `NOTEBOOKLM_NOTEBOOK_ID`,
  `NOTEBOOKLM_MEMORY_NOTEBOOK_ID` — match on the literal `663ef269`, not
  var names.
- **Not-affected list (verified):** KB-sync notebook fdfd3483, Devin
  archive 009b3efe, transcript-archive c36cd0fc (a different job — easy to
  confuse with lane-retention), michael's 1c12d5c8, other group notebooks,
  nlm_batch ephemeral notebooks.
- **Trade-offs:** rotate (recommended — fixes all RPCs, zero code risk,
  precedent exists from the 2026-11-25 repoint) vs bump notebooklm-py
  (not a fix; do as hygiene for 0.8.5/0.8.6 auth fixes) vs raise-the-cap
  patch (optional stopgap via `chat_response_max_bytes` /
  `MAX_RPC_RESPONSE_BYTES` — both verified patchable in 0.8.2) vs split
  (right long-term, needs shard routing that doesn't exist — defer).
- **Validation commands:** `nlm notebook get <id> --json | jq
  .source_count` on mn01 (mcp-cli has no size cap — isolates the problem),
  `podman logs notebooklm-rest | grep RPCResponseTooLargeError` on idc02
  (verified the log line literally contains the class name AND the failing
  RPC method via `type(exc).__name__` in executor.py), plus per-method
  breakdown, `pip show notebooklm-py` version check, scoped-key 502/200
  probe, and the post-repair checklist.

## Key findings beyond the brief

- `nlm`/notebooklm-mcp on mn01 is **notebooklm-mcp-cli** (jacob-bd), a
  different codebase with no RPCResponseTooLargeError — transcript uploads
  via lane-retention likely still work; only the REST surface is broken.
- notebooklm-py exists in exactly one deployment (notebooklm-rest on
  idc02); requirements pin is the only pin in the repo.
- notebooklm-mcp container image has no Containerfile in this repo — its
  package versions are a host-side check, noted in the plan.
- Open question flagged: whether ada-voice still writes per-session
  transcripts to the memory group (SSOT says yes, lane-retention doc
  implies the path died) — that determines if double-archival explains the
  fast growth to the cap.

## How to verify

Read `docs/ssot/jobs/ada/2026-11-30-notebook-663ef269-repair-plan.yml`.
Nothing was executed — no host access, no notebook created/rotated, no
config repointed, no commits. The plan's `validation.pre_repair_diagnostics`
block is the exact read-only command set to run before approving rotation.
