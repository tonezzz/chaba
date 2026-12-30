# Dispatch outcome — settrade-api-productize-recon-depth-moni-1a8efd-spec-gap

Card: settrade-api-productize-recon-depth-moni-1a8efd-spec-gap (remainder of
settrade-api-productize-recon-depth-moni-1a8efd / SYS-3715)
Date: 2026-12-30 · Host: con01 (worktree) · Bridge host: tony-dell
Uncovered item delivered: (4) WS DEPTH full 10-level book via bidsOffers
page — only if monitor proves valuable.

## Gate assessment (the spec item's own condition)

**Gate UNMET → WS depth correctly NOT built, per the spec's own
conditional.** Verified live on tony-dell ~13:1x ICT:

- `settrade-depth-monitor.timer` and `settrade-intraday-accumulate.timer`
  are declared in `ssot.jobs.yml` + rendered under
  `systemd/generated/tony_dell/`, and the scripts reached the exec
  checkout at 11:21 ICT — but **neither timer is installed**
  (`systemctl --user list-timers` shows only flow-capture /
  aihub-portfolio / email-sync / flow-collect). Ansible jobs-converge
  hasn't run.
- `~/set-eval/depth/` and `~/set-eval/intraday/` **do not exist** — zero
  scheduled monitor output. The only depth-monitor run ever was the
  ~10:25 ICT manual 3-poll verification from dispatch 20261230-102412.
- "Monitor proves valuable" is therefore not yet evaluable — the monitor
  has zero sessions of queue-drain data. First possible scheduled run is
  the next Mon-Fri 09:15 ICT after converge (Persistent=true may fire a
  catch-up on enablement since today's slot was missed).
- Circumstantial positive: coarser sibling `settrade-flow-capture.timer`
  IS live (4 captures today) and feeds OPS-3670's tranche-2 trigger —
  the snapshot data class has consumers, but that says nothing about
  whether 90s cadence or the 10-level book is worth the bigger lift.

## What WAS delivered (gate-independent recon — the "bigger lift" de-risked)

Full WS protocol recon of the SPA's market-data feed, written to
`docs/ssot/jobs/trading/2026-12-30-settrade-ws-depth-protocol.yml`.
~7 eval_js probes on the wma1 tab via aihub-cmd (ssh transport); bundle
chunks read in-page (direct curl hits Incapsula); `main.db3cf983.chunk.js`
is `\xNN`-obfuscated and was decoded in-page before grepping.

Key findings (all verified in chunk source):

- **Transport**: `wss://<primaryMMHost>/websocket/dispatch`,
  `binaryType='arraybuffer'`; host from `mmCore.initData` (primary +
  secondary failover, plus `marketDataHost`/`isEnableDispatcherPull`).
- **Two auth variants**: (A) `{userref,brokerid,opentime,clienttype,
  password:<token>,version}` and (B) PKCE `{userRef,brokerId,
  codeVerifier}` after `market-data-auth/v1/token?service=&codeChallenge=`.
- **Framing**: per WS message, frames of `[u16 len][u8 serviceType]
  [payload]`; handler dispatches `pc(serviceType, binary)`.
- **Subscription is server-side**: SPA POSTs `{bidsOffersSymbolList}` to
  `/realtime/<channel>/data/saveBidsOffersSymbolList.jsp` — the symbol
  list is a user setting. Client→server `socket.send` exists for
  subscribe-ish messages (exact frame bytes undecoded).
- **Remaining unknowns** (documented for the revisit): full serviceType
  enum + the book serviceType byte, 10-level payload layout (binary Ht
  reader in chunk 9, `orderBookDigit`), subscribe frame format, and
  whether `isEnableDispatcherPull` means this deployment pulls REST
  anyway. Two capture approaches specced: standalone WS client
  (preferred) vs driving the SPA store via MAIN-world eval_js.

## Revisit path (nothing lost)

- Card **SYS-3751** `settrade-ws-depth-revisit-10-level-book-fdb65a`
  filed in backlog, `queue:false` — explicit trigger: ≥5 sessions of
  `~/set-eval/depth/*/depth.jsonl` AND evidence top-of-book misses
  drain dynamics the 10-level book would catch. Spec embeds the protocol
  doc pointer + remaining reverse work.
- Trail doc carries the full protocol + capture design + cautions
  (shared production tab, sync-only eval_js, 200KB cap).

## Commits

- `docs/ssot/jobs/trading/2026-12-30-settrade-ws-depth-protocol.yml`
  (new, on dispatch branch — left for merge-sweep).

## How to verify

- `git show` the trail doc on this branch; protocol quotes are verbatim
  decoded-chunk excerpts.
- On tony-dell: `systemctl --user list-timers | grep settrade` (depth /
  intraday absent until converge), `ls ~/set-eval/depth` (absent).
- Board: SYS-3751 carries the revisit trigger.

spec_coverage:
  - item: "(4) WS DEPTH full 10-level book via bidsOffers page — only if monitor proves valuable"
    status: done
    note: "Conditional resolved negative: monitor has 0 scheduled runs (timers pending converge, ~/set-eval/depth absent) so gate unmet -> not built per spec; full WS protocol recon + capture design delivered in docs/ssot/jobs/trading/2026-12-30-settrade-ws-depth-protocol.yml; conditional revisit carded SYS-3751 (queue:false)"

lessons:
  - SETtrade SPA main chunk is \xNN-obfuscated — naive keyword scans on raw text find nothing; decode escapes in-page (.replace(/\\x([0-9a-fA-F]{2})/g,...)) before grepping.
  - Direct curl to wma1.settrade.com /static/js/*.chunk.js returns an Incapsula challenge, not the bundle — fetch chunks via in-page sync XHR with withCredentials through eval_js.
  - SETtrade WS feed = wss://<primaryMMHost>/websocket/dispatch, binary frames [u16 len][u8 serviceType][payload]; bidsOffers symbol subscription is server-side via saveBidsOffersSymbolList.jsp (user setting), not a client subscribe message.
  - eval_js results clip string data >20k chars mid-JSON — keep probe windows small or return counts+selected excerpts per round-trip (~75s each).
  - Spec-conditional items ('only if X proves valuable') resolve cleanly by verifying X's real state, documenting the decision + de-risking recon, and filing a queue:false revisit card with an explicit trigger — avoids spec-gap dispatch churn while keeping the work durable.
