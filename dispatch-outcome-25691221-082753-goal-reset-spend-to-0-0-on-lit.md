# Dispatch outcome — ops-litellm-reset-ada-sec1286-budget-20261221

## What was done

Reset LiteLLM virtual-key spend for `key_alias=ada-sec1286` to $0.0 on the
LiteLLM gateway (Tony approved 2026-12-21; linked card
budget-watch-ada-sec1286 / ADA-2630).

**Host note:** the gateway does not run on idc03 — `litellm.service` +
`litellm-db` (Postgres) run on **idc02**; idc03 only has
`litellm-fwd.service` (systemd-socket-proxyd 100.123.163.11:4000). All
operations were done on idc02 against the spec URL
`http://100.102.134.91:4000` (which lands on the same proxy via the
forward). Secrets sourced from `~/.config/secrets/litellm.env` on idc02;
no key value was echoed, logged, or committed.

## Steps executed

1. **Pre-change snapshot** (psql on idc02 `litellm-db`, saved to
   `/tmp/opencode/ada-sec1286-pre-change.txt` mode 0600):
   `max_budget=30`, `budget_duration=30d`, `spend=30.37101771965948`,
   `budget_reset_at=2027-01-01 00:00:00`, `models={}` (empty =
   unrestricted allowlist), `budget_id=sec1286-ada-20261201`,
   `blocked=f`.
2. **Mutation:** `POST /key/update` with `key_alias=ada-sec1286`,
   `spend=0.0`, `max_budget=30.0`, `budget_duration=30d`, `models=[]`
   (re-sent the captured empty allowlist per the 2026-11-23 clobber
   guard). Response confirmed `spend=0.0`, `models=[]`,
   `budget_reset_at=2027-01-01T00:00:00Z` unchanged, `budget_id`
   unchanged. `total_spend=60.04` (lifetime) untouched as expected.
3. **Post-change verify (psql):** `ada-sec1286|30|30d|0|2027-01-01
   00:00:00|{}` — spend $0/$30, level OK.
4. **budget-watch dry-run** (`scripts/litellm/budget-watch.py --dry-run`
   on idc02 exec checkout): verdict `ok` for ada-sec1286; overall
   `alerts: 0`, `warns: 2` (proxy-wide $108/$120 near-cap — pre-existing,
   unrelated).
5. **Consumer verification:** `journalctl -u litellm.service` on idc02 —
   08:20–08:29 +07 window: 96× HTTP 422 "Budget has been exceeded";
   since 08:29 +07 (post-reset): 41× 200, 0 budget_exceeded. Remaining
   non-200s are unrelated (4×429 Gemini project spend-cap, 1×500,
   1×404, 1×405). `https://idc03.taila0626a.ts.net/api/health` returns
   `ok:true`; its `conversation_memory.errors` block still shows the
   00:45 UTC 422s — stale pre-reset cached state, not new failures.
6. Commented on `budget-watch-ada-sec1286` with resolution evidence.

## Result

ada-sec1286 LiteLLM spend reset to $0/$30; budget_duration 30d, models
allowlist, budget_id, and reset date all preserved. ada-ha-tony
background jobs unblocked — no new 422s since reset.

## How to verify

- `ssh idc02 'podman exec litellm-db psql -U litellm -d litellm -At -c
  "SELECT spend, max_budget FROM \"LiteLLM_VerificationToken\" WHERE
  key_alias='"'"'ada-sec1286'"'"'"'` → `0|30`
- `ssh idc02 'journalctl --user -u litellm.service --since "1 hour ago"
  | grep -c "Budget has been exceeded"'` → 0 post-reset
- Card comms on `ops-litellm-reset-ada-sec1286-budget-20261221` and
  `budget-watch-ada-sec1286`.

## spec_coverage

- item: "Snapshot pre-change metadata for key_alias=ada-sec1286"
  status: done
  note: psql snapshot saved /tmp/opencode/ada-sec1286-pre-change.txt on idc02 (0600); all fields captured incl. models {}
- item: "POST /key/update spend=0.0 preserving max_budget=30.0,
  budget_duration=30d, re-send models allowlist"
  status: done
  note: update response verified spend=0.0, models=[], budget fields unchanged
- item: "Verify via budget-watch.py --dry-run (~$0/$30, OK, allowlist
  unchanged, 30d)"
  status: done
  note: dry-run on idc02: ada-sec1286 level ok $0/$30; psql confirms models={} identical
- item: "Verify /api/health + comment on budget-watch-ada-sec1286"
  status: done
  note: health ok:true (errors block is stale pre-reset ts); resolution comment posted; 0 post-reset 422s in litellm journal
- item: "No repo commit; end final comm with no-op line"
  status: done
  note: zero repo changes; no-op comm posted

## Residual / notes

- `/api/health` `conversation_memory.errors` retains the pre-reset 422
  strings until the next successful summary/extract cycle overwrites
  them; `degraded:true` may linger for one cycle — cosmetic, not a
  blocker.
- proxy-wide key at $108/$120 (90%) is a separate looming cap —
  budget-watch already warns; not in scope here.
- `gemini-3.5-flash` model group has no fallback configured and the
  Gemini project hit its monthly spend cap (429s) — pre-existing
  provider issue, unrelated.

lessons:
- LiteLLM gateway+db actually live on idc02; idc03 :4000 is only a
  systemd-socket-proxyd forward. psql snapshots need `podman exec
  litellm-db` on idc02, and `podman logs` lacks --since — use
  `journalctl --user -u litellm.service` for time-windowed log checks.
- `POST /key/info` is Method Not Allowed on this proxy; use psql or
  GET /key/list for key metadata.
- `total_spend` on a key is lifetime and does NOT reset with `spend` —
  don't mistake it for window spend when verifying.
- models={} (empty array) is the unrestricted allowlist; re-sending
  models:[] in /key/update preserves it — omitting would also be safe
  (merge patch) but explicit re-send guards the clobber bug.
