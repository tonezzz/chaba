# dispatch outcome — bank-tx-index structured transaction tab (OPS-2063)

## What I found

The card's deliverables were ~90% already landed upstream on 2026-12-07
(commit `39862f2` "bank-tx: structured transaction index + query CLI"):

- `scripts/ops/bank-tx-index.py` — parses `~/bank-harvest/pdf-index.db`
  (decrypted KBank e-statement FTS) + `~/bank-alerts/*.jsonl` (KPLUS alert
  bodies) into `~/bank-harvest/txns.db` on tony-dell.
- `scripts/ops/bank-tx.py` — query CLI (`income|expense|list|sql`).
- AGENTS.md "Bank transactions query path (OPS-2063)" quick-ref section.
- Live `txns.db` on tony-dell verified: 6,379 rows (3,088 statement +
  3,291 alert), posted_date 2013-01-14..2026-11-04.

**The gap:** merge `89da67ae118` (2026-12-07 18:50, Tony's manual merge of
dispatch branch `a98ec4b445b` — repo-sync-recover work based on
pre-OPS-2063 master) silently reverted the `bank-statement-harvest` exec
chain in `docs/ssot/infrastructure/ssot.jobs.yml`, dropping
`bank-pdf-index.py && bank-tx-index.py`. The committed rendered unit
`systemd/generated/tony_dell/bank-statement-harvest.service` and the live
`~/.config/systemd/user/` unit on tony-dell all lack the indexers.
`jobs-render-drift` could not catch it — committed manifest == fresh
render of the already-reverted SSOT.

## What changed (commit a1c04d40073 on this dispatch branch)

- `docs/ssot/infrastructure/ssot.jobs.yml` — restored the
  bank-pdf-index + bank-tx-index tail of the bank-statement-harvest exec
  chain and the OPS-2063 note paragraph (byte-identical to 39862f2's
  version of the hunk).
- `systemd/generated/tony_dell/bank-statement-harvest.service` —
  regenerated via `python3 scripts/render-jobs.py --host tony_dell`.
- `docs/ssot/jobs/ops/2026-12-10-bank-tx-refresh-wiring-merge-loss.yml` —
  runbook/trail: root cause, live-state, verification, related gap.

## Verification (live on tony-dell via ssh tony-dell-m2m)

All four required known txns appear in `bank-tx.py` output:

- 76,510.19 TIKI 2025-02-05 — debit, statement + alert rows
- 26,750.00 APX 2025-04-29 — debit, statement + alert rows
- 8,277.00 (ธันยาภัทร์ duty) 2025-01-24 — debit, statement + alert rows
- 47,000.00 TIKI boards 2025-02-24 — debit, statement + alert rows

`income --min 20000 --bank kasikorn --since 2025-05 --until 2025-05-31
--source statement` → 28,000 + 30,000 credits. `render-jobs.py --check`
OK (461 jobs); `jobs-render-drift.py --repo-only` → 1 ok, 0 fail.

## How the fix propagates (no deploy needed from this session)

After merge-sweep lands this branch: tony-dell exec checkout syncs
(~15min cadence) → next daily 07:17 `ansible-converge-check` runs
`jobs-units-converge` (copy module whitelisted auto-apply) → installs the
corrected unit → next scheduled `bank-statement-harvest` run
(2027-01-05 04:00 +07) executes the full chain ending in
bank-tx-index.py. txns.db is not blocked meanwhile — last built
2026-12-07 and covers through 2026-11-04.

## Related gap flagged (not fixed — out of scope)

`bank-alert-index.py` (alert bodies → `~/bank-alerts/*.jsonl`) is
deliberately manual/pilot per `search-index-converge.yml`; data last
written 2026-12-05. txns.db alert rows therefore lag ~5d. If
near-real-time alert coverage is wanted, that script needs a declared
schedule — candidate follow-up card.

lessons:
- Merge-sweep/manual merges of dispatch branches based on older master can silently revert unrelated one-line exec-chain changes in shared files like ssot.jobs.yml — no textual conflict, and jobs-render-drift can't see it because manifest==render of the reverted SSOT. After any merge touching ssot.jobs.yml, diff the exec lines of nearby job entries against the pre-merge version.
- Live-verify "already done" cards before re-building: this card's comms claimed BUILT+VERIFIED on 2026-12-07, and it was — except the refresh wiring had been merge-reverted 90min later. Card comms describe intent at write time, not current state.
- ssh tony-dell-m2m (port 8222, BatchMode key auth) works fine from con01 dispatch worktrees for read-only verification of ~/bank-harvest artifacts.
