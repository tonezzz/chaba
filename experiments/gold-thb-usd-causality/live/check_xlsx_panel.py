#!/usr/bin/env python3
"""QC gate + regression fixtures for parse_set_filings_xlsx.py.

Two legs (both run by default):
  fixtures — re-parse fixture zips through parse_zip_rows() (the exact
             production path) and diff against xlsx_fixtures.json.
             Catches heuristic drift: a parser change that alters
             extraction on known-tricky layouts (lone THB labels,
             combined PL&CF sheets, foreign-currency groups, unit
             exceptions) fails here before it silently corrupts the
             panel.
  panel    — scan xlsx_panel.jsonl for impossible/suspicious values.

HARD failures exit 1 (fails the daily job's emit_run so job-health
surfaces it); WARNs are logged only. No-ops rc 0 when the filings
tree / panel is absent (repo CI, dev machines).

Fixture file format: {"TICKER/zipname.zip": {"rows": [panel row, ...]}}
Regenerate after an INTENTIONAL parser change:
  python3 live/check_xlsx_panel.py --write-fixtures
"""
import json, math, os, sys, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "px", os.path.join(HERE, "parse_set_filings_xlsx.py"))
px = importlib.util.module_from_spec(spec)
spec.loader.exec_module(px)

FIXTURES = os.path.join(HERE, "xlsx_fixtures.json")
PANEL = os.path.join(px.DATA, "xlsx_panel.jsonl")

KNOWN_MULTS = {1, 10, 100, 1e3, 1e4, 1e6, 1e7, 1e8, 1e9, 1e10, 1e11}
CMP_SKIP = {"sheet", "source_zip"}  # layout labels, not data

hard, warn = [], []


def h(msg):
    hard.append(msg)
    print("HARD", msg)


def w(msg):
    warn.append(msg)
    print("WARN", msg)


def close(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)
    return a == b


def leg_fixtures(write=False):
    if not os.path.exists(FIXTURES):
        w("xlsx_fixtures.json missing — fixtures leg skipped")
        return
    fix = json.load(open(FIXTURES))
    if write:
        urlmap = px.load_url_period_map()
        out = {}
        for key in sorted(fix):
            ticker, zf = key.split("/", 1)
            zfp = os.path.join(px.FILINGS, ticker, zf)
            if not os.path.exists(zfp):
                w("fixture zip missing: %s" % zfp)
                continue
            info = urlmap.get(zf) or {}
            rows = px.parse_zip_rows(zfp, ticker,
                                     info.get("period"), info.get("endDate"))
            for r in rows:
                r.pop("sheet", None)
            out[key] = {"rows": rows}
            print("fixture %s -> %d rows" % (key, len(rows)))
        json.dump(out, open(FIXTURES, "w"), ensure_ascii=False, indent=1)
        print("wrote %s (%d fixtures)" % (FIXTURES, len(out)))
        return
    urlmap = px.load_url_period_map()
    n_checked = 0
    for key in sorted(fix):
        ticker, zf = key.split("/", 1)
        zfp = os.path.join(px.FILINGS, ticker, zf)
        if not os.path.exists(zfp):
            w("fixture zip missing: %s" % zfp)
            continue
        exp = fix[key]["rows"]
        info = urlmap.get(zf) or {}
        try:
            got = px.parse_zip_rows(zfp, ticker,
                                    info.get("period"), info.get("endDate"))
        except Exception as e:
            h("fixture %s raised: %r" % (key, e))
            continue
        n_checked += 1
        gmap = {(r["statement"], r.get("period"), r.get("endDate")):
                r for r in got}
        emap = {(r["statement"], r.get("period"), r.get("endDate")):
                r for r in exp}
        for k in sorted(set(emap) - set(gmap)):
            h("fixture %s: missing row %s" % (key, k))
        for k in sorted(set(gmap) - set(emap)):
            h("fixture %s: unexpected row %s" % (key, k))
        for k in sorted(set(emap) & set(gmap)):
            er, gr = emap[k], gmap[k]
            for f in sorted(set(er) | set(gr)):
                if f in CMP_SKIP:
                    continue
                if not close(er.get(f), gr.get(f)):
                    h("fixture %s %s: %s exp=%r got=%r"
                      % (key, k, f, er.get(f), gr.get(f)))
    print("fixtures: %d zips checked, %d hard, %d warn"
          % (n_checked, len(hard), len(warn)))


def leg_panel():
    if not os.path.exists(PANEL):
        w("panel missing: %s — panel leg skipped" % PANEL)
        return
    rows = [json.loads(l) for l in open(PANEL)]
    n_inc = n_small = 0
    per_ticker_stmt = {}
    for r in rows:
        t, s = r.get("ticker"), r.get("statement")
        per_ticker_stmt.setdefault(t, set()).add(s)
        mult = r.get("units_mult")
        if mult is not None and mult not in KNOWN_MULTS:
            h("%s/%s/%s: odd units_mult %r" % (t, s, r.get("period"), mult))
        if not r.get("period"):
            w("%s/%s: missing period (zip %s)" % (t, s, r.get("source_zip")))
        if s == "income_statement":
            n_inc += 1
            rev = r.get("total_revenue")
            if rev is not None:
                if rev <= 0 or rev > 5e13:
                    h("%s/%s: impossible revenue %g" % (t, r.get("period"), rev))
                elif rev < 1e9:
                    n_small += 1
                    w("%s/%s: suspicious-small revenue %g (zip %s)"
                      % (t, r.get("period"), rev, r.get("source_zip")))
            npf = r.get("net_profit_parent")
            if npf is not None and abs(npf) > 5e13:
                h("%s/%s: impossible net_profit_parent %g"
                  % (t, r.get("period"), npf))
            eps = r.get("eps")
            if eps is not None and abs(eps) > 500:
                h("%s/%s: eps out of range %g (unit bug?)"
                  % (t, r.get("period"), eps))
        elif s == "balance_sheet":
            ta = r.get("total_assets")
            if ta is not None and ta <= 0:
                h("%s/%s: non-positive total_assets %g"
                  % (t, r.get("period"), ta))
            tl = r.get("total_liabilities")
            if tl is not None and tl < 0:
                h("%s/%s: negative total_liabilities %g"
                  % (t, r.get("period"), tl))
            eq = r.get("equity_parent")
            if eq is not None and ta:
                if abs(eq) > 20 * ta:
                    h("%s/%s: |equity| %.3g >> 20x assets %.3g"
                      % (t, r.get("period"), abs(eq), ta))
    # systemic small-revenue: a broken unit path shrinks MANY rows, not one
    if n_inc and n_small > max(3, n_inc // 4):
        h("systemic: %d/%d income rows have revenue <1e9 — unit detection likely broken"
          % (n_small, n_inc))
    for t, stmts in sorted(per_ticker_stmt.items()):
        if "income_statement" in stmts and "balance_sheet" not in stmts:
            w("%s: income rows but no balance_sheet rows" % t)
    print("panel: %d rows, %d income, %d suspicious-small, %d hard, %d warn"
          % (len(rows), n_inc, n_small, len(hard), len(warn)))


def main():
    args = set(sys.argv[1:])
    if "--write-fixtures" in args:
        leg_fixtures(write=True)
        return 0
    do_fixtures = not os.environ.get("XLSX_QC_PANEL_ONLY")
    do_panel = "--panel-only" not in args
    if do_fixtures:
        leg_fixtures()
    if do_panel:
        leg_panel()
    if hard:
        print("QC-GATE FAIL: %d hard violation(s)" % len(hard))
        return 1
    print("QC-GATE PASS (%d warn)" % len(warn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
