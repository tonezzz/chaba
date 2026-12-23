#!/usr/bin/env python3
"""catalog-drift — diff discovered data sources vs declared catalog entries.

The catalogs (ssot.search-indexes.yml / ssot.data-catalog.yml) are manual
for every non-MDDB source — txns.db existed 7 days uncataloged before
anyone noticed (2026-12-14), and the CMS MDDB plane :11027 serves ~20k
infrastructure-ssot + 500k job-runs docs with no search-indexes entry
to this day. This script enumerates the source classes that actually
exist on the fleet and reports drift: stores no declared index covers,
unreachable declared sources, gdrive files no manifest row catalogs,
and per-domain alert->txn yield so unparsed sources stay visible
instead of silently rotting.

Read-only; never writes the catalog (single-writer + review). Runs
weekly inside ansible/playbooks/search-index-audit.yml with --alert,
which files one board-api /inbox entry per drift item (deduped by a
local state file — repeat window --alert-repeat-h, default 168h).
Exit 0 always — DRIFT lines are for the audit / inbox consumer.

Discovered classes (v2 — coverage is registry-driven, not hardcoded):
  tony-dell ~/bank-harvest/*.db          — uncovered db = DRIFT
  tony-dell ~/{hotmail-meta.jsonl,...}   — declared file sources
  tony-dell ~/bank-alerts/*.jsonl        — per-domain alert bodies
  tony-dell ~/bank-alerts/txns/*.jsonl   — bank-alert-parse output;
                                           dir_glob checks are
                                           non-recursive so this
                                           subdir needs its own entry
  tony-dell ~/bank-harvest/txns.db       — per-bank row yield (INFO)
  gdrive:bank-statements/ tree vs       — files absent from every
    _manifest*.jsonl union                 _manifest*.jsonl = DRIFT;
                                           manifest rows pointing at
                                           missing files = DRIFT
  gdrive:bank-statements/index/*.jsonl   — gmail-index pilot (INFO)
  MDDB /v1/stats both planes            — plane base URL absent from
                                           every declared index
                                           location/check.url = DRIFT;
                                           collection counts INFO

Usage: catalog-drift.py [--json] [--alert] [--alert-repeat-h H]
                        [--board-api URL] [--state PATH]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

DELL = os.environ.get("FANOUT_DELL_HOST", "tony-dell")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", DELL]
MDDB = os.environ.get("MDDB_URL", "http://100.102.134.91:11023/v1").rstrip("/")
MDDB_CMS = os.environ.get("MDDB_CMS_URL",
                          "http://100.102.134.91:11027/v1").rstrip("/")
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
REGISTRY = (Path(__file__).resolve().parents[2]
            / "docs/ssot/infrastructure/ssot.search-indexes.yml")
STATE_DEFAULT = "~/.local/state/catalog-drift-alerts.json"
INBOX_LABEL = "catalog-drift"
MEMBER_CAP = 25

# kbank-legacy alerts are K-Cyber = kasikorn rows (yield-table alias).
YIELD_ALIAS = {"kbank-legacy": "kasikorn"}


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


def rclone(args, timeout=120):
    return sh(["rclone"] + args, timeout=timeout)


def mddb_stats(base):
    try:
        req = urllib.request.Request(f"{base}/stats")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except Exception:
        return None


# ------------------------------------------------------- declared side

def load_registry(path=None):
    """ssot.search-indexes.yml -> list of index dicts, or None."""
    try:
        import yaml
        return (yaml.safe_load(Path(path or REGISTRY).read_text()) or {}
                ).get("indexes") or []
    except Exception as e:
        sys.stderr.write(f"catalog-drift: registry load failed: {e}\n")
        return None


def _tilde_regex(pat):
    """Coverage matcher for tilde-form paths. `*`/`?` match within one
    path segment — same semantics as the probe's non-recursive
    glob.glob, so '~/bank-alerts/*.jsonl' does NOT cover
    '~/bank-alerts/txns/x.jsonl'."""
    out = []
    for ch in pat:
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(ch))
    return re.compile("^" + "".join(out) + "$")


def declared_file_specs(indexes):
    """Tilde-form path patterns declared by file-plane indexes.

    Sources: each index's `location:` tokens starting with '~' and its
    `check.path` (+ `check.pattern` for dir_glob). Returns
    [(index_id, compiled_regex)]."""
    specs = []
    for idx in indexes:
        iid = idx.get("id", "?")
        cands = []
        if idx.get("location"):
            cands.append(str(idx["location"]))
        chk = idx.get("check") or {}
        if chk.get("path"):
            cands.append(str(chk["path"]))
        for c in cands:
            for tok in re.split(r"[\s,+]+", c):
                tok = tok.strip().strip("\"'")
                if tok.startswith("~"):
                    specs.append((iid, _tilde_regex(tok)))
        if chk.get("type") == "dir_glob" and \
                str(chk.get("path", "")).startswith("~"):
            pat = str(chk["path"]).rstrip("/") + "/" + \
                str(chk.get("pattern") or "*")
            specs.append((iid, _tilde_regex(pat)))
    return specs


def covering_index(path, specs):
    for iid, rx in specs:
        if rx.match(path):
            return iid
    return None


def declared_bases(indexes):
    """scheme://host:port bases declared by any index location or
    check.url — the MDDB-plane coverage test."""
    bases = set()
    for idx in indexes:
        texts = [idx.get("location"), (idx.get("check") or {}).get("url")]
        for t in texts:
            if not t:
                continue
            for m in re.finditer(r"https?://[^\s\"')]+", str(t)):
                p = urllib.parse.urlsplit(m.group(0))
                if p.netloc:
                    bases.add(f"{p.scheme}://{p.netloc}")
    return bases


def plane_base(url):
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


# ------------------------------------------------------------- inbox

def file_inbox(text, priority="medium"):
    body = {"text": text, "label": INBOX_LABEL, "priority": priority,
            "tags": ["catalog-drift", "search-index", "uncataloged-source"],
            "owner": "tony", "session": "catalog-drift.py"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"catalog-drift: inbox post failed: {e}\n")
        return False


def alert_drift(drift, repeat_h, state_path):
    """One /inbox entry per drift item, deduped by content signature —
    same item re-alerts only after repeat_h hours. Unreachable legs
    (probe blind spots) file at low priority; catalog gaps at medium."""
    sp = Path(state_path).expanduser()
    try:
        state = json.loads(sp.read_text())
    except Exception:
        state = {}
    now = time.time()
    out = {"filed": 0, "muted": 0, "failed": 0}
    for d in drift:
        members = sorted(d.get("members") or [d["item"]])
        sig = hashlib.sha1(
            (d["class"] + "|" + d["item"] + "|" + "|".join(members))
            .encode()).hexdigest()[:16]
        if now - float(state.get(sig, 0)) < repeat_h * 3600:
            out["muted"] += 1
            continue
        pri = d.get("priority") or (
            "low" if d["item"] == "<unreachable>" else "medium")
        text = (f"Search catalog drift — {d['class']}: {d['item']}. "
                f"{d['detail']} The catalog is manual "
                f"(ssot.search-indexes.yml / ssot.data-catalog.yml) — "
                f"declare the source or exclude it; the detector never "
                f"auto-writes.")
        if file_inbox(text, pri):
            state[sig] = now
            out["filed"] += 1
        else:
            out["failed"] += 1
    try:
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(state, indent=1, sort_keys=True))
    except Exception as e:
        sys.stderr.write(f"catalog-drift: state write failed: {e}\n")
    return out


# ---------------------------------------------------------------- run

def main():
    global BOARD_API
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--alert", action="store_true",
                    help="file board-api /inbox entries for drift items")
    ap.add_argument("--alert-repeat-h", type=float, default=168.0)
    ap.add_argument("--board-api", default=BOARD_API)
    ap.add_argument("--state", default=STATE_DEFAULT)
    ap.add_argument("--registry", default=str(REGISTRY))
    args = ap.parse_args()

    BOARD_API = args.board_api.rstrip("/")

    drift, info = [], {}

    def unreachable(kind, where):
        drift.append({"class": kind, "item": "<unreachable>",
                      "detail": where})

    indexes = load_registry(args.registry)
    specs = declared_file_specs(indexes) if indexes is not None else []
    bases = declared_bases(indexes) if indexes is not None else set()
    if indexes is None:
        info["registry"] = {"error": f"cannot load {args.registry}"}
    else:
        info["registry"] = {"indexes": len(indexes),
                            "file_specs": len(specs),
                            "url_bases": sorted(bases)}

    # ---- tony-dell file stores -------------------------------------
    harvest = remote_ls("~/bank-harvest/*.db")
    if harvest is None:
        unreachable("bank-harvest-db", "tony-dell:~/bank-harvest/*.db")
    else:
        uncovered = []
        for n in harvest:
            p = "~/bank-harvest/" + n
            cov = covering_index(p, specs)
            if cov is None:
                uncovered.append(n)
                drift.append({"class": "bank-harvest-db", "item": n,
                              "detail": "db file with no declared index — "
                                        "add to ssot.search-indexes.yml"})
        info["bank-harvest-db"] = {"count": len(harvest),
                                   "location": "tony-dell:~/bank-harvest/",
                                   "uncovered": uncovered}

    alerts = remote_ls("~/bank-alerts/*.jsonl")
    if alerts is None:
        unreachable("bank-alerts", "tony-dell:~/bank-alerts/*.jsonl")
    else:
        uncovered = [n for n in alerts
                     if covering_index("~/bank-alerts/" + n, specs)
                     is None]
        for n in uncovered:
            drift.append({"class": "bank-alerts", "item": n,
                          "detail": "domain jsonl not matched by any "
                                    "declared dir_glob/location spec"})
        info["bank-alerts"] = {"domains": len(alerts),
                               "location": "tony-dell:~/bank-alerts/",
                               "uncovered": uncovered}

    # bank-alert-parse txns/ output — a subdir, so the non-recursive
    # dir_glob on ~/bank-alerts/*.jsonl does NOT cover it; it needs its
    # own declared entry (or an explicit exclusion) to stop drifting.
    alert_txns = remote_ls("~/bank-alerts/txns/*.jsonl")
    if alert_txns is None:
        unreachable("bank-alerts-txns", "tony-dell:~/bank-alerts/txns/")
    else:
        uncovered = [n for n in alert_txns
                     if covering_index("~/bank-alerts/txns/" + n, specs)
                     is None]
        if uncovered:
            drift.append({
                "class": "bank-alerts-txns",
                "item": "~/bank-alerts/txns/",
                "detail": f"{len(uncovered)} bank-alert-parse output "
                          f"files ({', '.join(uncovered[:8])}"
                          f"{'…' if len(uncovered) > 8 else ''}) have no "
                          f"declared index — dir_glob checks are "
                          f"non-recursive; declare a txns/ entry or "
                          f"exclude the store",
                "members": ["~/bank-alerts/txns/" + n for n in uncovered]})
        info["bank-alerts-txns"] = {"count": len(alert_txns),
                                   "uncovered": uncovered}

    meta = remote_ls("~/hotmail-meta.jsonl")
    if meta is None:
        unreachable("hotmail-meta", "tony-dell:~/hotmail-meta.jsonl")
    else:
        info["hotmail-meta"] = {"count": len(meta)}

    # ---- gdrive:bank-statements tree vs manifest union ---------------
    # Every _manifest*.jsonl lane catalogs drive_path rows; the PDF
    # tree is the reality. Both diff directions are drift: files no
    # manifest catalogs (uncataloged uploads) and manifest rows whose
    # file vanished (stale catalog).
    lst = rclone(["lsf", "gdrive:bank-statements/", "--files-only",
                  "--max-depth", "1"], timeout=60)
    if lst.returncode != 0:
        unreachable("gdrive-bank-statements",
                    "rclone lsf gdrive:bank-statements/")
    else:
        top = [n.strip() for n in lst.stdout.splitlines() if n.strip()]
        mans = sorted(n for n in top
                      if n.startswith("_manifest") and n.endswith(".jsonl"))
        manifest_paths = {}
        for m in mans:
            c = rclone(["cat", f"gdrive:bank-statements/{m}"], timeout=180)
            if c.returncode != 0:
                continue
            for line in c.stdout.splitlines():
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                dp = str(d.get("drive_path") or "")
                pre = "gdrive:bank-statements/"
                rel = dp[len(pre):] if dp.startswith(pre) else dp
                if rel:
                    manifest_paths[rel] = m
        idx_count = 0
        tree = rclone(["lsf", "gdrive:bank-statements/", "--files-only",
                       "--recursive"], timeout=240)
        if tree.returncode != 0:
            unreachable("gdrive-bank-statements-tree",
                        "rclone lsf -R gdrive:bank-statements/")
            idx = rclone(["lsf", "gdrive:bank-statements/index/",
                          "--files-only"], timeout=60)
            if idx.returncode == 0:
                idx_count = len([n for n in idx.stdout.splitlines()
                                 if n.strip()])
        else:
            files = set()
            for n in tree.stdout.splitlines():
                n = n.strip()
                if not n or n.startswith("_manifest"):
                    continue
                if n.startswith("index/"):
                    idx_count += 1
                    continue
                files.add(n)
            uncataloged = sorted(files - set(manifest_paths))
            stale = sorted(set(manifest_paths) - files)
            if uncataloged:
                drift.append({
                    "class": "gdrive-tree-uncataloged",
                    "item": "gdrive:bank-statements/",
                    "detail": f"{len(uncataloged)} Drive files absent from "
                              f"every _manifest*.jsonl ({', '.join(mans)})"
                              f" — uploads outside the harvest lanes; "
                              f"catalog or remove",
                    "members": uncataloged[:MEMBER_CAP]})
            if stale:
                drift.append({
                    "class": "gdrive-manifest-stale",
                    "item": "gdrive:bank-statements/ manifests",
                    "detail": f"{len(stale)} manifest drive_path rows "
                              f"point at files missing from the Drive "
                              f"tree — stale catalog entries",
                    "members": stale[:MEMBER_CAP]})
            info["gdrive-bank-statements"] = {
                "manifests": mans, "manifest_paths": len(manifest_paths),
                "tree_files": len(files),
                "uncataloged": len(uncataloged), "stale": len(stale)}
        info["gmail-index"] = {"count": idx_count}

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
        alerts = yield_rows.get("alerts", {})
        txns = yield_rows.get("txns", {})
        y = []
        for dom, msgs in sorted(alerts.items()):
            bank = YIELD_ALIAS.get(dom, dom)
            if dom in YIELD_ALIAS:
                y.append({"domain": dom, "alert_msgs": msgs,
                          "txn_rows": None,
                          "note": f"rows counted under '{bank}'"})
            else:
                extra = [d for d, b in YIELD_ALIAS.items() if b == dom
                         and d in alerts]
                note = (f"bucket incl. {', '.join(extra)}"
                        if extra else "")
                y.append({"domain": dom, "alert_msgs": msgs,
                          "txn_rows": txns.get(bank, 0), "note": note})
        info["alert-yield"] = y

    # ---- MDDB planes -----------------------------------------------
    # Coverage = plane base URL declared by some index location or
    # check.url. Per-collection diff has no declared side (the mddb
    # entry covers "all collections" on its plane), so collections
    # roll up to per-plane counts + residue/excluded names as INFO.
    for label, base in (("mddb-primary", MDDB), ("mddb-cms", MDDB_CMS)):
        st = mddb_stats(base)
        pb = plane_base(base)
        if st is None:
            unreachable(label, base)
            continue
        cols = st.get("collections") or []
        docs = sum(c.get("documentCount") or 0 for c in cols)
        if pb not in bases:
            drift.append({
                "class": "mddb-plane",
                "item": pb,
                "detail": f"{len(cols)} collections / {docs} docs served "
                          f"but no ssot.search-indexes.yml entry declares "
                          f"this plane — fanout already cross-searches "
                          f"it; add an index entry (check.type "
                          f"http_health, expect_json_status healthy)"})
        excluded = [c.get("name") for c in cols
                    if (c.get("documentCount") or 0) >= 3
                    and re.search(r"(^|[-_])(test|scratch|probe|capacity|"
                                  r"verify)([-_]|$)",
                                  c.get("name") or "", re.I)]
        empty = sum(1 for c in cols if not (c.get("documentCount") or 0))
        info[label] = {"plane": pb, "collections": len(cols),
                       "docs": docs, "declared": pb in bases,
                       "empty_collections": empty,
                       "fanout_excluded_nonempty": excluded}

    alerts_summary = None
    if args.alert:
        alerts_summary = alert_drift(drift, args.alert_repeat_h,
                                     args.state)

    if args.json:
        print(json.dumps({"info": info, "drift": drift,
                          "alerts": alerts_summary}, indent=2,
                         default=str))
        return
    for d in drift:
        print(f"DRIFT {d['class']}: {d['item']} — {d['detail']}")
    if not drift:
        print("OK — no uncataloged stores or unreachable declared sources")
    if alerts_summary:
        print(f"ALERT inbox: {alerts_summary}")
    for k, v in info.items():
        if k == "alert-yield":
            print("INFO alert-yield (domain: msgs->txn rows):")
            for r in v:
                rows_s = ("-" if r["txn_rows"] is None
                          else str(r["txn_rows"]))
                note = f" ({r['note']})" if r.get("note") else ""
                print(f"  {r['domain']}: {r['alert_msgs']} -> "
                      f"{rows_s}{note}")
        elif k == "registry":
            print(f"INFO registry: {v.get('indexes')} indexes, "
                  f"{v.get('file_specs')} file specs, "
                  f"{len(v.get('url_bases') or [])} url bases"
                  + (f" — {v['error']}" if v.get("error") else ""))
        else:
            print(f"INFO {k}: {v}")


if __name__ == "__main__":
    sys.exit(main())
