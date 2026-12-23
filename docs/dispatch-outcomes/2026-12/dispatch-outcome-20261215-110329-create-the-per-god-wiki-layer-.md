# Dispatch outcome — god-wiki-pages-template

## What changed

Commit `35003c1878c` on `dispatch/20261215-110329-create-the-per-god-wiki-layer-`:

- `experiments/trading-strategy-eval/god_wiki_pages.py` (new) — generates
  per-God wikitext from `strategy-registry.json`, `wave1-scorecards.json`,
  the wave-1 ledger CSVs and `basket-position-episodes.csv`. Emits into
  `experiments/trading-strategy-eval/wiki-pages/*.wiki`.
- `experiments/trading-strategy-eval/wiki-pages/*.wiki` (14 files) —
  wikitext source of truth for every God page.
- `docs/kb/wiki-god-pages.md` (new) — the template doc: namespace choice,
  15-section layout, chart approach, publish path, update policy.

## Wiki state (verified by readback)

- **14 stub pages live** under `Reports:Trading-Gods/<Name>`
  (revids 1757–1770): Neglect-Liquidity, Liquidity-Gated-Momentum,
  MAI-Dual-Momentum, Stock-Mom6, Stock-DualMom, Stock-Trend, Sector-Mom12,
  Pit-Liquidity-Premium, Vi-Quality-Value, Session-Intraday,
  Mai-Executable-Proxy, News-Event-Overlay, Mean-Reversion, Gold-Macro.
  Ledger-backed pages (Neglect, LiqGate, MAI) carry real computed data:
  mermaid `xychart-beta` equity-vs-benchmark, yearly return tables,
  exposure, maxDD, episode trade tables. Candidate/dead pages carry the
  full section scaffold with honest "pending" markers.
- **Master page `Reports:Trading-Strategy-Evaluation-Program` (pageid
  519) was BLANK** — empty-content edits at revs 1650/1658/1664 (same
  blanking family as the known incident). Restored verbatim from last-good
  revid 1660 and extended: all 14 God pages linked in §2, plus the two
  registry rows lost in the blanking (PIT-Native Liquidity Premium,
  MAI Executable Proxy) and Mean-Reversion marked queued. Live at revid
  1772, readback verified (42KB wikitext).
- **Namespace decision:** `Reports:Trading-Gods/<Name>` — sibling of the
  master page + `/Journal` subpage; `Reports:` is `/wiki/page`-allowlisted
  and is evidence, not `Education:` curriculum. Recorded in
  `docs/kb/wiki-god-pages.md`.
- **Template:** 15 sections per program §2 (definition, edge hypothesis,
  when-it-fails, scorecard, equity curve, drawdown, rolling Sharpe,
  exposure, yearly/regime returns, signal timeline, trade table,
  sensitivity, Oracle comparison, pros/cons, failure modes, verdict +
  next experiment). `Template:` namespace is NOT writable via `/wiki/page`
  (allowlist = configured templates only), so the template lives in the
  repo doc + generator.

## Update policy (as spec'd)

Manual per-slice until automation lands; recommended follow-up is the
already-carded `god-benchmark-wiki-refresh` — regenerate `.wiki` files +
publish changed pages via `/wiki/page` behind a sha256 digest gate
(shadow_alerts.py pattern), touching only machine-owned blocks on the
master page.

## How to verify

- Wiki: https://wiki.h3.gizmo-thailand.com/index.php?title=Reports:Trading-Gods/MAI-Dual-Momentum (and siblings)
- `python3 experiments/trading-strategy-eval/god_wiki_pages.py` → diff `wiki-pages/*.wiki`
- Republish: POST each `.wiki` to `https://idc03.taila0626a.ts.net:10000/wiki/page` with `{"title":"Reports:Trading-Gods/<slug>","wikitext":...,"from":"devin"}`

lessons:
- The master program page (pageid 519) is a repeat blanking victim — empty-content edits at revs 1650/1658/1664; always fetch `rvprop=content` per-revid before assuming current content, and prefer `/wiki/page` (400s on empty wikitext) over whatever writer blanked it.
- Wiki bot (Ada account) can WRITE Reports:/Education: via board-api /wiki/page but CANNOT read them anonymously — fetch wikitext on idc03 by replicating the `meta=tokens&type=login` cookie-session flow against `~/.config/secrets/wiki-h3-gizmo.env` (script pattern in this session: action=parse prop=wikitext, or prop=revisions rvprop=content for old revs).
- board-api `/wiki/page` allowlists only `Education:`/`Reports:`/`Infrastructure:` prefixes + configured templates — `Template:` namespace writes are refused; document templates in-repo instead.
- Mermaid `xychart-beta` is usable inside `<graph-mermaid>` blocks on this wiki for year-end equity lines; keep a data table beside it as the canonical fallback.
- Prior two failures on this card were provider rate-limit exits, not approach failures — a third attempt with the same plan succeeded.
