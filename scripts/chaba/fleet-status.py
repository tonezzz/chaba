#!/usr/bin/env python3
"""fleet-status.py — fleet health rollup for chaba memory (L0 section).

Renders ~/.local/share/chaba/fleet-status.md — one bounded, worst-first
'## Fleet status' snapshot consumed by the devin profile's fleet-status
section (docs/ssot/chaba/ssot.chaba.memory.yml via render-memory.py,
kind: rolling-log). Card chaba-memory-fleet-status-section (MEM-2011):
without this, every session starts blind to open drift / dead lanes /
failing audits and must know to query.

Sources are latest-known-good STATE FILES — never live probes:

  * job-health-sweep   ~/.local/state/job-health-sweep.json
                       (hosts con01 idc02 idc03 mn01 tony_dell — the
                       ssot.jobs.yml dispatch:systemd sweep entries)
  * config-drift-audit ~/.local/state/config-drift-audit.json (tony-dell)
  * mcp-fleet          reports/mcp-fleet/{meta.yml,MCP-FLEET-REPORT.md}
                       under the idc03 exec checkout (mcp-fleet-report job)
  * nesttools-audit    newest reports/ansible-benchmark/nesttools-audit/
                       <ts>/summary.yml under the tony-dell exec checkout
                       (weekly nesttools-efficiency-audit playbook)

Runs on each memory-render host (tony_dell, tony_omen, idc03 — the
chaba-render-memory job set). Reads locally when the source lives on
this host, else fetches over tailnet ssh via scripts/lib/ssh_route.py
(direct route first, operator ssh config fallback). A missing or
unreachable source degrades to a one-line note — the snapshot still
renders. Exit 1 only when EVERY source group came back empty (the
producer itself is blind — job-health-sweep surfaces that) or the
output file cannot be written.

Usage:
  fleet-status.py              # collect + write ~/.local/share/chaba/fleet-status.md
  fleet-status.py --check      # print the snapshot, write nothing
  fleet-status.py --out PATH   # override output path
"""
from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
try:
    from lib.ssh_route import ssh_run
except ImportError:  # stale checkout mid-sync — plain ssh fallback
    def ssh_run(target, remote, *, opts=None, input=None,
                capture_output=True, text=False, timeout=60):
        remote = [remote] if isinstance(remote, str) else list(remote)
        return subprocess.run(
            ["ssh", *(opts or ["-o", "BatchMode=yes"]), target, *remote],
            input=input, capture_output=capture_output, text=text,
            timeout=timeout)

ICT = timezone(timedelta(hours=7))
OUT_DEFAULT = Path.home() / ".local/share/chaba/fleet-status.md"
# Canonical job-exec checkout on the source hosts (ssot.jobs.yml repo map).
EXEC = "~/CascadeProjects/chaba"

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
SSH_TIMEOUT = 25

JHS_HOSTS = ["con01", "idc02", "idc03", "mn01", "tony_dell"]  # state 'host' form
DRIFT_HOST = "tony_dell"
MCP_HOST = "idc03"
NEST_HOST = "tony_dell"

# per-source staleness budget (expected cadence + slack)
STALE_H = {"jobs": 6, "drift": 30, "mcp-fleet": 30, "nesttools": 24 * 9}

MAX_JOB_LINES = 5          # individual worst failing jobs shown
MAX_DRIFT_LINES = 5        # individual drift/error verdicts shown
MAX_FINDING_LINES = 3      # open mcp-fleet findings shown
MAX_CHARS = 2600           # producer-side cap; section soft budget is 2400


def this_host() -> str:
    """Local hostname in state-file form (underscores)."""
    return (socket.gethostname().split(".")[0].strip().lower()
            .replace("-", "_"))


def ssh_alias(host_key: str) -> str:
    return host_key.replace("_", "-")


def fetch(alias: str | None, remote_cmd: str) -> tuple[str, str]:
    """(text, err). alias None = read via local shell (still a subprocess
    so quoting stays identical to the remote path)."""
    if alias is None:
        try:
            p = subprocess.run(["/bin/bash", "-lc", remote_cmd],
                               capture_output=True, text=True,
                               timeout=SSH_TIMEOUT)
            return (p.stdout if p.returncode == 0 else "",
                    "" if p.returncode == 0 else
                    (p.stderr or "").strip()[:120] or f"rc={p.returncode}")
        except Exception as e:  # noqa: BLE001
            return "", f"{type(e).__name__}: {e}"
    try:
        r = ssh_run(alias, remote_cmd, opts=SSH_OPTS, timeout=SSH_TIMEOUT,
                    text=True)
    except Exception as e:  # noqa: BLE001 - unreachable is data, not crash
        return "", f"{type(e).__name__}: {e}"
    if r is None or r.returncode != 0:
        err = ((r.stderr or "") if r is not None else "")
        return "", (err.strip()[:120] or f"rc={getattr(r, 'returncode', '?')}")
    return r.stdout or "", ""


def read_source(host_key: str, remote_cmd: str):
    """Local read when host_key is this host, else ssh."""
    alias = None if this_host() == host_key else ssh_alias(host_key)
    return fetch(alias, remote_cmd)


# ------------------------------------------------------------- collectors

def collect_jhs() -> list[dict]:
    """Per-host job-health-sweep verdicts (rows carry 'err' when dark)."""
    rows = []
    for hk in JHS_HOSTS:
        text, err = read_source(
            hk, "cat ~/.local/state/job-health-sweep.json 2>/dev/null")
        if err or not text.strip():
            rows.append({"host": hk, "err": err or "no state file"})
            continue
        try:
            doc = json.loads(text)
        except Exception as e:  # noqa: BLE001
            rows.append({"host": hk, "err": f"bad json: {e}"})
            continue
        failing = []
        for key, v in (doc.get("jobs") or {}).items():
            if not isinstance(v, dict) or v.get("state") != "failing":
                continue
            failing.append({
                "id": key, "host": hk, "reasons": v.get("reasons") or [],
                "consec": int(v.get("consec") or 0),
                "attempts": int(v.get("attempts") or 0),
                "last_error": str(v.get("last_error") or "")[:80],
                "first_seen": str(v.get("first_seen") or "")[:10],
            })
        failing.sort(key=lambda f: (-f["consec"], -f["attempts"], f["id"]))
        rows.append({"host": hk, "doc": doc, "failing": failing,
                     "n_jobs": len(doc.get("jobs") or {})})
    return rows


def collect_drift():
    text, err = read_source(
        DRIFT_HOST, "cat ~/.local/state/config-drift-audit.json 2>/dev/null")
    if err or not text.strip():
        return {"err": err or "no state file"}
    try:
        doc = json.loads(text)
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad json: {e}"}
    bad = [v for v in (doc.get("verdicts") or [])
           if isinstance(v, dict) and v.get("status") in ("drift", "error")]
    unreachable = sum(1 for v in (doc.get("verdicts") or [])
                      if isinstance(v, dict)
                      and v.get("status") == "unreachable")
    return {"doc": doc, "bad": bad, "unreachable": unreachable}


def collect_mcp():
    base = f"{EXEC}/reports/mcp-fleet"
    meta_text, meta_err = read_source(MCP_HOST, f"cat {base}/meta.yml")
    if meta_err or not meta_text.strip():
        return {"err": meta_err or "no meta.yml"}
    try:
        meta = yaml.safe_load(meta_text) or {}
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad meta.yml: {e}"}
    # finding detail lines live only in the rendered report
    rep_text, _ = read_source(
        MCP_HOST,
        f"grep '^- `' {base}/MCP-FLEET-REPORT.md 2>/dev/null | head -15")
    findings = [l.strip() for l in (rep_text or "").splitlines()
                if l.strip().startswith("- `")]
    return {"meta": meta, "findings": findings}


def collect_nest():
    cmd = ("f=$(ls -t " + EXEC + "/reports/ansible-benchmark/"
           "nesttools-audit/*/summary.yml 2>/dev/null | head -1); "
           'if [ -n "$f" ]; then echo "FILE:$f"; cat "$f"; fi')
    text, err = read_source(NEST_HOST, cmd)
    if err:
        return {"err": err}
    if "FILE:" not in text:
        return {"missing": True}
    yml = text.split("FILE:", 1)[1].split("\n", 1)[-1]
    try:
        return {"doc": yaml.safe_load(yml) or {}}
    except Exception as e:  # noqa: BLE001
        return {"err": f"bad summary.yml: {e}"}


# --------------------------------------------------------------- render

def fmt_ts(raw: str) -> str:
    """'2026-12-07T11:23:05+07:00' / '2026-12-07 06:47' / '20261206T112310Z'
    -> '12-07 11:23' (ICT). '' when unparseable."""
    s = (raw or "").strip()
    if not s:
        return ""
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M",
                "%Y%m%dT%H%M%SZ"):
        try:
            dt = datetime.strptime(s[:25], fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ICT)
            return dt.astimezone(ICT).strftime("%m-%d %H:%M")
        except ValueError:
            continue
    return s[:16]


def age_h(ts_str: str) -> float | None:
    """Hours since an ISO/naive timestamp; None when unparseable."""
    s = (ts_str or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ICT)
    return (datetime.now(ICT) - dt.astimezone(ICT)).total_seconds() / 3600


def stale_mark(ts_str: str, kind: str) -> str:
    h = age_h(ts_str)
    if h is None:
        return ""
    return " (stale)" if h > STALE_H[kind] else ""


def render(jhs, drift, mcp, nest) -> str:
    now = datetime.now(ICT).strftime("%Y-%m-%d %H:%M")
    lines = [f"## Fleet status — {now} +07", ""]

    # ---- jobs (job-health-sweep) — worst-first individual failures
    live = [r for r in jhs if "failing" in r]
    dark = [r for r in jhs if "err" in r]
    n_fail = sum(len(r["failing"]) for r in live)
    if live:
        stamps = [fmt_ts((r["doc"] or {}).get("last_run", ""))
                  for r in live]
        stamps = [s for s in stamps if s]
        span = f"{min(stamps)}–{max(stamps)}" if stamps else "?"
        per_host = ", ".join(
            f"{r['host'].replace('_', '-')}:{len(r['failing'])}"
            for r in live if r["failing"])
        head = (f"- jobs: {n_fail} failing"
                + (f" ({per_host})" if per_host else " — all green")
                + f" — swept {span}")
        lines.append(head)
        worst = sorted((f for r in live for f in r["failing"]),
                       key=lambda f: (-f["consec"], -f["attempts"],
                                      f["id"]))[:MAX_JOB_LINES]
        for f in worst:
            reasons = ",".join(r.split(":", 1)[0] for r in f["reasons"])
            tail = f" '{f['last_error']}'" if f["last_error"] else ""
            lines.append(
                f"  - {f['id']}@{f['host'].replace('_', '-')} "
                f"[{reasons}] consec={f['consec']}{tail}")
        rest = n_fail - len(worst)
        if rest > 0:
            lines.append(f"  - …+{rest} more failing "
                         f"(cards job-auto-health-<host>)")
        elif n_fail:
            lines.append("  (cards job-auto-health-<host>)")
    else:
        lines.append("- jobs: no sweep data")
    for r in dark:
        lines.append(f"  - jhs {r['host']}: unreachable "
                     f"({r['err'] or 'no data'})")

    # ---- config-drift-audit
    if "err" in drift:
        lines.append(f"- drift-audit: unreachable ({drift['err']})")
    else:
        doc = drift["doc"] or {}
        ts = fmt_ts(str(doc.get("last_run", "")))
        bad = drift["bad"]
        if not bad:
            lines.append(f"- drift-audit: clean ({ts})"
                         + stale_mark(str(doc.get("last_run", "")), "drift"))
        else:
            lines.append(f"- drift-audit: {len(bad)} drifted/error "
                         f"({ts}) — card config-drift-audit")
            for v in bad[:MAX_DRIFT_LINES]:
                det = str(v.get("detail") or "")[:70]
                lines.append(f"  - {v.get('playbook')}@{v.get('host')} "
                             f"{v.get('status')}: {det}")
            if len(bad) > MAX_DRIFT_LINES:
                lines.append(f"  - …+{len(bad) - MAX_DRIFT_LINES} more")
            if drift.get("unreachable"):
                lines.append(f"  ({drift['unreachable']} audit(s) "
                             f"unreachable — portable hosts asleep?)")

    # ---- mcp-fleet
    if "err" in mcp:
        lines.append(f"- mcp-fleet: unreachable ({mcp['err']})")
    else:
        meta = mcp["meta"] or {}
        extra = meta.get("extra") or {}
        ts = fmt_ts(str(meta.get("generated_at", "")))
        status = meta.get("status") or "?"
        tri = extra.get("triage_counts") or {}
        open_n = int(tri.get("open") or 0)
        lanes = extra.get("lanes") or {}
        lane_bits = ", ".join(
            f"{k} {v.get('coverage_pct')}%"
            for k, v in lanes.items()
            if isinstance(v, dict) and v.get("coverage_pct") is not None)
        head = (f"- mcp-fleet: {status} — {open_n} open finding(s)"
                + (f"; lanes {lane_bits}" if lane_bits else "")
                + f" ({ts})"
                + stale_mark(str(meta.get("generated_at", "")), "mcp-fleet"))
        lines.append(head)
        shown = 0
        for fl in mcp.get("findings") or []:
            if "**open**" not in fl and "**carded**" not in fl:
                continue  # suppressed/info-only findings stay out of L0
            lines.append("  " + (fl if len(fl) <= 110
                                 else fl[:107].rstrip() + "…"))
            shown += 1
            if shown >= MAX_FINDING_LINES:
                break
        if not shown and open_n:
            lines.append(f"  ({open_n} open — see "
                         f"reports/mcp-fleet/MCP-FLEET-REPORT.md)")

    # ---- nesttools-audit (weekly, tony-dell controller)
    if "err" in nest:
        lines.append(f"- nesttools-audit: unreachable ({nest['err']})")
    elif nest.get("missing"):
        lines.append("- nesttools-audit: no summary yet (weekly Sun 06:00 "
                     "on tony_dell)")
    else:
        doc = nest.get("doc") or {}
        ts = fmt_ts(str(doc.get("run_ts", "")))
        un = doc.get("unreachable_hosts") or []
        er = doc.get("error_hosts") or []
        probed = len(doc.get("probed") or [])
        if un or er:
            lines.append(f"- nesttools-audit: {ts} — {probed} probed, "
                         f"unreachable={','.join(un) or '-'}, "
                         f"errors={','.join(er) or '-'}")
        else:
            lines.append(f"- nesttools-audit: {ts} — {probed} probed, "
                         "all reachable")

    text = "\n".join(lines).rstrip() + "\n"
    if len(text) > MAX_CHARS:
        text = text[: MAX_CHARS - 60].rstrip() \
            + "\n…(truncated — full detail in source cards/reports)\n"
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--check", action="store_true",
                    help="print snapshot, write nothing")
    args = ap.parse_args()

    jhs = collect_jhs()
    drift = collect_drift()
    mcp = collect_mcp()
    nest = collect_nest()

    # "got" = at least one source group returned real payload data;
    # zero means the producer itself is blind (exit 1 -> job-health-sweep).
    got = (sum(1 for r in jhs if "failing" in r)
           + (0 if "err" in drift else 1)
           + (0 if "err" in mcp else 1)
           + (1 if isinstance(nest, dict) and "doc" in nest else 0))
    text = render(jhs, drift, mcp, nest)

    if args.check:
        sys.stdout.write(text)
    else:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(f"fleet-status: wrote {args.out} ({len(text)} chars, "
              f"{got} source groups)")
    return 0 if got else 1


if __name__ == "__main__":
    sys.exit(main())
