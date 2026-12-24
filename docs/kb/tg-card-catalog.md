# TG Card Catalog

Canonical catalog of every Telegram-facing card format the system emits,
with templates, field specs, and rendering constraints. Extend this file
when a new card type is added — one section per card kind, newest at top
of each tier. Fine-tune text/graphic wording HERE first, then mirror into
the emitter code.

Created 2026-12-22 (session: trendline TG integration review).

## Rendering constraints (read first)

- Transport: `devnest-tg-relay` `/send` → `sendMessage` text **or**
  `sendPhoto` when `photo_path` is set (image cards, KNB-3221).
  `sendMessage` cap 4096 chars; `sendPhoto` caption cap 1024.
- Image cards: HTML template → `scripts/ops/tg_card_render.py` →
  headless Chrome PNG → ssh-push to idc03 → `meta.tg_photo_path`.
  See T1b for the working pipeline. Template vars: `{{name}}` escaped,
  `{{name_html}}` raw.
- Text cards: unicode block elements (▁▂▃▄▅▆▇█▮▯─│) and simple
  bullets render fine; no markdown tables/headers.
- Practical line budget: ≤ ~12 lines per card; the slim brief card is
  capped at 8 by code (`BRIEF_CARD_MAX_ACTIONABLE`).
- TG message cap 4096 chars — never approach it; cards are glanceable.
- No emoji unless the card spec says so (house style).
- Every card must stand alone: date + what + so-what + where-to-look.
- "Full detail" links point at the wiki Journal page, never raw files.

## Card tiers

| Tier | Cadence | Purpose | Noise policy |
|---|---|---|---|
| T0 alert | on transition only | state change needing attention | rare by design |
| T1 brief | daily 08:45 ICT | pre-open plan card | always posts, slim on quiet days |
| T2 reconcile | daily post-close | closes/deviations/scoreboard | posts only on material events |
| T3 digest | periodic | rollups (mail-watch, digests) | batched, 1 per interval |

---

## T0 — Transition alert (shadow-alerts)

Fires when a tracked book flips state (e.g. Donchian exit/entry trigger
tagged). This is the card Tony actually acts on.

```
⚠ TRENDLINE TRIGGER — trend-donchian-index
SET50 closed 961.2 — below exit channel 965.5 (−0.4%)
Book was FLAT → signal now EXIT-confirmed; stays flat/cash.
Re-entry needs close > 1097.2 (120d high, +14.2% away).
Journal: <url>
```

Fields: `sid`, `god`, `index`, `close`, `trigger_level`, `distance_pct`,
`old_state → new_state`, `next_trigger`, `journal_url`.
Emitter: `experiments/trading-strategy-eval/shadow_alerts.py`.

## T1 — Daily brief slim card (CURRENT)

`brief_card_text()` in `daily_loop.py`. ≤8 lines: 1 regime sentence +
≤5 actionable plans + 1 collapse line + optional data warning.

```
SET brief 2026-12-22 — SET downtrend (6m -9.4%); 126d -9.5%; MAI below
SMA200 (-6.5%); USDTHB 6m +4.3%
• sector-mom12 — flat — regime gate down | when: next rebalance 2026-12-31
11 flat/passive plans, 0 open positions — full detail: <journal url>
```

Weakness (known): passive-but-watched trendlines never appear — Tony
can't see channel distance without opening the journal. Motivates the
T1b card below.

## T1b — Trendline status card (IMPLEMENTED 2026-12-24, KNB-3221)

Image card rendered from live Donchian data. Pipeline:
`scripts/ops/tg_card_render.py` (HTML template → `google-chrome
--headless=new --screenshot`, scale=2) → PNG pushed ssh→idc03 →
`meta.tg_photo_path` on the publish event → TelegramSink posts
`photo_path` to devnest-tg-relay `/send` → Bot API `sendPhoto`
(caption = rendered text, 1024 cap). Photo failure falls back to the
plain text card — image is additive, never blocks delivery.

- Template: `scripts/ops/tg-cards/trendlines.html`
  (`{{var}}` escaped, `{{var_html}}` raw — caller builds SVG rows)
- Vars builder: `tg_card_render.trendlines_vars(signal, closes_by_leg)`
- Formats: `portrait` 1080×1350 default · `landscape` 1200×630 ·
  `story` 1080×1920 · `square` 1080×1080
- Emitter: `daily_loop._trendlines_photo()` — rides the 08:45 brief
  publish; PNGs drop at `~/set-eval/tg-cards/` (dell) and
  `idc03:~/set-eval/tg-cards/` (relay-visible)
- Relay: `photo_path` field on `/send` (local file, ≤9MB, same host
  as relay = idc03)

Text-rendered design (kept for reference / text fallback):

```
TRENDLINES — 2026-12-22 close · all books FLAT (stay out)
SET50   ▁▂▃▄▅▆▇█▇▆▅▄▃▅▃▂▁▂ 981.3
  entry ──────────────── 1097.2  +11.8%
  exit  ─ ─ ─ ─ ─ ─ ─ ─  965.5  −1.6% ⚠thin
SET100  ▄▅▆▇█▇▆▅▄▃▂▁▂▃▄▅ 2112.6
  entry ──────────────── 2353.4  +11.4%
  exit  ─ ─ ─ ─ ─ ─ ─ ─ 2074.2  −1.8%
MAI     ▂▃▄▅▆▇█▇▆▅▄▃▂▁▂▃ 204.9
  entry ───────────────  230.3  +12.4%
  exit  ─ ─ ─ ─ ─ ─ ─ ─  204.5  −0.2% ⚠thin
Rule: 120d Donchian, daily close · flat = below exit or between bands
Journal: <url>
```

Field spec per row: `sid`, `label`, `spark[30]` (closes, rescaled to
band min/max), `close`, `entry` (120d high), `exit` (20d low or channel
floor per strategy spec), `dist_entry_pct`, `dist_exit_pct`,
`state ∈ {flat, watch, enter, exit}`.

Visual grammar (fine-tune here):
- `█` block = latest close; sparkline scaled so channel bands fit.
- `─` solid = entry trigger; `─ ─` dashed = exit trigger.
- `⚠thin` when |dist_exit| < 2% (one bad day tags it).
- State word per book; footer counts books by state.

Upgrade path (not built): matplotlib render → PNG → `sendPhoto`.
Relay currently text-only; would need a media adapter in
`scripts/board/publication.py` telegram sink. Card it only if the text
version proves insufficient — text sparkline covers 90% of the value.

## T2 — Reconcile card (post-close)

`reconcile_text()` — closes with net%/attribution, deviations, scoreboard.
Posts only on material events ("skipped — no material deviation" is the
common path).

## T3 — Digests

`hotmail-mail-watch` (15m poll → 1 TG digest/hour, flagged buckets:
CI failures, security, **Kasikorn funds** [pending OPS-2999]).
Pattern: batched lines, bucketed, ids marked-seen after push.

---

## Adding a card

1. Add a section here FIRST: tier, trigger/cadence, template mock,
   field spec, emitter file:line. For image cards also pick a format
   (portrait/landscape/story) and template name.
2. Implement emitter; reference this doc's section id in code comment.
3. Wording tweaks happen in this doc, then propagate to code — never
   edit card text ad-hoc in the emitter without updating the catalog.
4. Image card checklist: template in `scripts/ops/tg-cards/`, vars
   builder in `tg_card_render.py`, render+push in the emitter, attach
   `meta.tg_photo_path` (idc03-readable path) — text fallback is
   automatic via TelegramSink.
