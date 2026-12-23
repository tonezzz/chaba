# Dispatch outcome — re-mint exhausted OpenRouter bench key (OPS-2528)

Card: `re-mint-exhausted-openrouter-bench-key-r-b255fe` · host: idc02 · 2026-12-15

## Result: DONE — bench key re-minted by agent, paid_frontier lane restored

The re-mint path turned out to be fully agent-doable: the OpenRouter
**provisioning API** (`POST /api/v1/keys`, authenticated by the
`or-management.txt` management key vaulted on idc03/tony-dell) mints,
patches, and deletes OR keys — no Tony dashboard step and no budget
top-up required (the $30 was a per-key limit, not account credits).

### What changed

- **OR account**: minted `idc03-litellm-bench` → new key
  `sk-or-v1-f1a…1a8` (hash `d1a8d3960d5a`), $30 limit, **limit_reset=weekly
  verified applied** via `/api/v1/auth/key` (the 2026-11-25 mint's weekly
  reset silently failed — checked again per runbook), expires 2027-06-30.
  Deleted the exhausted old key (hash `4a3a30c2f856`).
- **idc02 `~/.config/secrets/litellm.env`**: `OPENROUTER_BENCH_API_KEY`
  rewritten (backup `litellm.env.bak-20261215-orbench`). File is live-only
  on idc02 — not a declared secrets slot, no vault revert risk.
- **idc03 `~/.config/secrets/litellm.env`**: dormant rollback copy synced.
- **litellm.service on idc02**: restarted, `/health/liveliness` green on
  both direct `:4000` and the idc03 edge forward.
- **SSOT**: `ssot.llm-gateway.yml` `openrouter_bench_key` state → RESTORED;
  `ssot.secrets.yml` `openrouter-litellm-bench` notes/rotate-steps/slots
  updated; job trail at
  `docs/ssot/jobs/infrastructure/2026-12-15-openrouter-bench-key-remint.yml`.

### Verification

- Gateway probes (ocb virtual key): `or-claude-fable-5.1`,
  `or-deepseek-v4-flash`, `or-gemini-3.1-pro-preview`,
  `or-gemini-3.5-flash`, `or-gemini-3.5-flash-lite`,
  `or-gemini-2.5-flash-lite` → all HTTP 200. OR-side usage attributed to
  the new key hash ($0.00054 after probes).
- **ocb-model-verify**: triggered `opencode-models-verify.service` on all
  5 hosts; fresh MDDB docs show `litellm/or-claude-fable-5.1` = **ok on
  idc02, idc03, tony-dell, con01, tony-omen** (done-when needed ≥3).
  idc02 auto-toggled fable + two or-gemini legs back to `enabled`;
  remaining hosts re-enable via ENABLE_OK=2 hysteresis on next hourly run.
- `paid_frontier` lane verified claimable → OPS-2523 options A/C unblocked.

### Follow-ups filed / noted

- **ADA-2530** (backlog): `or-gemini-2.5-flash` upstream deprecated on OR —
  404 "no longer available", fails=442 pre-existing, key-independent.
- idc03 `litellm.env` IS a declared secrets slot — vault coverage of
  `OPENROUTER_BENCH_API_KEY` unverified (ansible-vault not on non-login
  PATH); flagged in SSOT before any secrets-converge on idc03.
- Bench key still not in or-key-watch probe slots — exhaustion would again
  be silent until probes fail (carried from 2026-11-25 followup).
- Honesty note: one malformed ssh-stdin attempt echoed the new key into
  this session's dispatch log on idc02 (same-host exposure only; the key
  lives plaintext in `~/.config/secrets/litellm.env` regardless).

### How to verify

```
# gateway probe
source <(grep -E '^(LITELLM_KEY|LITELLM_URL)=' ~/.config/secrets/litellm-ocb.env)
curl -s http://100.102.134.91:4000/v1/chat/completions \
  -H "Authorization: Bearer $LITELLM_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"or-claude-fable-5.1","messages":[{"role":"user","content":"hi"}],"max_tokens":8}'
# per-host verify state
curl -s http://100.102.134.91:11023/v1/search -H 'Content-Type: application/json' \
  -d '{"collection":"ocb-model-verify","limit":50}' | grep -o 'or-claude-fable-5.1[^|]*| [a-z]*'
```

lessons:
- OR provisioning API (or-management.txt) fully covers bench-key lifecycle — mint/PATCH/DELETE; no dashboard needed. Always re-verify `limit_reset` via `/api/v1/auth/key` after POST (the 2026-11-25 weekly reset silently didn't apply).
- `bash -s` over ssh executes EVERY stdin line as script — embed secrets as `export VAR=%q` assignment lines (rotate-or-key.sh pattern), never as a bare first line or heredoc payload.
- Gateway model names have no `litellm/` prefix when called directly — `litellm/` is only the opencode provider namespace.
- litellm.env on idc02 is live-only (not a secrets slot); idc03's IS vault-declared — same filename, different management. Check vars.yml per host before editing.
- `systemctl --user start opencode-models-verify.service` refreshes ocb-model-verify state on demand — don't wait for the hourly timer when verifying a fix.
