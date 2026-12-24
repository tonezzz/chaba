# Dispatch outcome — re-mint exhausted OpenRouter bench key (OPS-2528)

Card: `re-mint-exhausted-openrouter-bench-key-r-b255fe` · host: tony-omen · 2026-12-15 19:22

## Result: NO-OP — work already completed and merged by prior dispatch

This card was re-dispatched (task `20261215-192241-found-2026-12-15-during-openco`)
after it was already finished. Card YAML shows `action.status: done`,
`verified: true`, column `review`; the earlier dispatch
(`20261215-120215-found-2026-12-15-during-openco`, runner idc02) completed all
four work items and its branch merged to origin/master as `a02285a9719`.

### What the prior dispatch did (verified in repo)

- Re-minted the exhausted `OPENROUTER_BENCH_API_KEY` via the OpenRouter
  **provisioning API** (`POST /api/v1/keys`, management key `or-management.txt`
  on idc03) — no Tony dashboard step needed. New key `sk-or-v1-f1a…1a8`,
  $30 limit with `limit_reset=weekly` verified via `/api/v1/auth/key`,
  expires 2027-06-30; old key deleted.
- `litellm.env` updated on idc02 (live gateway) + idc03 (dormant copy);
  litellm restarted green.
- `docs/ssot/infrastructure/ssot.llm-gateway.yml` `openrouter_bench_key`
  marked **RESTORED 2026-12-15** (lines ~217-236); secrets/rotate steps in
  `ssot.secrets.yml`; job trail at
  `docs/ssot/jobs/infrastructure/2026-12-15-openrouter-bench-key-remint.yml`.
- ocb-model-verify showed `litellm/or-claude-fable-5.1` ok on all 5 hosts —
  done-when (≥3) exceeded. `paid_frontier` lane claimable → OPS-2523
  unblocked. ADA-2530 filed for the dead `or-gemini-2.5-flash` upstream route.

### This session's verification

- `curl http://100.102.134.91:4000/health/liveliness` → `"I'm alive!"`
  (gateway edge on idc03 → idc02 backend up).
- Prior outcome doc: `dispatch-outcome-20261215-120215-found-2026-12-15-during-openco.md`.

### How to verify

```
curl -s http://100.102.134.91:4000/health/liveliness
git log --oneline --all | grep a02285a  # merged SSOT update
grep -n 'RESTORED' docs/ssot/infrastructure/ssot.llm-gateway.yml
```

lessons:
- Duplicate dispatches of the same card can arrive hours after completion — check `action.status`/`verified` and `git log -S` on the SSOT entry before redoing work; a `no-op:` card comms is the correct finish.
- OpenRouter provisioning API (`POST /api/v1/keys` with the `or-management.txt` management key) can mint/patch/delete OR keys with per-key budgets — no dashboard or Tony action needed for bench-key re-mints.
- OR `/api/v1/auth/key` on a key shows `limit_reset` — always re-verify it applied; the 2026-11-25 mint silently got a lifetime cap instead of weekly.
