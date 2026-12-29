# Dispatch outcome — sector-sympathy-lag-peer-drift-after-sin-1ac82f

Date: 2026-12-30 · Host: con01 · Session: 20261230-025611-after-name-x-realizes-ret-2-me

## What happened

The card was dispatched at 02:56 even though Tony placed it on hold at
2026-12-29 20:59 ("put on hold — premise weakened by OPS-3660
yearly-stability null — awaiting Tony"). An informal comms hold does
**not** disarm the dispatch queue — only `action: hold` (via board
/action or a request-answer mapping) does, and the OPS-2688 auto-arm
kept the card queued overnight. No Tony override exists; `answers.jsonl`
is empty.

Per AGENTS.md ("stop only at real gates … Tony-declared decisions") and
the spec-gathering duty, I did **not** run the study unilaterally. The
spec gate ("run only if the impulse-response study shows post-jump
drift rather than reversion") evaluates **ambiguous**:

- OPS-3660 headline verdict: "UP-jumps DRIFT not revert" — h21 +55bp,
  h63 +140bp pooled excess vs universe (n≈33.6k |ret|≥2% events).
- But yearly-unstable: only 14/24 years positive → pooled drift is
  regime noise, not a reliable effect. DN-jumps ~flat, sign flips by
  score bucket.
- Literal gate reading: drift found → run. Spirit reading (the reason
  the gate exists — is there a real post-jump effect worth building on):
  questionable. Reasonable people disagree → Tony's call, which he
  already reserved.

Peer-sympathy is a different mechanism than own-name drift (cross-
sectional propagation vs continuation), so OPS-3660 does not settle it
either way — which is why "run" remains a live option rather than a
contradiction of the hold.

## Feasibility audit (verified on con01 — this is the reusable part)

- `set_jump_risk_scores.csv` **is** in the shared tier here
  (`$DATA_DIR/gold-thb-usd-causality/data/`) — the
  ops-jump-risk-scores-tier-gap pitfall is stale on con01 (or resolved).
  190,849 rows, 2000-01-04 → 2026-12-25.
- Universe is small: **29 symbols / 10 sectors**. BANK and ENERG have 6
  names each; **TRANS and FIN are singletons → zero peers** (their
  events contribute nothing to a peer study). Sector counts:
  BANK 39.5k, ENERG 39.5k, ETRON/FOOD/PROP 19.7k each,
  COMM/ICT/HELTH 13.2k each, TRANS/FIN 6.6k rows.
- Events: **41,705** symbol-days with |ret|>2% (up 21,578 / dn 20,127).
  Heavy overlap — market-wide jump days produce clusters of simultaneous
  events, so effective independent n is far below 41.7k; any run must
  report cluster-robust or per-year splits, not just pooled means.
- Prices: `set_pit_stocks_tr/` (290 symbols) covers all 29 names.
- `set_jump_impulse_response.json` (OPS-3660 output) is **not** in the
  tier mirror — satellite hosts see only the card comms summary.
- No pandas on con01 — stdlib `csv` suffices for scans; the experiment
  `.venv` lives on the tony-dell exec checkout.

## Action taken

- Card comms posted documenting the situation.
- Board request **`sympathy-gate-decision`** raised on the card with
  options: `run-study` (action:queue, ★ suggested),
  `close-not-worth-it` (action:close), `keep-held` (action:hold).
  The open request blocks re-dispatch (runner-agent claim gate treats
  open requests as non-claimable), so the card parks cleanly until
  Tony answers; answer-sweep executes the mapped action.
- `$TASK_DIR/needs-input.txt` written with the same question + context.

## How to verify

- `GET https://idc03.taila0626a.ts.net:10000/card/sector-sympathy-lag-peer-drift-after-sin-1ac82f`
  → requests[] contains `sympathy-gate-decision` (status open).
- Event/sector counts reproducible via the csv scan in this session
  (stdlib only, ~5s over the tier CSV).

## spec_coverage

spec_coverage:
  - item: "measure forward returns of same-sector peers over h=1,2,3,5 days vs non-event baseline"
    status: not-done
    note: "study not run — card held per Tony 20:59 note + ambiguous spec gate; board request sympathy-gate-decision awaits his run/close/hold call"
  - item: "gate: run only if impulse-response study shows post-jump drift rather than reversion"
    status: done
    note: "evaluated and documented: OPS-3660 pooled drift (+55bp h21 up-jumps) but yearly-unstable (14/24yrs) → ambiguous; escalated to Tony rather than self-deciding"

lessons:
  - Informal comms "put on hold" does NOT stop the dispatch queue — only action:hold (board /action or a request-answer mapping) disarms it; OPS-2688 auto-arm re-queues specced backlog cards overnight. To park durably: set action hold or raise an open request (open request = non-claimable).
  - set_jump_risk_scores.csv IS in the shared tier on con01 (190,849 rows) — the satellite tier-gap pitfall is stale here; universe is only 29 symbols/10 sectors and TRANS+FIN are singletons with zero peers.
  - set_jump_risk_scores events overlap heavily (41.7k |ret|>2% symbol-days, market-wide jump clusters) — peer-drift runs need cluster-robust/per-year splits; pooled means will overstate n.
  - No pandas on con01 — stdlib csv suffices for scans; gold-thb-usd-causality .venv exists only on tony-dell.
  - OPS-3660 output set_jump_impulse_response.json not yet in the tier mirror — only the card comms summary is visible from satellite hosts.
