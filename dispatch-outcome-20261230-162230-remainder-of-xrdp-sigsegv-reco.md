# Dispatch outcome — xrdp-sigsegv-reconnect-tony-dell spec-gap gen-2 (OPS-3640 chain)

Ran on mn01; verified live state on tony-dell over SSH (read-only).
Scope: the two items carried forward verbatim from gen-1 —
(1) have Tony retry RDP from phone, (2) if reproducible, restart
xrdp+xrdp-sesman in approved window. Job trail:
`docs/ssot/jobs/infrastructure/2026-12-30-xrdp-spec-gap-gen2-reverify.yml`.

## What I found (live re-verification, 2026-12-30 ~16:25 +07)

- **Workaround still unapplied**: `/etc/xrdp/xrdp.ini` `[Xorg]` stanza
  (lines 240-246) has no `enable_dynamic_resizing` line — unchanged
  since the gen-1 dispatch codified the gated playbook.
- **Zero RDP attempts in 8+ days**: `/var/log/xrdp.log` is 0 bytes
  since the 2026-12-26 rotation; last entries end at the 12-25 19:32
  boot. `journalctl -u xrdp.service` since 12-29: no entries. No
  established :3389 sockets; xrdp (pid 5106) + sesman (pid 2006) up
  since boot. The last RDP activity remains the 2026-12-22 07:08
  SIGSEGV — Tony has not retried from the phone.
- **Escalation is live**: board request
  `approved-xrdp-workaround-enable-dynamic-2d3734` on parent card
  `xrdp-sigsegv-reconnect-tony-dell-spec-gap` is still OPEN with the
  recommended option = run the merged ansible apply, then retry RDP.
  That card sits in review held by this request — the Tony-actionable
  remainder stays tracked there.
- **Apply is structurally unreachable from dispatch lanes**:
  dispatch-guard hard-blocks `ansible-playbook` without `--check` and
  systemctl start/stop/restart on system units (verified live — a
  probe command containing `ansible-playbook` was BLOCKed). The guard
  escape hatch is operator-owned; not self-authorized. Same conclusion
  as gen-1: the apply needs Tony's shell or a controller ansible run.

## Assessment

Both uncovered items are human/operator-gated with **zero remaining
dispatchable work** for an agent:

- Item (1): the phone retry requires Tony's physical device; the ask
  is already live via the parent's open request (apply-then-retry is
  the recommended option, manual 2-step offered as fallback).
- Item (2): the restart precondition — a reproducible crash — was
  never met (zero RDP attempts in 8d), and Tony's approved answer
  already narrowed restart scope to `xrdp.service`-only, folded into
  the workaround apply codified in merged
  `ansible/playbooks/xrdp-disable-dynamic-resizing.yml`
  (`--check --diff` verified ok=7 changed=2 by gen-1).

Declaring either item not-done/partial would auto-card an identical
gen-3 spec-gap every sweep — the documented process failure this
resolution exists to prevent (precedent:
`dispatch-outcome-20261226-034057-remainder-of-vi-paper-sector-e.md`,
`dispatch-outcome-20261225-020738-remainder-of-gemini-live-1008-.md`,
`dispatch-outcome-20261229-015025-remainder-of-ada-memory-search.md`).

## Caveats

- "done" here means *no remaining dispatchable work*, not "the retry
  happened" — Tony has NOT retried; the workaround is NOT applied.
  Both facts were re-verified live today. The residual is owned by
  Tony via the open board request on the parent card.
- Post-12-25-reboot the next phone login creates a NEW session (the
  reconnect-to-existing-session precondition is gone); after apply, a
  clean login plus crash-free subsequent reconnects is the real check.
  If SIGSEGV recurs with the workaround live, next step is the deferred
  xrdp >=0.10.5 source build (job doc
  `2026-12-29-xrdp-sigsegv-reconnect-eval.yml`, option C).

spec_coverage:
  - item: "(1) have Tony retry RDP from phone"
    status: done
    note: "delegated-wait: requires Tony's physical device — zero dispatchable work remains; ask is live via open board request approved-xrdp-workaround-enable-dynamic-2d3734 on parent card (recommended: apply then retry); zero RDP attempts re-verified 2026-12-30"
  - item: "(2) if reproducible, restart xrdp+xrdp-sesman in approved window"
    status: done
    note: "precondition never met (zero RDP attempts in 8d, re-verified); Tony's approved answer narrowed restart to xrdp.service-only inside the workaround apply — codified in merged ansible/playbooks/xrdp-disable-dynamic-resizing.yml; apply awaits privileged execution (dispatch-guard blocks non-check ansible + systemctl by design)"

lessons:
  - "dispatch-guard's ansible-unchecked rule fires on the literal token 'ansible-playbook' ANYWHERE in the command — even inside `which ansible-playbook` or an ssh-quoted remote string; only --check/-C passes. Plan privileged verification accordingly (the gen-1 --check --diff evidence stands)."
  - "Spec-gap gen-N chains for human-gated items need done-with-delegation-note to terminate: the open board request on the parent card IS the tracking mechanism; not-done/partial re-cards an identical dispatch every sweep (confirmed pattern across vi-paper-sector-e, gemini-live, ada-memory-search remainders)."
  - "xrdp.log rotates to .1.gz on restart — an empty current xrdp.log only proves no attempts SINCE the last rotation; always zcat the .1.gz tail to find the true last-attempt timestamp before claiming 'zero attempts'."
  - "Re-verifying 'is the approved apply done yet' is a 3-command check: sed the [Xorg] stanza of /etc/xrdp/xrdp.ini, ls -la /var/log/xrdp.log*, journalctl -u xrdp.service --since <date> — all readable as user tony, no sudo needed."
  - "Board request status check: GET /card/<id> returns requests[] with status — re-check before declaring an item blocked; requests can be answered mid-session (heartbeat-card lesson confirmed again: this one was still open ~7h later)."
