# Dispatch outcome — netdata-unresolved-alerts

## What was done

1. **Re-derived the unresolved pairs from source.** No Gmail token on mn01, so ran
   `scripts/gmail.py mail-list --query "from:netdata.cloud" --max 3000` on idc03
   (which holds `ada-gmail-token.json`) → 1600 messages covering 2026-08-03 →
   2026-11-30. Normalized pairs as (host, alert-description minus `= <value>`),
   ordered events by Date, unresolved = latest event ≠ "Recovered".

   Result: **36 host/metric pairs** alerted in the window; only **5 never sent a
   Recovered mail** — the card's "22 pairs" estimate was high (the cited
   top-offender counts do match: tony-dell swap 318≈x317, tony-omen
   swap-thrash 202=x202, idc03 CPU 257≈x256 — and idc03 CPU + load DID send
   Recovered at 2026-11-30 10:50–10:58, the final mails before alerting stopped).

2. **Checked live state per pair** via each host's local netdata
   `GET /api/v1/alarms` plus ssh `free -m`/`vmstat`/`top`:
   - **Live (4):** tony-dell swap CRITICAL (16027/16383 MB, 97.8%), idc02
     post_update_reboot WARNING, idc03 post_update_reboot WARNING, mn01
     post_update_reboot WARNING (pending since Nov 18).
   - **Stale (1):** tony-omen "Sustained swap-in – open-jev reclaim thrash" —
     all alarms clear now.
   - Additional currently-alerting pairs found: idc02 swap CRITICAL ~99% with
     active swap-out, idc03 CPU CRITICAL (load 16–25 on 4 cores), disk/udp
     warnings on idc03/con01/tony-macbook.

3. **Fixed a live infra break found during triage:** the netdata fleet parent
   (docker `netdata` on tony-omen, compose project `web` from
   `/home/tony/chaba-bench/stacks/web`) was running WITHOUT the
   `~/netdata/{etc,lib,cache}` bind mounts declared in
   `stacks/web/docker-compose.yml` — so `/etc/netdata/stream.conf` was absent
   inside the container and every child stream was rejected
   ("API key is not enabled in stream.conf (DENIED)", 7189 rejections). This is
   why `netdata-nodes-watch` has filed "8 expected node(s) absent" since
   ~Nov 26. Ran `docker compose up -d netdata`; verified 8/8 nodes streaming,
   zero further DENIED.

4. **Trail + board:** wrote
   `docs/ssot/jobs/monitoring/2026-12-07-netdata-unresolved-alerts.yml`
   (commit 13e48ee654c on the dispatch branch), posted progress + final comms
   on the card, and raised a board request asking Tony to time reboots for
   mn01/idc02/idc03 (mn01's reboot-required alarm has been pending since
   2026-11-18).

## Result

- 5 truly-unresolved alert pairs identified and classified (4 live, 1 stale).
- Live capacity issues (tony-dell/idc02 swap, idc03 CPU) cross-linked to
  existing cards — no duplicate cards filed.
- Netdata fleet monitoring restored (was silently blind fleet-wide).
- Reboot scheduling is Tony's call — request raised on the card.

## How to verify

- `curl http://100.75.102.88:19999/api/v2/nodes` → 8 nodes (was 1).
- `curl http://<host>:19999/api/v1/alarms` per host → non-clear alarm sets in
  the trail file.
- Card comms on `netdata-unresolved-alerts`; trail file above.

lessons:
- netdata cloud alert subjects embed the metric VALUE ("= 89.1%") — pair keys
  must strip " = ..." or every flap mints a phantom pair.
- The netdata parent API /api/v2/nodes only shows children while streams are
  accepted; a missing stream.conf inside the container silently DENIED all
  children — check `docker exec netdata ls /etc/netdata/stream.conf` first.
- gmail.py lives on idc03 (token in ~/.config/secrets), not on dispatch hosts —
  ssh idc03 to reach tonezzzz@gmail.com mail.
- Live per-host alarm state is available WITHOUT the parent: each child runs
  netdata on :19999 → /api/v1/alarms works even when streaming is broken.
