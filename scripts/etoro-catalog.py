#!/usr/bin/env python3
"""etoro-catalog.py — build the eToro tradeable-instrument catalog.

Card etoro-universe-instrument-catalog-evalua-7b8e56 (Tony directive
2026-12-14). ADVISORY ONLY — catalog + scan, no trading integration.

Source: eToro's public XML sitemap (app/en-markets-sitemap.xml) exposes
~15.3k /markets/<slug> instrument URLs — the only unauthenticated
instrument enumeration found (see docs/reports/etoro-scan-*.md for the
endpoint audit). The slug encodes exchange/session:

  bare          -> US-listed equity/ETF or crypto (canonical page)
  .rth         -> US equity, regular-trading-hours session
  .24-7        -> US equity/crypto 24/7 session (incl. pre-IPO names)
  .us          -> mixed US equity + crypto ("US" venue variant)
  .eur         -> US equity quoted in EUR
  .a/.b        -> US share classes (e.g. brk.b -> BRK-B)
  .l .de .pa .st .ol .t .hk .asx .he .br .co .nv .mc .dh .ae .zu .ls
               -> non-US exchange listings
  .fut + dated (.mar27 ...) -> futures
  .cvr/.spot/.ls?/.esc/.im/.ths/.ch/.as -> other derivative/venue types

Asset class for bare/.us slugs is resolved against CRYPTO_TICKERS —
anything else is treated as a US equity/ETF candidate ("stock_or_etf",
unverified until scored; ETFs will fail EDGAR resolution and are
reported as such).

Usage:
    etoro-catalog.py                 # fetch sitemap (cached) -> CSV
    etoro-catalog.py --sitemap FILE  # build from a local sitemap copy
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "etoro"
CSV_PATH = OUT_DIR / "instruments.csv"
SITEMAP_CACHE = OUT_DIR / "en-markets-sitemap.xml"
SITEMAP_URL = "https://www.etoro.com/app/en-markets-sitemap.xml"
UA = {"User-Agent": "Mozilla/5.0 (chaba etoro catalog research)"}

# Crypto base tickers observed/plausible on eToro. Curated — extend as
# the crypto page enumeration improves. Match is on the BASE symbol
# (slug minus session suffix), so btc.us and btc both classify crypto.
CRYPTO_TICKERS = {
    # majors
    "btc", "eth", "xrp", "sol", "doge", "ada", "link", "avax", "dot",
    "ltc", "bch", "etc", "xlm", "algo", "atom", "near", "apt", "arb",
    "op", "inj", "sui", "sei", "tia", "fil", "render", "fet", "imx",
    "theta", "waves", "egld", "ht", "kcs", "leo", "mana", "sand", "axs",
    "aave", "mkr", "comp", "snx", "yfi", "eos", "xtz", "vet", "icp",
    "hbar", "flow", "zec", "dash", "xlm", "qnt", "gno", "ksm", "rose",
    "ocean", "one", "pengu", "bonk", "wif", "floki", "shib", "pepe",
    "ena", "tao", "ton", "trump", "melania", "pudgy", "not", "ord",
    "sats", "runes", "ordi", "jup", "pyth", "strk", "zk", "zksync",
    "pol", "matic", "usdt", "usdc", "dai", "busd", "tusd", "frax",
    "ldo", "crv", "bal", "1inch", "ens", "gala", "chz", "enjin",
    "bat", "zrx", "omg", "rep", "lrc", "storj", "neo", "gas", "dgb",
    "sc", "bcc", "btg", "rvn", "zen", "zec", "xmr", "monero",
    # exchange/gaming/platform tokens seen in the sitemap
    "cake", "cakeusdt", "flr", "flr-usd", "amp", "band", "ont",
    "stx", "stacks", "hype", "w", "wlfi", "b", "uni", "uniswap",
    "crv", "sd", "rndr", "trb", "morpho", "ether.fi", "sky", "susde",
    "usds", "ousd", "usdy", "usd0", "usde", "usdx", "usdg", "pyusd",
    "usdt0", "usdbc", "ousdt", "fdusd", "tusd", "usdd", "gusd",
    "eurc", "eurcv", "eurt", "gbpe", "gbpv", "tryb", "brlv",
    "strx", "xaut", "xaut0", "paxg", "gold",
}
# gold/xaut/paxg are tokenized metals — eToro lists them under crypto;
# keep them crypto but flag in notes during scan.

# Non-US exchange suffix -> region label (best-effort, for the report).
NON_US_SUFFIX = {
    "l": "GB-LSE", "de": "DE-XETRA", "pa": "FR-EURONEXT",
    "st": "SE-STOCKHOLM", "ol": "NO-OSLO", "t": "JP-TOKYO",
    "hk": "HK-HKEX", "asx": "AU-ASX", "he": "IL-TASE",
    "br": "BR-B3", "co": "CO-BVC", "nv": "US-NV (non-US co.)",
    "mc": "ES-BME?", "dh": "DK-CSE", "ae": "GR-ATHEX",
    "zu": "ZA-JSE", "im": "IE-Euronext?", "ch": "CH-SIX",
    "mi": "IT-MILAN", "moex": "RU-MOEX", "as": "??", "a": "??",
    "b": "??", "ls": "PT-LISBON?",
    "fut": "futures", "cvr": "convertible/pre-IPO?", "spot": "spot?",
    "esc": "escrowed?", "ths": "??", "mar27": "futures-dated",
}
US_SUFFIXES = {"rth", "24-7", "us", "eur"}
SHARE_CLASS_SUFFIX = {"a": "A", "b": "B"}
DATED_RE = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|"
                      r"nov|dec)\d{2}$")

# Bare slugs that are not equities — macro/FX/index/commodity pages.
MACRO_SLUGS = {
    "oil": ("commodity", "WTI crude spot"),
    "gold": ("commodity", "Gold spot"),
    "silver": ("commodity", "Silver spot"),
    "platinum": ("commodity", "Platinum spot"),
    "palladium": ("commodity", "Palladium spot"),
    "natgas": ("commodity", "Natural gas"),
    "usdollar": ("index", "US Dollar Index (DXY)"),
    "spx500": ("index", "S&P 500"),
    "nsdq100": ("index", "Nasdaq 100"),
    "dj30": ("index", "Dow Jones 30"),
    "uk100": ("index", "FTSE 100"),
    "fra40": ("index", "CAC 40"),
    "ger40": ("index", "DAX 40"),
    "aus200": ("index", "ASX 200"),
    "jpn225": ("index", "Nikkei 225"),
    "hkg33": ("index", "Hang Seng"),
}
FX_RE = re.compile(r"^(eur|gbp|usd|jpy|aud|nzd|cad|chf|cny|sek|nok|"
                   r"dkk|pln|huf|czk|mxn|zar|sgd|hkd|try|ils|krw|"
                   r"brl|rub|thb|inr|twd|php|idr|myr|vnd|egp|sar|"
                   r"aed|qar|kwd|bhd|omr|jod|clp|cop|pen|ars)"
                   r"(usd|eur|gbp|jpy|aud|nzd|cad|chf|cny|sek|nok|"
                   r"dkk|pln|huf|czk|mxn|zar|sgd|hkd|try|ils|krw|"
                   r"brl|rub|thb|inr|twd|php|idr|myr|vnd|egp|sar|"
                   r"aed|qar|kwd|bhd|omr|jod|clp|cop|pen|ars)$")


def classify(slug: str) -> dict:
    """One slug -> catalog row fields."""
    row = {"etoro_slug": slug, "base_symbol": slug, "suffix": "",
           "asset_class": "", "region": "", "yahoo_symbol": "",
           "pipeline": "", "notes": ""}
    if "." in slug:
        base, _, suf = slug.rpartition(".")
    else:
        base, suf = slug, ""
    row["base_symbol"] = base
    row["suffix"] = suf

    if DATED_RE.match(suf) or suf in {"fut", "cvr", "spot", "esc",
                                      "im", "ths", "ch", "as", "lsb",
                                      "ipo", "avdl", "leaders", "na"}:
        row["asset_class"] = "derivative"
        row["pipeline"] = "uncovered"
        row["notes"] = f"eToro {suf or 'dated'} instrument — futures/"
        "derivative, out of VI scope"
        return row

    if slug in MACRO_SLUGS:
        cls, name = MACRO_SLUGS[slug]
        row["asset_class"] = cls
        row["region"] = "GLOBAL"
        row["pipeline"] = "lab-bars" if cls in {"commodity", "index"} \
            else "uncovered"
        row["notes"] = name
        return row

    if not suf and FX_RE.match(slug):
        row["asset_class"] = "fx"
        row["region"] = "GLOBAL"
        row["pipeline"] = "uncovered"
        row["notes"] = "FX pair — no VI pipeline"
        return row

    bl = base.lower()
    # Crypto: bare or US-session suffix only — exchange-suffixed slugs
    # like amp.asx/uni.mi are non-US equities that collide with crypto
    # tickers. Fiat-quoted pairs (btceur, xrpgbp, ...) match by splitting
    # a 3+ char crypto prefix from a fiat-code suffix.
    us_facing = suf in US_SUFFIXES or suf == "" or suf in SHARE_CLASS_SUFFIX
    is_crypto = False
    if us_facing:
        if bl in CRYPTO_TICKERS:
            is_crypto = True
        else:
            for fiat in ("usdt", "usdc", "eur", "gbp", "jpy", "usd",
                         "try", "brl", "aud", "chf"):
                if bl.endswith(fiat) and bl[:-len(fiat)] in \
                        CRYPTO_TICKERS and len(bl) - len(fiat) >= 3:
                    is_crypto = True
                    break
    if is_crypto:
        row["asset_class"] = "crypto"
        row["region"] = "GLOBAL"
        row["pipeline"] = "crypto-bars"
        row["notes"] = "crypto — Binance/stooq bars; no VI score yet"
        if not suf:
            row["notes"] += "; bare slug — possible equity ticker " \
                "collision, verify on eToro page"
        return row

    if suf in NON_US_SUFFIX:
        row["asset_class"] = "stock"
        row["region"] = NON_US_SUFFIX[suf]
        row["pipeline"] = "uncovered"
        row["notes"] = ("non-US listing — no fundamentals source in v1"
                        if suf not in {"a", "b"} else
                        "US share class — see .a/.b handling")
        if suf in SHARE_CLASS_SUFFIX:
            row["asset_class"] = "stock"
            row["region"] = "US"
            row["pipeline"] = "vi-us-edgar"
            row["yahoo_symbol"] = f"{base.upper()}-{SHARE_CLASS_SUFFIX[suf]}"
            row["notes"] = "US share class"
        return row

    # US-facing: bare, .rth, .24-7, .us, .eur
    row["asset_class"] = "stock_or_etf"
    row["region"] = "US"
    row["pipeline"] = "vi-us-edgar"
    row["yahoo_symbol"] = base.upper().replace(".", "-")
    if suf == "24-7":
        row["notes"] = ("24/7 session variant (may be pre-IPO/private "
                        "— EDGAR will fail if unlisted)")
    elif suf == "eur":
        row["notes"] = "EUR-quoted US equity"
    elif suf == "us":
        row["notes"] = "US-venue variant"
    return row


def fetch_sitemap(refresh: bool = False) -> str:
    if SITEMAP_CACHE.exists() and not refresh:
        return SITEMAP_CACHE.read_text()
    req = urllib.request.Request(SITEMAP_URL, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        xml = r.read().decode("utf-8", "replace")
    SITEMAP_CACHE.parent.mkdir(parents=True, exist_ok=True)
    SITEMAP_CACHE.write_text(xml)
    return xml


def slugs_from_sitemap(xml: str) -> list[str]:
    out = []
    for m in re.finditer(r"<loc>https://www\.etoro\.com/markets/"
                         r"([a-z0-9.\-]+)</loc>", xml):
        out.append(m.group(1))
    return sorted(set(out))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sitemap", type=Path, default=None)
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    xml = args.sitemap.read_text() if args.sitemap \
        else fetch_sitemap(refresh=args.refresh)
    slugs = slugs_from_sitemap(xml)
    rows = [classify(s) for s in slugs]

    fields = ["etoro_slug", "base_symbol", "suffix", "asset_class",
              "region", "yahoo_symbol", "pipeline", "notes"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    by_class: dict[str, int] = {}
    by_pipe: dict[str, int] = {}
    for r in rows:
        by_class[r["asset_class"] or "unclassified"] = \
            by_class.get(r["asset_class"] or "unclassified", 0) + 1
        by_pipe[r["pipeline"] or "none"] = \
            by_pipe.get(r["pipeline"] or "none", 0) + 1
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "eToro en-markets-sitemap.xml (public, unauthenticated)",
        "n_slugs": len(slugs), "n_rows": len(rows),
        "by_asset_class": by_class, "by_pipeline": by_pipe,
        "csv": str(CSV_PATH.relative_to(ROOT)),
    }
    (OUT_DIR / "catalog-summary.json").write_text(
        json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
