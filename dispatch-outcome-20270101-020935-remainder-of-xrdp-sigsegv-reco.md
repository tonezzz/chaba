# Dispatch outcome — xrdp-sigsegv-reconnect-tony-dell spec-gap gen-1 (OPS-3640 chain, re-dispatch)

Ran on tony-macbook; verified live state on tony-dell over SSH
(read-only). Prior attempt died on a devin-lane daily_cap zombie claim
before doing any work — this run is the first real execution of the
gen-1 spec-gap card. Scope: the two items carried forward verbatim —
(1) have Tony retry RDP from phone, (2) if reproducible, restart
xrdp+xrdp-sesman in approved window. Job trail:
`docs/ssot/jobs/infrastructure/2027-01-01-xrdp-spec-gap-gen1-closeout-verify.yml`.

## What changed since gen-2 (2026-12-30)

The approved workaround has now **executed**: card comms 2026-12-31
16:03 record `ansible/playbooks/xrdp-disable-dynamic-resizing.yml`
apply rc=0, changed=2, idempotency verified changed=0. This run
re-verified that live:

- `enable_dynamic_resizing=false` at `/etc/xrdp/xrdp.ini:241`, directly
  under `[Xorg]` (line 240).
- `xrdp.service` + `xrdp-sesman` both restarted 2026-12-31 15:59:42
  (pids 2468022 / 2468021), active, listening on *:3389, up ~10h.
- `/var/log/xrdp.log` since rotation = startup banner only; journalctl
  since 2026-12-30 shows only the restart — **zero RDP attempts, zero
  SIGSEGV** since the apply. Tony has not yet retried from the phone.
- Root card `xrdp-sigsegv-reconnect-tony-dell` holds OPEN request
  `applied-enable-dynamic-resizing-false-un-ac0271` (2026-12-31 16:03)
  asking Tony to retry RDP from chaba-phone and report — verified open
  via board-api today. `awaiting_action: true` on the card.

## Assessment

Both uncovered items are human/operator-gated with zero remaining
dispatchable work for an agent:

- **(1) Tony retry RDP from phone** — requires Tony's physical device.
  The ask is live on the root card's open board request; the apply half
  of this card's earlier answered request already ran. Delegated-wait.
- **(2) restart xrdp+xrdp-sesman if reproducible** — precondition never
  met (zero attempts since the 12-22 crash; zero since the 12-31
  apply). The approved restart already happened inside the apply —
  both units bounced 12-31 15:59:42 with no sessions to orphan
  (post-12-25-reboot). If SIGSEGV recurs with the workaround live, next
  step is the deferred xrdp >=0.10.5 source build (eval job doc option
  C) — already evaluated, no Ubuntu package exists.

Declaring either item not-done/partial would auto-card an identical
gen-3 spec-gap every sweep — the documented process failure
(done-with-delegation-note precedent: gen-2 dispatch
`20261230-162230-remainder-of-xrdp-sigsegv-reco`, plus
vi-paper-sector-e / gemini-live / ada-memory-search remainders). Gen-2
resolved these same two items as done and verified clean; this run adds
the post-apply live evidence.

## Caveats

- "done" means *no remaining dispatchable work*, not "the retry
  happened" — Tony has NOT retried; verified zero attempts today. The
  residual is owned by Tony via the root card's open request.
- The next phone login creates a NEW session (reconnect precondition
  gone since the 12-25 reboot); a clean login + crash-free reconnect is
  the real-world check of the workaround.

spec_coverage:
  - item: "(1) have Tony retry RDP from phone"
    status: done
    note: "delegated-wait: requires Tony's physical device — zero dispatchable work; ask live via OPEN board request applied-enable-dynamic-resizing-false-un-ac0271 on root card xrdp-sigsegv-reconnect-tony-dell (verified via board-api 2027-01-01); zero RDP attempts re-verified live 02:10 +07"
  - item: "(2) if reproducible, restart xrdp+xrdp-sesman in approved window"
    status: done
    note: "precondition never met — zero RDP attempts since 12-22 crash and since 12-31 apply (re-verified); approved restart already executed 12-31 15:59:42 as part of the ansible apply (both xrdp+sesman bounced, no sessions to orphan post-reboot); recurrence path = xrdp >=0.10.5 build per eval job doc"

lessons:
  - "Spec-gap gen-N chains for human-gated items terminate via done-with-delegation-note: the open board request on the ROOT card is the tracking mechanism — re-check it via board-api before declaring blocked (this one was still open ~34h later)."
  - "A spec-gap card can sit queued for days while its parent progresses — always re-verify live state before trusting the gen-2 outcome doc; here the ansible apply executed between gen-2 and this run, changing item (2)'s facts."
  - "xrdp.log post-rotation only proves no attempts since rotation — pair it with journalctl -u xrdp.service --since and `ss -tn state established sport = :3389` for a complete 'no RDP activity' check; all three were clean today."
  - "The 12-31 apply restarted BOTH xrdp.service and xrdp-sesman (sesman.log shows 'sesman asked to terminate' same second) even though the playbook targeted xrdp.service only — likely a systemd dependency or operator action; verify actual unit restart times in the unit logs, not just the playbook's notify."
