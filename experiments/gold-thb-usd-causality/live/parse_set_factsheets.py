#!/usr/bin/env python3
"""Parse harvested SET API JSONs into a unified fundamentals panel.

Input : data/set50_factsheets/api/<T>/*.json  (from fetch_set_bulk.py api phase)
Output: data/set50_factsheets/fundamentals_panel.jsonl  (kind=fs|ratio|highlight|growth)
        data/set50_factsheets/fundamentals_latest.csv   (one row per ticker, latest period)

Account-code map covers the normalized 6xx factsheet series (all listed
companies) and key 1xx/2xx detailed-series codes (financial institutions).
Raw accountCode->value is always preserved under "accounts" so nothing is
lost even where no canonical name exists yet.

Units: financial-statement account amounts are as reported by the SET API —
the normalized 6xx series is in thousand THB (e.g. BANPU 9M2026 revenue
151,226,095 = ~151.2B THB); per-share fields like eps are in THB/share.

PANEL AUTHORITY: this file owns ratios, valuation highlights, growth
rates and dividend events. For audited IS/BS/CF line items prefer
xlsx_panel.jsonl (parse_set_filings_xlsx.py); Wayback snapshots own
pre-API-window history (set50_factsheet_panel.jsonl).
"""
import json, os, csv, sys, glob

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
API = os.path.join(DATA, "api")
OUT_JSONL = os.path.join(DATA, "fundamentals_panel.jsonl")
OUT_CSV = os.path.join(DATA, "fundamentals_latest.csv")

# canonical name per SET accountCode (Thai factsheet normalized series 6xx,
# plus key detailed-series codes used by financial institutions)
ACCT = {
    # income statement (6xx normalized)
    "624": "revenue_from_ops", "625": "other_revenue", "626": "total_revenue",
    "627": "cost_of_sales", "628": "sales_admin_expense",
    "629": "total_cost_expense", "630": "ebitda", "631": "da",
    "632": "pbt_before_finance_tax", "633": "net_profit_parent", "634": "eps",
    # balance sheet (6xx normalized)
    "601": "cash_equivalents", "602": "net_trade_receivables", "603": "inventory",
    "604": "total_current_assets", "605": "net_ppe", "606": "total_noncurrent_assets",
    "607": "total_assets", "608": "bank_overdraft_loans", "609": "net_trade_payables",
    "610": "current_portion_ltd", "611": "total_current_liabilities",
    "612": "total_noncurrent_liabilities", "613": "total_liabilities",
    "614": "paidup_capital", "615": "share_capital_paid", "616": "share_premium_discount",
    "617": "retained_earnings", "618": "treasury_shares", "619": "subsidiary_held_shares",
    "620": "other_equity_components", "621": "capital_surplus_deficit",
    "622": "equity_parent", "623": "minority_interest",
    # cash flow (6xx normalized)
    "635": "ocf", "636": "icf", "637": "fcf", "638": "net_cash_change",
    # detailed series - financial institutions / banks (1xx-2xx)
    "101": "cash", "102": "interbank_net", "103": "net_investments",
    "104": "net_loans_receivables", "105": "loans_receivable",
    "125": "interest_income", "126": "interest_expense", "127": "net_interest_income",
    "128": "fee_and_service_income", "129": "fee_and_service_expense",
    "130": "net_fee_service_income", "131": "dividend_income",
    "132": "investment_gain_loss", "133": "fvtpl_gain_loss",
    "134": "other_operating_expense", "135": "employee_expense",
    "136": "premises_equipment_expense", "137": "credit_impairment_reversal",
    "138": "profit_before_tax", "139": "net_profit_parent_d", "140": "eps_d",
}

STATEMENT_OF = {
    "factsheet_fin_is": "income_statement",
    "factsheet_fin_bs": "balance_sheet",
    "factsheet_fin_cf": "cash_flow",
    "stock_latest_full": "latest_full",
}
KIND_OF = {
    "factsheet_fin_is": "fs", "factsheet_fin_bs": "fs", "factsheet_fin_cf": "fs",
    "stock_latest_full": "fs",
    "factsheet_ratio": "ratio", "factsheet_highlight": "highlight",
    "factsheet_growth": "growth",
}

PERIOD_KEYS = ("quarter", "year", "beginDate", "endDate", "asOfDate",
               "fsType", "status", "isRestatement", "restatementDate")


def load_json(fp):
    try:
        return json.load(open(fp))
    except Exception:
        return None


def filings_of(d):
    """Normalize endpoint payload -> list of filing dicts."""
    if isinstance(d, dict):
        data = d.get("data", d)
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            return [data]
        return []
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    return []


def canon_accounts(accounts):
    """accounts[] -> {code: amount} plus canonical-name metrics dict."""
    raw, metrics = {}, {}
    for a in accounts or []:
        if not isinstance(a, dict):
            continue
        code = str(a.get("accountCode", ""))
        amt = a.get("amount")
        if code:
            raw[code] = amt
        name = ACCT.get(code)
        if name and name not in metrics:
            metrics[name] = amt
    return raw, metrics


def base_row(t, slug, filing):
    row = {"ticker": t, "kind": KIND_OF.get(slug, slug),
           "endpoint": slug}
    for k in PERIOD_KEYS:
        if k in filing:
            row[k] = filing[k]
    # canonical period label e.g. 9M2026 / Q3-2025
    q, y = filing.get("quarter"), filing.get("year")
    if q and y:
        row["period"] = "%s%d" % (q, y)
    if slug in STATEMENT_OF:
        row["statement"] = STATEMENT_OF[slug]
    return row


TRANSFORMED = {"accounts", "data"}  # handled explicitly above; skip in passthrough


def parse_filing(t, slug, filing):
    row = base_row(t, slug, filing)
    if "downloadUrl" in filing:
        row["downloadUrl"] = filing["downloadUrl"]
    if "accounts" in filing:
        raw, metrics = canon_accounts(filing["accounts"])
        row["accounts"] = raw
        row.update(metrics)
    # ratio/growth rows carry data[] = [{accountName, value}]
    if "data" in filing and isinstance(filing["data"], list):
        vals = {}
        for item in filing["data"]:
            if isinstance(item, dict) and "accountName" in item:
                vals[item["accountName"]] = item.get("value")
        row["values"] = vals
    # passthrough: preserve every other filing field (dividend events, board
    # members, company profile, highlight valuation fields, etc.)
    for k, v in filing.items():
        if k not in row and k not in TRANSFORMED:
            row[k] = v
    return row


def main():
    rows = []
    tickers = sorted(d for d in os.listdir(API)
                     if os.path.isdir(os.path.join(API, d)))
    for t in tickers:
        for fp in sorted(glob.glob(os.path.join(API, t, "*.json"))):
            slug = os.path.basename(fp)[:-5]
            d = load_json(fp)
            if d is None:
                continue
            for filing in filings_of(d):
                rows.append(parse_filing(t, slug, filing))

    with open(OUT_JSONL, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("panel rows:", len(rows))

    # latest-period summary CSV: newest fs row per ticker -> key metrics
    latest = {}
    for r in rows:
        if r.get("kind") != "fs" or "net_profit_parent" not in r and "total_revenue" not in r:
            continue
        key = (r.get("endDate") or "", r.get("asOfDate") or "")
        if r["ticker"] not in latest or key > latest[r["ticker"]][0]:
            latest[r["ticker"]] = (key, r)
    # merge per ticker across statements: keep max-endDate row per statement
    by_ts = {}
    for r in rows:
        if r.get("kind") != "fs":
            continue
        k = (r["ticker"], r.get("statement"))
        key = (r.get("endDate") or "", r.get("asOfDate") or "")
        if k not in by_ts or key > by_ts[k][0]:
            by_ts[k] = (key, r)
    cols = ["ticker", "period", "endDate", "statement",
            "total_revenue", "net_profit_parent", "eps", "ebitda",
            "total_assets", "total_liabilities", "equity_parent",
            "minority_interest", "ocf", "paidup_capital"]
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for (t, stmt), (_, r) in sorted(by_ts.items()):
            out = {"ticker": t, "statement": stmt}
            for c in cols[2:]:
                out[c] = r.get(c)
            out["period"] = r.get("period")
            w.writerow(out)
    print("latest csv rows:", len(by_ts), "->", OUT_CSV)


if __name__ == "__main__":
    main()
