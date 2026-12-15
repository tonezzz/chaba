# Dispatch outcome — set-sector-ls-expression-feasibility (OPS-2618)

## What happened

This card's research was already completed in-session earlier today
(2026-12-15 ~20:48 ICT): the full feasibility report was posted as a card
attachment (`docs/ssot/kanban/attachments/set-sector-ls-expression-feasibility-can-3dded1/`)
and a "VERDICT UPDATE" comms entry at 21:08 incorporated Tony's broker
answer. This dispatch's job was to land the durable deliverable and fold
in the post-answer updates.

## What changed

- **New file:** `docs/reports/set-ls-expression-feasibility-2026-12-15.md`
  (commit `ed09cd7349d` on `dispatch/20261215-235431-follow-up-to-ops-2602-result-d`).
  Content = the earlier attachment report, updated with:
  - Tony's confirmed access: TTB account → **TTB Wealth Securities**,
    verified on the SEC licensee register as licensed for **Securities
    Borrowing and Lending (Principal and Agent)** (register 2026-12-03).
  - New §1.5 regulatory drift: SEC SBL/short-sale tightening effective
    **2027-01-01** (cross-pool share-availability verification, locate/KYC)
    and SET's Nov-16-2026 price-rule revision to conditional Uptick.
  - Sharpened pair-trade structure section (compliant basket LS; borrow
    refusal substitution rule needed).

## Result / verdict

- **Stock-borrow SBL on SET100 members: FEASIBLE** — the OPS-2602
  pessimism was too strong. Eligibility is binary (SET100/ETF/DR/NVDR/
  SBL-underlying); our entire SET50+SET100 PIT universe qualifies at
  entry. Real borrow ~3.5%/yr + 50% IM + on-call recall → the eval's
  0.45%/mo short cost is fair-to-slightly-conservative.
- **Sector ETF pairs: too coarse** (~7 sector ETFs; fine-sector alpha not
  expressible).
- **CFD: index-level only, not viable** for sector LS.
- **Harvestable:** gated LS is tradeable via TTB Wealth SBL pending
  account activation. Remaining work = model upgrades (cover-on-demotion,
  borrow-refusal substitution, 3.5%/yr borrow cost) then a
  `set_sector_ls_paper.py` ledger.

## How to verify

- Report: `docs/reports/set-ls-expression-feasibility-2026-12-15.md`
- TTB SBL license: SEC Thailand licensee register (thailicensecheck.com
  mirror, updated 2026-12-03) lists "Securities Borrowing and Lending
  (Principal and Agent)" for TTB Wealth Securities PCL.
- SET eligibility: set.or.th short-selling page + KorSor.(Wor) 004/2025
  (Apr-2025 tightening) + eligible-list page (semi-annual cadence).

## Follow-ups (not done here — need Tony/ops)

- Activate SBL agreement with TTB Wealth; get borrow quotes on
  bottom-tercile names.
- Card the model-upgrade work (cover-on-demotion + borrow substitution +
  real borrow cost) before wiring a live LS paper ledger.

lessons:
- Dispatch follow-ups on already-answered cards: check card `comms:` and
  `docs/ssot/kanban/attachments/` first — the research may already exist;
  the job is promoting it to the durable deliverable path, not redoing it.
- Card attachments are a valid research store but NOT the spec'd
  deliverable path (`docs/reports/`) — always promote to the named file.
- Regulatory facts move fast in this domain: SET revised short-sale price
  rules 2026-11-16 and SEC SBL rules take effect 2027-01-01 — re-verify
  eligibility/cost assumptions before any ledger wiring.
