# Dispatch outcome — ops-mddb-write-storm (diagnosis 2026-12-15 ~14:00 ICT)

## What I found

The 2026-12-15 incident had **recurred**: `ssot-mddb-sync.timer` on tony-omen
was still `enabled` after the first mitigation (only the running units were
stopped), so it refired and `ssot-mddb-sync.service` re-wedged at
2026-12-17 01:55 ICT — still `activating` ~44h later (the same
urllib3 `Retry(total=5)` POST-/add amplification mechanism, script
unchanged). Server side had NOT re-stormed this time: mddb-cms :11027
/health 200 in 0.40s, embed queue 137/4000 dropped=0 (vs 4000/4000
dropped=236 during the storm), leader :11023 queue 10/1000 dropped=0,
embed-pool-shim primary upstream healthy (684 wins / 0 fails, dead
upstreams evicted — the 2026-12-18 embed-storm resilience work holds).

## What I did

1. **Stopped the flood source (durably this time)** via the governed
   `ansible/playbooks/unit-lifecycle.yml` playbook, `--limit tony-omen`,
   `card_id=ops-mddb-write-storm`:
   - `ssot-mddb-sync.timer` → stopped **and disabled** (the 2026-12-15
     fix left it enabled — that is why it recurred).
   - `ssot-mddb-sync.service` → stopped twice (first stop raced the
     still-active timer, which refired a new pid within seconds — the
     documented Persistent=true trap). Verified: service `failed`
     (SIGTERM mid-run, cosmetic), timer `inactive`/`disabled`, no
     `sync-ssot-to-mddb.py` process remains.
   - Re-enable is owned by card `ops-ssot-sync-scope-fix` (dispatched
     same wave, already running) after its script fix lands — I posted
     a heads-up comment there.
2. **Retried the wiki write (action 3)**: the report content survived
   in MDDB `ada-cms-pages` key `tg-channels-control-surface`; only the
   wiki mirror was lost. Hand-converted markdown→wikitext and wrote it
   via board-api `POST /wiki/page` → **Infrastructure:TG-Channels-Control-Surface**
   on wiki.h3.gizmo-thailand.com (pageid 578, revid 2071, result Success).
3. **Follow-ups (action 4)** were already carded before this dispatch:
   `ops-ssot-sync-scope-fix` (circuit-breaker + kanban/cards exclusion,
   in flight), `ops-mddb-watchdog-write-probe` (write-latency canary,
   backlog — /health stayed green through BOTH wedges), and
   `mddb-embed-storm-resilience-jobruns-breaker` (done 2026-12-18).
   No new cards needed.

## Files changed

- `docs/ssot/jobs/mddb/2026-12-18-write-storm-recurrence-ssot-mddb-sync.yml`
  — incident trail: recurrence evidence, actions, verified state,
  follow-up ownership.
- `dispatch-outcome-20261218-214635-diagnosis-2026-12-15-14-00-ict.md`
  — this file.

## How to verify

- `ssh tony-omen 'systemctl --user is-active ssot-mddb-sync.timer
  ssot-mddb-sync.service; systemctl --user is-enabled
  ssot-mddb-sync.timer'` → `inactive` / `failed` / `disabled`.
- `curl -m10 http://100.102.134.91:11027/health` → 200;
  `curl -m10 http://100.102.134.91:11027/v1/vector-stats` →
  `queue.depth` ~hundreds/4000, `dropped: 0`.
- Wiki: https://wiki.h3.gizmo-thailand.com/index.php?title=Infrastructure:TG-Channels-Control-Surface
  (Infrastructure: is Lockdown-protected — view requires an inhouse
  account; the API edit returned `result: Success`).
- Card comms on `ops-mddb-write-storm` and `ops-ssot-sync-scope-fix`
  carry the same summary.

## Notes / risks

- `ssot-mddb-sync.service` shows `failed` (not `inactive`) — expected
  after SIGTERM mid-run; harmless while the timer is disabled.
- The root-cause script fix is NOT in this dispatch — it belongs to
  `ops-ssot-sync-scope-fix`, which is running concurrently. Until it
  lands and the timer is re-enabled + verified, SSOT→MDDB sync on
  tony-omen is OFF (infrastructure-ssot collection will go stale —
  acceptable per the follow-up card's plan).
- ansible-run ledger entries posted to the card automatically
  (card_id=ops-mddb-write-storm).

lessons:
- Stopping a oneshot service is not enough while its .timer stays enabled+active: Persistent=true refires within seconds — stop+disable the TIMER first, then the service, and re-probe ~15s later (the playbook's immediate post-check races the stop job).
- A "mitigated" incident that leaves unit_enabled=enabled is only paused — the 2026-12-15 fix documented the refire trap in comms but still left the timer enabled, so the flood recurred 44h later.
- board-api /wiki/page accepts Infrastructure:/Reports:/Education: titles; markdown reports in MDDB ada-cms-pages can be hand-converted to wikitext and pushed through the same door — no wiki creds needed agent-side.
- MediaWiki list=search/allpages without apnamespace returns main-space only; use apnamespace=<id> (Infrastructure=3000, Reports=3006) to inventory protected namespaces.
