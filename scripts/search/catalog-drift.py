#!/usr/bin/env python3
"""catalog-drift — diff discovered data sources vs declared catalog entries.

The catalogs (ssot.search-indexes.yml / ssot.data-catalog.yml) are manual
for every non-MDDB source — txns.db existed 7 days uncataloged before
anyone noticed (2026-12-14). This script enumerates the source classes
that actually exist on the fleet and reports drift: stores no declared
index covers, unreachable declared sources, and per-domain alert->txn
yield so unparsed sources stay visible instead of silently rotting.

Read-only; never writes the catalog (single-writer + review). Run
weekly from search-index-audit or ad-hoc; exit 0 always — DRIFT lines
are for the audit / card-comment consumer.

Discovered classes (v1):
  tony-dell ~/bank-harvest/*.db          — uncovered db = DRIFT
  tony-dell ~/{hotmail-meta.jsonl,...}   — declared file sources
  tony-dell ~/bank-alerts/*.jsonl        — per-domain alert bodies
  tony-dell ~/bank-alerts/txns/*.jsonl   — bank-alert-parse output
  tony-dell ~/bank-harvest/txns.db       — per-bank row yield (INFO)
  gdrive:bank-statements/index/*.jsonl   — gmail-index pilot
  MDDB /v1/stats collections             — INFO only (fanout
                                           self-discovers live)

Usage: catalog-drift.py [--json]
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request

DELL = os.environ.get("FANOUT_DELL_HOST", "tony-dell")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", DELL]
MDDB = os.environ.get("MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")
MDDB_CMS = os.environ.get("MDDB_CMS_URL",
                          "http://100.102.134.91:11027/v1").rstrip("/")

# ~/bank-harvest/*.db names covered by a declared ssot.search-indexes
# entry (bank-pdf-index, bank-txns). Anything else is an undeclared store.
COVERED_HARVEST_DBS = {"pdf-index.db", "txns.db"}

# Standalone stores watched by exact path (declared index id in parens).
KNOWN_STORES = [
    ("~/hotmail-meta.jsonl", "hotmail-meta"),
    ("~/.local/share/yomi/search-index.db", "yomi-line-index"),
]


def sh(args, timeout=30, inp=None):
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout, input=inp)


def remote_json(code):
    """Run python source on tony-dell via `ssh host python3 -` (stdin —
    survives quoting), return parsed JSON or None."""
    r = sh(SSH + ["python3", "-"], timeout=40, inp=code)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return None


def remote_ls(pattern):
    return remote_json(
        "import glob,os,json\n"
        "print(json.dumps(sorted(os.path.basename(p) for p in "
        "glob.glob(os.path.expanduser(%r)))))" % pattern)


def rclone_names(path):
    r = sh(["rclone", "lsf", path, "--files-only", "--max-depth", "1"])
    if r.returncode != 0:
        return None
    return sorted(x.strip() for x in r.stdout.splitlines() if x.strip())


def mddb_stats(base):
    try:
        req = urllib.request.Request(f"{base}/stats")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    drift, info = [], {}

    def unreachable(kind, where):
        drift.append({"class": kind, "item": "<unreachable>",
                      "detail": where})

    # ---- tony-dell file stores -------------------------------------
    harvest = remote_ls("~/bank-harvest/*.db")
    if harvest is None:
        unreachable("bank-harvest-db", "tony-dell:~/bank-harvest/*.db")
    else:
        info["bank-harvest-db"] = {"count": len(harvest),
                                   "location": "tony-dell:~/bank-harvest/"}
        for n in harvest:
            if n not in COVERED_HARVEST_DBS:
                drift.append({"class": "bank-harvest-db", "item": n,
                              "detail": "db file with no declared index — "
                                        "add to ssot.search-indexes.yml"})

    alerts = remote_ls("~/bank-alerts/*.jsonl")
    if alerts is None:
        unreachable("bank-alerts", "tony-dell:~/bank-alerts/*.jsonl")
    else:
        info["bank-alerts"] = {"domains": len(alerts),
                               "location": "tony-dell:~/bank-alerts/"}

    alert_txns = remote_ls("~/bank-alerts/txns/*.jsonl")
    if alert_txns is not None:
        info["bank-alerts-txns"] = {"count": len(alert_txns)}

    meta = remote_ls("~/hotmail-meta.jsonl")
    if meta is None:
        unreachable("hotmail-meta", "tony-dell:~/hotmail-meta.jsonl")
    else:
        info["hotmail-meta"] = {"count": len(meta)}

    # exact-path stores (yomi LINE index etc.) — missing file = drift
    known = remote_json(
        "import os,json\n"
        "print(json.dumps({p: os.path.exists(os.path.expanduser(p))"
        " for p in __PATHS__}))".replace(
            "__PATHS__", json.dumps([p for p, _ in KNOWN_STORES])))
    if known is not None:
        for path, idx in KNOWN_STORES:
            if known.get(path) is False:
                drift.append({"class": "known-store", "item": path,
                              "detail": f"declared index {idx} but file "
                                        "missing on tony-dell"})
            elif known.get(path):
                info.setdefault("known-stores", {})[idx] = "present"

    # ---- gdrive -----------------------------------------------------
    gidx = rclone_names("gdrive:bank-statements/index/")
    if gidx is None:
        unreachable("gmail-index", "gdrive:bank-statements/index/")
    else:
        info["gmail-index"] = {"count": len(gidx)}

    # ---- alert -> txn yield (the unparsed-source tripwire) ----------
    # Domains whose jsonl has messages but txns.db holds ~0 rows for the
    # same bank name. Newsletter-only domains (citi, etoro) are EXPECTED
    # low — reported as INFO, not DRIFT; a NEW domain showing 0 rows is
    # the signal. Yield is per-domain msgs vs txns rows where
    # bank=<domain>; name mismatches (krungthai->ktb?) show as info.
    yield_rows = remote_json(r'''
import json, os, sqlite3, glob, collections
counts = collections.Counter()
for p in glob.glob(os.path.expanduser("~/bank-alerts/*.jsonl")):
    dom = os.path.basename(p)[:-6]
    n = 0
    try:
        for _ in open(p, errors="replace"):
            n += 1
    except OSError:
        pass
    counts[dom] = n
rows = collections.Counter()
try:
    con = sqlite3.connect("file:%s?mode=ro" % os.path.expanduser(
        "~/bank-harvest/txns.db"), uri=True)
    for b, n in con.execute(
            "SELECT bank, COUNT(*) FROM txns WHERE source='alert'"
            " GROUP BY bank"):
        rows[b] = n
    con.close()
except Exception:
    pass
print(json.dumps({"alerts": dict(counts), "txns": dict(rows)}))
''')
    if yield_rows:
        # jsonl domain -> txns.bank alias where names differ
        # (kbank-legacy alerts are K-Cyber = kasikorn rows). Aliased
        # domains share the bank's row bucket — can't be split without
        # doc-level analysis, so show the bucket once under the bank.
        ALIAS = {"kbank-legacy": "kasikorn"}
        alerts = yield_rows.get("alerts", {})
        txns = yield_rows.get("txns", {})
        y = []
        for dom, msgs in sorted(alerts.items()):
            bank = ALIAS.get(dom, dom)
            if dom in ALIAS:
                y.append({"domain": dom, "alert_msgs": msgs,
                          "txn_rows": None,
                          "note": f"rows counted under '{bank}'"})
            else:
                extra = [d for d, b in ALIAS.items() if b == dom
                         and d in alerts]
                note = (f"bucket incl. {', '.join(extra)}"
                        if extra else "")
                y.append({"domain": dom, "alert_msgs": msgs,
                          "txn_rows": txns.get(bank, 0), "note": note})
        info["alert-yield"] = y

    # ---- MDDB planes (info only) ------------------------------------
    for label, base in (("mddb-primary", MDDB), ("mddb-cms", MDDB_CMS)):
        st = mddb_stats(base)
        if st is None:
            unreachable(label, base)
        else:
            info[label] = {"collections":
                           len(st.get("collections") or [])}

    if args.json:
        print(json.dumps({"info": info, "drift": drift}, indent=2,
                         default=str))
        return
    for d in drift:
        print(f"DRIFT {d['class']}: {d['item']} — {d['detail']}")
    if not drift:
        print("OK — no uncataloged stores or unreachable declared sources")
    for k, v in info.items():
        if k == "alert-yield":
            print("INFO alert-yield (domain: msgs->txn rows):")
            for r in v:
                rows_s = ("-" if r["txn_rows"] is None
                          else str(r["txn_rows"]))
                note = f" ({r['note']})" if r.get("note") else ""
                print(f"  {r['domain']}: {r['alert_msgs']} -> "
                      f"{rows_s}{note}")
        else:
            print(f"INFO {k}: {v}")


if __name__ == "__main__":
    sys.exit(main())
