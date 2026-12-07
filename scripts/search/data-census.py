#!/usr/bin/env python3
"""data-census — snapshot the shape of the data estate.

Card OPS-1989. Reads docs/ssot/infrastructure/ssot.data-catalog.yml (the
declared asset registry) and probes every asset's `census:` block,
writing reports/data-catalog/<utc-ts>/census.yml + census.md — the
durable "what data exists, how much, how fresh" snapshot that report
pipelines and find flows consult before deciding where to look.

Probes are read-only and degrade per-asset: an unreachable source marks
that asset `error`, never aborts the run. Remote file-plane assets go
through `ssh <host> python3 -` (same pattern as fanout.py); gdrive
assets through rclone; APIs over plain HTTP. Stdlib only.

Usage:
  data-census.py [--catalog PATH] [--out DIR] [--timeout 45] [--json]

Run from any chaba checkout (repo-tree probes measure THIS checkout).
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MDDB = os.environ.get("MDDB_URL", "http://100.102.134.91:11023").rstrip("/")
BOARD = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DELL = os.environ.get("FANOUT_DELL_HOST", "tony-dell")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", DELL]


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / ".git").exists():
            return p
    return Path.cwd()


def sh(args, timeout=45, inp=None):
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout, input=inp)


def http_json(url, payload=None, timeout=30):
    if payload is None:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _sub(code, **params):
    for k, v in params.items():
        code = code.replace("__%s__" % k, json.dumps(v))
    return code


def _remote_python(code, timeout):
    r = sh(SSH + ["python3", "-"], timeout=timeout, inp=code)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200])
    return r.stdout


def _load_catalog(path):
    import yaml
    return yaml.safe_load(open(path))


# ----------------------------------------------------------------- probes

def p_mddb_stats(asset, params, timeout):
    # params.base overrides the plane — collections are partitioned
    # across mddbd instances (leader :11023 vs cms content plane :11027);
    # a collection name on the wrong plane reads as ~empty (OPS-2015:
    # chaba-lessons censused 2 docs on the leader, real corpus is 271
    # on the CMS plane).
    base = (params.get("base") or MDDB).rstrip("/")
    data = http_json(f"{base}/v1/stats", payload={}, timeout=timeout)
    cols = data.get("collections") or []
    stats = {
        "plane": base,
        "database_size_bytes": data.get("databaseSize"),
        "collections": len(cols),
        "total_docs": sum(c.get("documentCount") or 0 for c in cols),
        "mode": data.get("mode"),
    }
    if params.get("collection"):
        want = params["collection"]
        for c in cols:
            if c.get("name") == want:
                stats["collection_docs"] = c.get("documentCount")
                stats["collection_revisions"] = c.get("revisionCount")
                break
        else:
            stats["collection_docs"] = None
            stats["collection_error"] = f"{want} not in stats"
    return stats


def p_board_stats(asset, params, timeout):
    data = http_json(f"{BOARD}/cards?limit=1&fields=id", timeout=timeout)
    return {"cards_total": data.get("total"), "health": "ok"}


def p_local_glob(asset, params, timeout):
    root = repo_root()
    path = root / params["path"]
    files = [p for p in path.rglob(params.get("pattern", "*"))
             if p.is_file()] if path.is_dir() else []
    return {"path": params["path"], "files": len(files),
            "bytes": sum(p.stat().st_size for p in files)}


def p_repo_tree(asset, params, timeout):
    root = repo_root()
    head = sh(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
              timeout=15).stdout.strip()
    counts = {}
    for sub in ("docs/ssot", "docs/reports", "docs/ada-memory",
                "docs/ssot/kanban/cards", "docs/ssot/focus-inbox"):
        d = root / sub
        n = sum(1 for p in d.rglob("*") if p.is_file()) if d.is_dir() else 0
        counts[sub] = n
    counts["git_head"] = head
    return counts


def p_ssh_file_stats(asset, params, timeout):
    code = _sub(r'''
import json, os, time
p = os.path.expanduser(__PATH__)
out = {"path": p}
try:
    st = os.stat(p)
    out["bytes"] = st.st_size
    out["age_hours"] = round((time.time() - st.st_mtime) / 3600, 1)
    out["lines"] = 0
    first = last = None
    with open(p, "r", errors="replace") as f:
        for line in f:
            if first is None:
                first = line.strip()[:200]
            last = line.strip()[:200]
            out["lines"] += 1
    out["first_line"] = first
    out["last_line"] = last
except OSError as e:
    out["error"] = str(e)[:160]
print(json.dumps(out))
''', PATH=params["path"])
    return json.loads(_remote_python(code, timeout))


def p_ssh_sqlite_stats(asset, params, timeout):
    code = _sub(r'''
import json, os, sqlite3
p = os.path.expanduser(__PATH__)
out = {"path": p, "results": {}}
try:
    con = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
    for name, q in __QUERIES__.items():
        try:
            row = con.execute(q).fetchone()
            out["results"][name] = row[0] if row else None
        except Exception as e:
            out["results"][name] = "ERR: " + str(e)[:120]
    con.close()
except Exception as e:
    out["error"] = str(e)[:160]
print(json.dumps(out))
''', PATH=params["path"], QUERIES=params["queries"])
    return json.loads(_remote_python(code, timeout))


def p_ssh_dir_stats(asset, params, timeout):
    code = _sub(r'''
import glob, json, os, time
paths = sorted(glob.glob(os.path.expanduser(__PATH__ + "/" + __PATTERN__)))
total = 0
newest = 0
for p in paths:
    try:
        st = os.stat(p)
        total += st.st_size
        newest = max(newest, st.st_mtime)
    except OSError:
        pass
out = {"files": len(paths), "bytes": total,
       "age_hours": round((time.time() - newest) / 3600, 1) if newest else None}
print(json.dumps(out))
''', PATH=params["path"], PATTERN=params.get("pattern", "*"))
    return json.loads(_remote_python(code, timeout))


def p_rclone_stats(asset, params, timeout):
    path = params["path"]
    r = sh(["rclone", "size", path, "--json"], timeout=timeout * 2)
    stats = {}
    if r.returncode == 0:
        try:
            stats.update(json.loads(r.stdout))
        except ValueError:
            stats["size_raw"] = r.stdout.strip()[:200]
    else:
        stats["error"] = (r.stderr or "rclone size failed")[:160]
    # single .jsonl → line count via cat|wc
    if path.endswith(".jsonl") and r.returncode == 0:
        c = sh(["rclone", "cat", path], timeout=timeout * 2)
        if c.returncode == 0:
            stats["lines"] = c.stdout.count("\n")
    return stats


def p_local_cache_stats(asset, params, timeout):
    base = Path(os.path.expanduser(
        params.get("path", "~/.cache/devin/info-find")))
    audits = list(base.rglob("audit.ndjson")) if base.is_dir() else []
    sessions = {p.parent for p in audits}
    return {"projects": len({p.parent.parent.parent.name
                             for p in audits}) if audits else 0,
            "sessions": len(sessions), "audit_files": len(audits),
            "host": os.uname().nodename}


def p_job_results_stats(asset, params, timeout):
    p = Path(os.path.expanduser(params["path"]))
    out = {"path": params["path"], "host": os.uname().nodename}
    try:
        st = p.stat()
        out["bytes"] = st.st_size
        out["age_hours"] = round((time.time() - st.st_mtime) / 3600, 1)
        lines = p.read_text(errors="replace").splitlines()
        out["lines"] = len(lines)
        if lines:
            out["first"] = lines[0][:160]
            out["last"] = lines[-1][:160]
    except OSError as e:
        out["error"] = str(e)[:160]
    return out


PROBES = {
    "mddb_stats": p_mddb_stats,
    "board_stats": p_board_stats,
    "local_glob": p_local_glob,
    "repo_tree": p_repo_tree,
    "ssh_file_stats": p_ssh_file_stats,
    "ssh_sqlite_stats": p_ssh_sqlite_stats,
    "ssh_dir_stats": p_ssh_dir_stats,
    "rclone_stats": p_rclone_stats,
    "local_cache_stats": p_local_cache_stats,
    "job_results_stats": p_job_results_stats,
}


# ------------------------------------------------------------------ main

def census_asset(asset, timeout):
    spec = asset.get("census") or {}
    probe = PROBES.get(spec.get("probe"))
    entry = {"id": asset.get("id"), "title": asset.get("title"),
             "domain": asset.get("domain"), "kind": asset.get("kind"),
             "sensitivity": asset.get("sensitivity"),
             "probe": spec.get("probe")}
    if probe is None:
        entry.update(status="unprobed",
                     error=f"no probe '{spec.get('probe')}'")
        return entry
    try:
        entry["status"] = "ok"
        entry["stats"] = probe(asset, spec.get("params") or {}, timeout)
    except Exception as e:
        entry["status"] = "error"
        entry["error"] = str(e)[:200]
    return entry


def fmt_stats(stats):
    """One-line summary of the most informative stats keys."""
    if not isinstance(stats, dict):
        return ""
    parts = []
    for k in ("total_docs", "collections", "cards_total", "files",
              "lines", "bytes", "database_size_bytes", "age_hours",
              "collection_docs", "doc_count"):
        if k in stats and stats[k] is not None:
            v = stats[k]
            if k == "bytes" and isinstance(v, int) and v > 1_000_000:
                v = f"{v/1e6:.1f}MB"
            elif k == "database_size_bytes" and isinstance(v, int):
                v = f"{v/1e9:.1f}GB"
            parts.append(f"{k}={v}")
    if "results" in stats and isinstance(stats["results"], dict):
        for k, v in list(stats["results"].items())[:4]:
            parts.append(f"{k}={v}")
    if "count" in stats:
        parts.append(f"count={stats['count']}")
    # repo_tree-style nested int counts (keys like docs/ssot)
    for k, v in stats.items():
        if (isinstance(v, int) and "/" in str(k)
                and len(parts) < 8):
            parts.append(f"{k}={v}")
    return ", ".join(parts[:8])


def render_md(doc):
    lines = [
        f"# Data census — {doc['generated']}",
        "",
        f"host: {doc['host']} · assets: {doc['asset_count']} · "
        f"ok: {doc['ok_count']} · error: {doc['error_count']} · "
        f"{doc['duration_s']}s",
        "",
        "| asset | domain | kind | status | stats |",
        "|---|---|---|---|---|",
    ]
    for a in doc["assets"]:
        st = a.get("stats") or {}
        err = a.get("error") or ""
        cell = fmt_stats(st) or (f"ERROR {err}" if err else "—")
        cell = cell.replace("|", "\\|")
        lines.append(
            f"| {a.get('id')} | {a.get('domain') or ''} | "
            f"{a.get('kind') or ''} | {a.get('status')} | {cell} |")
    lines += ["", "_Snapshot only — freshness contract lives in "
              "ssot.search-indexes.yml + search-index-audit._", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", default=str(
        repo_root() / "docs/ssot/infrastructure/ssot.data-catalog.yml"))
    ap.add_argument("--out", default=None,
                    help="output dir (default reports/data-catalog/<ts>)")
    ap.add_argument("--timeout", type=int, default=45)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--publish", action="store_true",
                    help="upsert the census.md to board-api /report "
                         "(slug data-estate-census)")
    args = ap.parse_args()

    import yaml
    cat = yaml.safe_load(open(args.catalog))
    assets = cat.get("assets") or []

    t0 = time.time()
    results = {}
    with ThreadPoolExecutor(max_workers=min(8, len(assets))) as ex:
        futs = {ex.submit(census_asset, a, args.timeout): a
                for a in assets}
        for fut in as_completed(futs):
            a = futs[fut]
            try:
                results[a["id"]] = fut.result()
            except Exception as e:
                results[a["id"]] = {"id": a.get("id"),
                                    "title": a.get("title"),
                                    "domain": a.get("domain"),
                                    "kind": a.get("kind"),
                                    "status": "error",
                                    "error": str(e)[:200]}

    ordered = [results[a["id"]] for a in assets if a.get("id") in results]
    ts = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H%M%SZ")
    doc = {
        "generated": datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="seconds"),
        "host": os.uname().nodename,
        "catalog": args.catalog,
        "duration_s": round(time.time() - t0, 1),
        "asset_count": len(ordered),
        "ok_count": sum(1 for a in ordered if a.get("status") == "ok"),
        "error_count": sum(1 for a in ordered
                           if a.get("status") == "error"),
        "assets": ordered,
    }

    out = Path(args.out) if args.out else (
        repo_root() / "reports/data-catalog" / ts)
    out.mkdir(parents=True, exist_ok=True)
    (out / "census.yml").write_text(
        yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    md = render_md(doc)
    (out / "census.md").write_text(md)

    if args.publish:
        payload = {
            "title": f"Data Estate Census — {doc['generated'][:10]}",
            "slug": "data-estate-census",
            "content_md": md,
            "meta": {"source": "data-census.py", "card": "OPS-1989",
                     "host": doc["host"],
                     "artifact": str(out / "census.yml")},
        }
        req = urllib.request.Request(
            f"{BOARD}/report", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                pub = json.loads(r.read())
            print(f"  published -> {pub.get('slug', 'data-estate-census')}")
        except Exception as e:
            print(f"  ! publish failed: {e}", file=sys.stderr)
            return 1

    if args.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
    else:
        print(f"census: {doc['ok_count']}/{doc['asset_count']} ok "
              f"({doc['error_count']} error) in {doc['duration_s']}s")
        print(f"  {out / 'census.yml'}")
        print(f"  {out / 'census.md'}")
        for a in ordered:
            if a.get("status") != "ok":
                print(f"  ! {a.get('id')}: {a.get('error') or a.get('status')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
