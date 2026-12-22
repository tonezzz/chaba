# Dispatch outcome — ada-hub DONE-WHEN acceptance recorded (spec-gap-of-spec-gap-spec-gap)

**Card:** ada-hub-persona-media-pwa-spec-gap-spec-gap-spec-gap (chain: ada-hub-persona-media-pwa → -spec-gap → -spec-gap-spec-gap → this)
**Branch:** dispatch/20261222-154500-remainder-of-ada-hub-persona-m · runner idc02
**Scope:** ONLY the uncovered item — `DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source`. P0–P4 already merged; not redone.
**Trail:** docs/ssot/jobs/ada/2026-12-22-ada-hub-donewhen-acceptance.yml

## What this dispatch did

No code changes — the last uncovered spec item was the literal human
acceptance gate, and **Tony answered it while this card was queued**.

- Found board request `done-when-needs-your-hands-on-pass-every-024dd6`
  on parent `ada-hub-persona-media-pwa-spec-gap-spec-gap` (raised by the
  14:44 con01 dispatch) **answered at 2026-12-22 15:35 +07**:
  `status=answered`, answer = **"Verified — all flows work on my
  devices"** (selected option). That is the DONE WHEN pass: open
  /apps/ada/ on phone+macbook, switch personas, play a KK track with
  viz, browse Immich recents.
- Re-sanity-checked the live edges (~15:50 +07): tony-dell
  `/apps/ada/` 200 with app.js 26024B (post-P4 build), idc02
  `/apps/ada/` 200, `/apps/immich/api/server/ping` → `{"res":"pong"}`,
  `/apps/viz/` 200, persona `/api/health` 200 ×3 on idc03
  (ada-tony/ada-michael/ada-kk), navidrome REST alive (auth-gated as
  expected). Nothing regressed since the 15:07 verification.
- Stamped `spec_verified: 2026-12-22` on this card AND the parent
  spec-gap-spec-gap card via `POST /card-set` (the schema nag was
  outstanding on both; refs are the same infra identifiers verified
  live today).

## Evidence chain for DONE WHEN

| Clause | Evidence |
|---|---|
| Tony opens /apps/ada/ on phone+macbook | Tony's board answer 15:35: "all flows work on my devices" |
| switches personas | same + 3× `/api/health` 200 live re-check |
| plays KK track with viz | same + prior headless navidrome 206-stream/viz verification (outcome 144442) |
| browses Immich recents | same + `/apps/immich` ping pong live re-check |
| all tailnet | every URL exercised is `*.taila0626a.ts.net` (144442 audit) |
| no passwords in page source | 144442 grep of served source: 0 hits for navidrome pw/token, IMMICH_API_KEY, 3× lane keys |

## Residuals (not this card's scope, already tracked)

- `ada-kk` edge route still 404 on tony-dell — OPS-3014 stale Caddyfile
  inode; non-fatal (voice ws dials idc03 directly) and Tony's device
  pass succeeded regardless. Container recreate pending on
  `web-srv-caddy-stale-bind-mount`.
- ada-kk Gemini provider cap was a caveat in the request; Tony's
  "all flows work" answer is the acceptance of record.

spec_coverage:
  - item: "DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source"
    status: done
    note: "Tony answered the hands-on board request on the parent card 2026-12-22 15:35 +07: 'Verified — all flows work on my devices' (request done-when-needs-your-hands-on-pass-every-024dd6, status=answered). Machine-checkable clauses re-verified live this dispatch ~15:50 +07 (hub 200 both edges, immich ping pong, viz 200, persona health 200 x3); full headless evidence in dispatch-outcome-20261222-144442."
  - item: "verification evidence — hub build live on canonical edge"
    status: done
    note: "re-checked: tony-dell /apps/ada/ 200, app.js 26024B; idc02 /apps/ada/ 200"
  - item: "verification evidence — persona switch surface"
    status: done
    note: "re-checked: /api/health 200 on ada-tony/ada-michael/ada-kk via idc03 edge routes"
  - item: "verification evidence — Immich recents + viz"
    status: done
    note: "re-checked: /apps/immich/api/server/ping pong, /apps/viz/ 200 on tony-dell edge"
  - item: "schema hygiene — spec_verified stamp"
    status: done
    note: "POST /card-set spec_verified=2026-12-22 on this card + parent spec-gap-spec-gap"

lessons:
  - "spec-gap chains bottom out when the uncovered item is a human acceptance gate — verify every machine-checkable clause, raise a board request with clickable options early, and let the NEXT dispatch record the answer; do not re-verify what Tony already accepted"
  - "board request answers land on the PARENT card's requests[], not the auto-carded child's — check parent comms before assuming the human gate is still open"
  - "/card-set requires a `reason` field (routing edits are audited) — bare {id,set} returns 400"
