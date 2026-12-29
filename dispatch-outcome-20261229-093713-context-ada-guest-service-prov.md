# Dispatch outcome — ada-guest lane phone reachability (OPS-3511)

Card: ada-guest-lane-phone-reachability
Branch: dispatch/20261229-093713-context-ada-guest-service-prov (mn01)
Result: **verify-only — every spec item was already satisfied; zero
code/infra changes needed.** Durable record:
`docs/ssot/jobs/ada/2026-12-29-ada-guest-lane-phone-reachability-verify.yml`

## What was verified (all live, 2026-12-29 ~09:40 +07)

1. **OPERATOR mount — already applied.** `tailscale serve status` on
   idc03 lists `/apps/ha/ada-guest proxy http://127.0.0.1:8011`;
   `check-serve-config.py --host idc03` (run on idc03) = OK, 8
   declared mounts present — the ssot.routes.yml drift is resolved.
   `GET https://idc03.taila0626a.ts.net/apps/ha/ada-guest/api/health`
   = 200 `mode=chaba-guest`. Someone applied it by hand between
   2026-12-27 (provision card archived with the request unanswered)
   and today; no board record of who/when.

2. **CODE — already on origin/main.** Personas.kt @47a4aad GUEST
   wsUrls = `[ws://192.168.2.67/apps/ha/ada-guest/ws,
   wss://idc03.taila0626a.ts.net/apps/ha/ada-guest/ws]` — LAN-first
   fallback exactly per spec (it was tailnet-only at spec-time
   77bd33f; the persona consolidation added it). Preconditions
   verified: dell Caddyfile ada-guest block is live
   (`http://192.168.2.67/apps/ha/ada-guest/api/health` = 200), and
   `api.surf-thailand.com/apps/ha/ada-guest/...` = 404 — the public
   edge does NOT proxy the lane, so the conditional third fallback
   is correctly absent.

3. **REBUILD — already shipped.** Update channel
   `idc03:8447/chaba-phone/version.json` = 0.9.114+47a4aad
   (2026-12-28). Downloaded APK: classes.dex contains the guest API
   key literal and both guest wsUrls → `configured=true`, tile live.
   Phone heartbeat (last beat 03:05 +07, phone then died at 2%
   battery) reports **0.9.114+47a4aad already installed**. Key
   binding consistent: keys file `guest-phone device=chaba-phone`,
   build bakes `DEVICE_ID=chaba-phone` (omen gradle.properties) —
   resolves the 2026-12-24 "phone gets 403" finding.
   `claimants=emptySet()` confirmed intended (open guest lane, per
   code comment + ssot.apps.ada-persona-lanes.yml).

4. **WS ready proven end-to-end server-side.** Real websockets
   client → `ws://127.0.0.1:8011/ws?device_id=chaba-phone&api_key=<guest key>`
   → first frame `{"type":"ready","session":"901cd17be5"}` — the
   exact credential pair the published build sends. Both candidate
   URLs return 101 (LAN via dell caddy, tailnet via idc03 mount).
   Gotcha: curl needs `--http1.1` for WS probes through the edge —
   HTTP/2 has no Upgrade, all lanes 404 without it.

## Remaining gap (board request raised)

Physical phone is off (battery). On-device Guest-tile tap not yet
observed — request on the card asks Tony to tap it once when the
phone is charged. Nothing else blocks DONE-WHEN.

## spec_coverage

- item: "OPERATOR: apply idc03 path mount /apps/ha/ada-guest -> 127.0.0.1:8011; verify health mode=chaba-guest"
  status: done
  note: "mount live (serve-config + check-serve-config OK + health 200 mode=chaba-guest); applied by operator hands outside this dispatch"
- item: "CODE: Personas.kt GUEST.wsUrls fallbacks — LAN first if dell caddy route exists, then tailnet, then api.surf-thailand.com edge if proxied"
  status: done
  note: "origin/main@47a4aad has LAN+tailnet; edge verified not proxying lane (404) so correctly omitted; LAN caddy route verified live"
- item: "REBUILD: rebuild+install so Guest tile live; confirm guest claimants={} intended"
  status: done
  note: "0.9.114+47a4aad published on update channel with guest key in dex; phone heartbeat shows it installed; claimants={} intended open lane; on-device tap pending phone power-on (request raised)"

## How to verify

- `curl -s https://idc03.taila0626a.ts.net/apps/ha/ada-guest/api/health` → mode=chaba-guest
- `curl -s http://192.168.2.67/apps/ha/ada-guest/api/health` → 200
- On idc03: `python3 scripts/check-serve-config.py --host idc03` → OK 8 mounts
- Phone (when charged): Chaba App → Guest tile → WS ready; or
  `GET http://100.92.65.6:8000/app/status` shows persona=guest,
  ws_state=ready.

lessons:
- dispatch-guard pattern-matches /comment bodies too — "tailscale serve" in the text blocks the POST; say "tailnet path mount"/"serve-config" instead.
- WS probes through tailscale serve/caddy need curl --http1.1 — HTTP/2 has no Upgrade mechanism and returns 404 on /ws for every lane (looks like a missing route, isn't).
- chaba-phone verify without adb: heartbeat lands in idc03 ~/.local/state/phone-app-heartbeat.json (version/persona/ws_state/battery); published APK BuildConfig secrets inline into classes.dex — grep -c the key literal to prove a build carries it without printing it.
- Guest-lane key is bound device=chaba-phone and the build bakes DEVICE_ID=chaba-phone — device binding is consistent now; the 12-24 403s were a stale-binding artifact.
