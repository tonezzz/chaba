# Technology-shock event taxonomy — rubric v1 (OPS-2490)

What counts as a **technology shock**: a publicly documented event where a
company (or consortium) announces/deploys a technology that is *new to the
market* — a new product category, a first-of-kind commercial deployment, a
production ramp, a fundamental breakthrough, or a major infra buildout — such
that rational investors could re-rate the announcer and its economic
neighbors (peers, suppliers of the new tech, competitors of the old tech).

## Classes

| class | definition | stock-moving prior |
|---|---|---|
| `new_category_launch` | First commercial product/service in a category that did not previously exist (Vision Pro, foldable phone, Cybertruck, ChatGPT, Copilot+ PC, iPhone Air, T-Satellite, Ethereum Merge) | high |
| `first_commercial_milestone` | First commercial deployment/sale/qualification of a technology (first 5G phone, first 3nm chip in product, first fully-driverless paid rides, first CRISPR therapy, first High-NA EUV shipment) | high |
| `mass_production_start` | Volume manufacturing/ramp begins for a previously announced technology (Model 3 deliveries, Switch 2 launch, Semi deliveries, Cybertruck deliveries, robotaxi paid rides) | medium-high |
| `patent_breakthrough` | Fundamental research/IP advance (quantum supremacy claim, Willow error-correction, printed-OLED prototype) | low-medium (needs commercial path) |
| `incremental_refresh` | Spec bump, next-gen revision, annual flagship, software point release | noise — control group |

## Inclusion rules

1. **Public, dated, verifiable** — announcement/deployment date known to the
   day; source cited (press release, keynote, regulator, launch event).
2. **Quality over quantity** — ambiguous "firsts" excluded; a contested
   "first" is either dropped or flagged in `note`.
3. **US-listed measurability preferred** — announcer or at least one mapped
   affected company must have a US ticker, OR the event is cataloged for
   completeness with `affected_companies` peers that are measurable.
4. **No fraud/scandal/pricing events** — Nikola fraud, Cruise *incident*
   (vs the DMV permit suspension which IS included), price changes, and
   pure earnings/capex announcements are out. Deployment *contracts* count
   only when they mark a technology going live at scale.

## `first_of_kind` flag

`true` when the event is genuinely first-of-its-kind *globally* (first
commercial X anywhere). `false` when it is first for that company/market
but the category already existed elsewhere (e.g. Vizio Mini LED after
Chinese brands; iPhone 12 5G after Note10+ 5G).

## Roles in `affected_companies[]`

- `announcer` — the company that made the announcement (ticker may be null
  if not US-listed; name always present).
- `peer` — same product/market competitor (gains if announcer's tech
  validates the market, loses if it disrupts them).
- `supplier` — documented supplier of the NEW technology (picks-and-shovels
  beneficiary thesis).
- `competitor` — supplier/peer of the OLD technology being displaced
  (e.g. ETH miners post-Merge, CHPT post-NACS).
- `customer`/`partner` — commercial beneficiary of the deployment.

## Known limitations (honest difficulties)

- **Labeling is partially subjective** — two independent classifications
  should agree before an event enters the high-confidence set; borderline
  cases stay in catalog flagged in `note` but are reported separately.
- **Supply-chain mapping is labor-intensive** — firm-level `supplier`/
  `competitor` roles are only filled where the linkage is documented
  (e.g. Vision Pro -> Sony/Lumentum/Corning/TSM via teardowns); otherwise
  analysis stays at `affected_sectors` level.
- **Event windows are noisy** — CES/keynote announcements leak (rumors,
  invites); the harness therefore reports a `pre_car[-10,-1]` leakage
  window alongside post-event CARs.
- **Non-US announcers** — TCL CSOT, Samsung, Huawei, Baidu, BYD, DeepSeek,
  Ethereum, xAI have no clean US ticker; they are cataloged because their
  *affected* US names are measurable. Announcer-level CAR is skipped for
  them (no price series).

## Event-date convention

`date` = calendar date the information became public. The harness maps it
to the **first trading day on/after** that date on the relevant calendar
(US: SPY trading days; SET: SET trading days). When the market-moving
revelation post-dates the underlying release (DeepSeek-R1 released Jan 20
but the shock hit Jan 27), `date` is set to the first tradeable day and
the discrepancy is documented in `note`.
