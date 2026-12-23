# nest-agent.py durable outbox (card chaba-phone-store-forward)

Status: **module written + unit-verified, NOT yet applied on-device** —
chaba-phone was tailnet-down ~2h during the 2026-12-23 dispatch
(watchdog ssh_fail_age >4000s, no adb endpoint), so `~/nest-agent.py`
could not be read or patched. Apply when the phone is back.

## What exists

- `scripts/host/chaba-phone/nest_outbox.py` — stdlib-only JSONL spool,
  mirror of the Android `dev.chaba.phone.agent.Outbox` (chaba-phone
  branch `dispatch/20261223-store-forward`, commit 732b546).
- Same semantics both sides: `~/outbox.jsonl` spool, ordered flush,
  30s→×2→30min backoff, battery <15% defer (termux-battery-status),
  cap 200 evicting oldest telemetry→heartbeat→board-event→location,
  phone-cmd-result never dropped, UUID idempotency keys
  (`request_id` on /comment, `idem` on /job — board-api dedupes both).

## Apply steps (on the phone, via idc03 ssh jump)

1. `scp scripts/host/chaba-phone/nest_outbox.py tony@100.92.65.6:~/nest_outbox.py`
   (from idc03: `scp -i ~/.ssh/id_ed25519_phone -P 8022`).
2. In `~/nest-agent.py`:
   - `from nest_outbox import Outbox` and `outbox = Outbox()` near the
     other globals; `outbox.start()` once at agent start (before the
     main loop — the flush thread is a daemon).
   - Replace every board-bound POST (`requests.post`/`urllib` to
     idc03.taila0626a.ts.net:10000 `/job`, `/comment`, `/respond`,
     `/action`) with `outbox.enqueue(kind, path, payload)`:
     - heartbeat /job honor-x5d posts → `enqueue("job-heartbeat", "/job",
       body, coalesce=True)` — coalesce keeps only the newest queued beat.
     - `phone-cmd:` result comments → `enqueue("phone-cmd-result",
       "/comment", body)` — never dropped, deduped by request_id.
     - location pings → `enqueue("location-ping", "/job", body)`.
     - periodic telemetry batches (if any) → `enqueue("telemetry-batch",
       ...)` — first to be evicted at cap.
   - Leave GETs (command polling, /board reads) direct — reads don't queue.
   - Optional: expose `outbox.stats()` in the `status` command output,
     same as the app's `outbox{}` section in `phone-cmd status`.
3. Restart via `svc.sh` (or `bash ~/start-all.sh`) and verify:
   - `tail -f ~/outbox.jsonl` shows appends; `ls -la ~/outbox.jsonl`
     drains to 0 lines after flush.
   - Airplane-mode test: enable airplane mode, run `phone-cmd status`
     + `phone-cmd location` from a card comm, disable airplane mode →
     queued items flush in order; `kill %1` mid-queue → restart →
     nothing lost (spool replays, idempotency keys dedupe).

## Caveats

- nest-agent.py source was not available to this dispatch — integration
  points above are by convention (its post helper); adjust names to the
  real file. If nest-agent has no single post helper, wrap the two or
  three call sites directly.
- `/respond` and `/action` are user-initiated writes — keep them direct
  (they need the live response); only agent-initiated posts queue.
- The app-side Outbox and this module share the spool FILENAME
  (`outbox.jsonl`) but live in different homes (app filesDir vs ~/) —
  no collision.
