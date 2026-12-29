#!/usr/bin/env python3
"""net-bench-report.py — aggregate net-cable-bench host JSONs into a
run summary (summary.json + SUMMARY.md) inside an artifact dir.

Used by ansible/playbooks/network-speed-bench.yml (controller-side,
delegate_to localhost) but also runnable standalone:

  net-bench-report.py --dir reports/ansible-benchmark/network-speed/<ts>
  net-bench-report.py --dir <dir> --mode wan --title "post-swap bench"

Reads every *.json in --dir that parses as a bench result (skips
summary.json itself), computes per-host verdict rollups and fleet
min/median throughput, writes summary.json + SUMMARY.md, prints a one-line
rollup to stdout.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

SEV = {"PASS": 0, "WARN": 1, "FAIL": 2}


def load_results(directory: str) -> list:
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json") or name == "summary.json":
            continue
        path = os.path.join(directory, name)
        try:
            with open(path) as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict) and doc.get("tool", "").startswith(
                "net-cable-bench"):
            doc["_host"] = name[:-5]
            out.append(doc)
    return out


def host_row(res: dict) -> dict:
    l1 = res.get("l1") or {}
    rt = res.get("routes") or {}
    wan = res.get("wan") or {}
    png = res.get("ping") or {}
    gw = png.get("gateway") or {}
    peer = png.get("peer") or {}
    failed = [c["name"] for c in (res.get("checks") or [])
              if c.get("verdict") == "FAIL"]
    warned = [c["name"] for c in (res.get("checks") or [])
              if c.get("verdict") == "WARN"]
    return {
        "host": res.get("_host"),
        "target": res.get("target"),
        "iface": (res.get("iface") or {}).get("wired"),
        "wifi": (res.get("iface") or {}).get("wifi") or [],
        "speed_mbps": l1.get("speed_mbps"),
        "flaps": l1.get("flaps"),
        "wired_wins_v4": rt.get("wired_wins_v4"),
        "wired_wins_v6": rt.get("wired_wins_v6"),
        "gw_rtt_avg": gw.get("rtt_avg"),
        "peer_rtt_avg": peer.get("rtt_avg"),
        "dl_avg": wan.get("dl_avg"),
        "ul_avg": wan.get("ul_avg"),
        "verdict": res.get("verdict", "FAIL" if res.get("error") else "?"),
        "fail_checks": failed,
        "warn_checks": warned,
        "error": res.get("error"),
    }


def median(vals):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2


def build_summary(results: list, mode: str, title: str) -> dict:
    rows = [host_row(r) for r in results]
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    dls = [r["dl_avg"] for r in rows if r["dl_avg"] is not None]
    uls = [r["ul_avg"] for r in rows if r["ul_avg"] is not None]
    return {
        "tool": "net-bench-report/1.0",
        "at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "title": title,
        "hosts_total": len(rows),
        "hosts_pass": counts.get("PASS", 0),
        "hosts_warn": counts.get("WARN", 0),
        "hosts_fail": counts.get("FAIL", 0),
        "wan_dl_median": round(median(dls), 1) if dls else None,
        "wan_ul_median": round(median(uls), 1) if uls else None,
        "hosts": rows,
    }


def render_md(summary: dict) -> str:
    L = []
    a = L.append
    a("# network-speed-bench — %s" % (summary.get("title") or "run"))
    a("")
    a("- mode: `%s`  at: %s" % (summary.get("mode"), summary.get("at")))
    a("- hosts: %d — PASS %d / WARN %d / FAIL %d"
      % (summary["hosts_total"], summary["hosts_pass"],
         summary["hosts_warn"], summary["hosts_fail"]))
    if summary.get("wan_dl_median") is not None:
        a("- WAN median: DL %.1f Mb/s / UL %.1f Mb/s"
          % (summary["wan_dl_median"], summary["wan_ul_median"]))
    a("")
    a("| host | iface | speed | v4 | v6 | gw rtt | DL | verdict | flags |")
    a("|---|---|---|---|---|---|---|---|---|")
    for r in summary["hosts"]:
        flags = ",".join((r["fail_checks"] + r["warn_checks"])[:4]) or "-"
        a("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["host"], r["iface"] or "-",
            r["speed_mbps"] if r["speed_mbps"] is not None else "-",
            r["wired_wins_v4"], r["wired_wins_v6"],
            ("%.1f" % r["gw_rtt_avg"]) if r["gw_rtt_avg"] is not None
            else "-",
            ("%.0f" % r["dl_avg"]) if r["dl_avg"] is not None else "-",
            r["verdict"], flags))
    a("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True,
                    help="artifact dir containing per-host *.json results")
    ap.add_argument("--mode", default="lan")
    ap.add_argument("--title", default="")
    a = ap.parse_args()

    results = load_results(a.dir)
    if not results:
        sys.stderr.write("net-bench-report: no bench JSONs in %s\n" % a.dir)
        return 1
    summary = build_summary(results, a.mode, a.title or
                            os.path.basename(os.path.normpath(a.dir)))
    with open(os.path.join(a.dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, sort_keys=True)
        f.write("\n")
    with open(os.path.join(a.dir, "SUMMARY.md"), "w") as f:
        f.write(render_md(summary))
    print("net-bench-report: %d host(s) — PASS %d / WARN %d / FAIL %d "
          "-> %s" % (summary["hosts_total"], summary["hosts_pass"],
                     summary["hosts_warn"], summary["hosts_fail"], a.dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
