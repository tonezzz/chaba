#!/usr/bin/env python3
"""parity-delta.py — scorecard delta -> deduped board-api findings.

Consumer for the weekly nesttools-parity-scorecard job (card
nesttools-scorecard-delta-findings). Loads the current and previous
reports/nesttools-parity/<date>.json artifacts and emits a deduped
board-api /inbox note ONLY when the finding set changes — the same
signature-state pattern as scripts/ops/podman-census-audit.py and
socket-census-audit.py.

Findings are week-over-week transitions vs the previous report:

  coverage_drop   lane coverage_pct fell >= --drop-pp (default 5)
  parity_regress  fixture lane result pass -> fail
  parity_new_fail fixture lane result no_surface/declared -> fail
                  (a probe that newly runs and fails — e.g. BEN-1923
                  conformance fixtures landing)
  policy_bypass   NEW bypass verdict — status/verdict containing
                  'bypass' or a lane result flagged policy_bypass.
                  severity=critical. Contract for BEN-1923: emit a
                  distinct bypass verdict (not plain 'fail') so ungated
                  mutations page as critical, not as a routine regression.
  policy_drift    NEW 'drift' verdict (declared-vs-live policy mismatch)
  lane_dark       lane transitions into dark: probe_failed, or zero
                  matched with declared rows — inbox-level
  all_lanes_dark  every lane with declared rows dark at once —
                  severity=critical (supersedes per-lane lane_dark)

severity=critical findings additionally auto-file a kanban card via
board-api /card with a deterministic id; a later run finds the card and
comments (or reopens it from done) instead of duplicating. Everything
else stays inbox-level.

Dedupe: signature = sha256 over the canonical finding identities
(kind/severity/lane/fixture + rounded coverage bucket), persisted in
the state file. An identical second run produces the same signature ->
no inbox, no card. Producer boundary: this consumer reads scorecard
artifacts only — it never writes triage state (finding_triage stays
human-owned, cf. scripts/mcp-inventory.py), card workflow fields it did
not create, or fixture results.

Usage:
  parity-delta.py [--date YYYY-MM-DD] [--reports-dir DIR]
                  [--state PATH] [--drop-pp N] [--dry-run] [--no-card]
                  [--json]

Env: BOARD_API (default https://idc03.taila0626a.ts.net:10000),
     PARITY_DELTA_STATE (default ~/var/chaba/nesttools-parity-delta.json)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT_DIR = REPO / "reports" / "nesttools-parity"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE = Path(os.environ.get(
    "PARITY_DELTA_STATE",
    str(Path.home() / "var/chaba/nesttools-parity-delta.json")))

COVERAGE_DROP_PP = 5.0
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")

SEV_RANK = {"critical": 0, "warning": 1}


# ---------------------------------------------------------------- helpers

def http_json(method: str, url: str, body: dict | None = None,
              timeout: int = 30) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"http": r.status, "ok": 200 <= r.status < 300,
                    "body": json.loads(r.read() or b"{}")}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return {"http": e.code, "ok": False, "body": payload}
    except Exception as exc:
        return {"http": 0, "ok": False, "body": {}, "error": str(exc)}


def load_report(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except Exception as exc:
        print(f"[!] unreadable report {path}: {exc}", file=sys.stderr)
        return None


def find_previous(out_dir: Path, date: str) -> Path | None:
    """Newest <date>.json strictly before `date`."""
    best_name, best_path = None, None
    for p in out_dir.glob("*.json"):
        m = DATE_RE.match(p.name)
        if not m or m.group(1) >= date:
            continue
        if best_name is None or m.group(1) > best_name:
            best_name, best_path = m.group(1), p
    return best_path


def _slug(text: str, maxlen: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:maxlen].strip("-") or "x"


# ---------------------------------------------------------------- findings

def _is_bypass(status, result: dict) -> bool:
    if "bypass" in str(status or "").lower():
        return True
    r = result or {}
    if r.get("policy_bypass"):
        return True
    return "bypass" in str(r.get("verdict") or "").lower()


def _is_drift(status, result: dict) -> bool:
    if "drift" in str(status or "").lower():
        return True
    return str((result or {}).get("verdict") or "").lower() == "drift"


def _lane_dark(cov: dict) -> bool:
    """Fully dark = probe failed, or probe ok but zero declared rows
    matched live (declared>0 guards lanes with no declared surface)."""
    if not isinstance(cov, dict):
        return False
    if cov.get("lane_status") == "probe_failed":
        return True
    return (cov.get("declared") or 0) > 0 and (cov.get("matched") or 0) == 0


def _fixture_map(doc: dict) -> dict[tuple[str, str], dict]:
    """(fixture_id, lane) -> lane result {status, detail, ...}."""
    out = {}
    for fx in (doc.get("parity") or {}).get("fixtures") or []:
        fid = fx.get("id")
        for lane, res in (fx.get("lanes") or {}).items():
            out[(fid, lane)] = res or {}
    return out


def compute_findings(prev: dict, cur: dict,
                     drop_pp: float = COVERAGE_DROP_PP) -> list[dict]:
    """Meaningful week-over-week transitions. Each finding:
    {kind, severity, lane?, fixture?, from?, to?, detail, bucket?}."""
    findings: list[dict] = []

    prev_cov = (prev.get("coverage") or {})
    cur_cov = (cur.get("coverage") or {})

    # --- all-lanes-dark is evaluated first: it supersedes per-lane dark.
    # Guarded against --lanes subset reports: the current lane set must
    # cover the previous report's (a partial probe can't prove "all"
    # dark), and at least two declared lanes must exist — one dark lane
    # is never fleet-wide darkness.
    cur_lanes = {l: c for l, c in cur_cov.items() if isinstance(c, dict)}
    declared_lanes = {l for l, c in cur_lanes.items()
                      if (c.get("declared") or 0) > 0}
    dark_lanes = {l for l in declared_lanes if _lane_dark(cur_lanes[l])}
    full_cover = set(cur_lanes) >= set(prev_cov.keys())
    all_dark = (full_cover and len(declared_lanes) >= 2
                and dark_lanes == declared_lanes)

    for lane, ccov in cur_lanes.items():
        pcov = prev_cov.get(lane)
        if not isinstance(pcov, dict):
            pcov = {}
        cur_pct = ccov.get("coverage_pct")
        prev_pct = pcov.get("coverage_pct")
        # coverage drop
        if (isinstance(cur_pct, (int, float))
                and isinstance(prev_pct, (int, float))
                and prev_pct - cur_pct >= drop_pp):
            findings.append({
                "kind": "coverage_drop", "severity": "warning",
                "lane": lane, "from": prev_pct, "to": cur_pct,
                "detail": (f"coverage {prev_pct}% -> {cur_pct}% "
                           f"(-{round(prev_pct - cur_pct, 1)}pp)"),
                "bucket": int(round(cur_pct)),
            })
        # lane going dark (transition only — persistent dark was paged
        # on the week it started)
        if lane in declared_lanes and not all_dark \
                and _lane_dark(ccov) and not _lane_dark(pcov):
            findings.append({
                "kind": "lane_dark", "severity": "warning",
                "lane": lane,
                "from": pcov.get("lane_status") or "?",
                "to": ccov.get("lane_status") or "dark",
                "detail": (f"lane dark: live_status="
                           f"{ccov.get('live_status', '?')}, "
                           f"matched={ccov.get('matched')}/"
                           f"{ccov.get('declared')} declared"),
            })

    if all_dark:
        findings.append({
            "kind": "all_lanes_dark", "severity": "critical",
            "detail": (f"ALL {len(dark_lanes)} declared lanes dark: "
                       + ", ".join(sorted(dark_lanes))),
        })

    # --- parity fixture transitions
    prev_fx = _fixture_map(prev)
    cur_fx = _fixture_map(cur)
    for key, cres in cur_fx.items():
        fid, lane = key
        pres = prev_fx.get(key)
        # a fixture/lane absent last week has no baseline — only a
        # bypass/drift verdict is reportable (it is new by definition)
        pstatus = (pres or {}).get("status")
        cstatus = cres.get("status")
        if _is_bypass(cstatus, cres) and not _is_bypass(pstatus, pres or {}):
            findings.append({
                "kind": "policy_bypass", "severity": "critical",
                "fixture": fid, "lane": lane,
                "from": pstatus or "absent", "to": cstatus,
                "detail": (f"POLICY BYPASS {fid} on {lane}: "
                           f"{str(cres.get('detail') or '')[:160]}"),
            })
        elif _is_drift(cstatus, cres) \
                and not _is_drift(pstatus, pres or {}):
            findings.append({
                "kind": "policy_drift", "severity": "warning",
                "fixture": fid, "lane": lane,
                "from": pstatus or "absent", "to": cstatus,
                "detail": (f"policy drift {fid} on {lane}: "
                           f"{str(cres.get('detail') or '')[:160]}"),
            })
        elif pstatus == "pass" and cstatus == "fail":
            findings.append({
                "kind": "parity_regress", "severity": "warning",
                "fixture": fid, "lane": lane, "from": "pass", "to": "fail",
                "detail": (f"{fid} on {lane} pass->fail: "
                           f"{str(cres.get('detail') or '')[:160]}"),
            })
        elif pstatus in ("no_surface", "declared") and cstatus == "fail":
            findings.append({
                "kind": "parity_new_fail", "severity": "warning",
                "fixture": fid, "lane": lane,
                "from": pstatus or "absent", "to": "fail",
                "detail": (f"{fid} on {lane} {pstatus}->fail: "
                           f"{str(cres.get('detail') or '')[:160]}"),
            })
    return findings


def _sig_item(f: dict) -> dict:
    """Canonical identity for dedupe — volatile detail text excluded;
    coverage keeps a rounded bucket so successive >=5pp drops re-page
    while sub-point jitter dedupes."""
    item = {"kind": f["kind"], "severity": f["severity"]}
    for k in ("lane", "fixture"):
        if f.get(k):
            item[k] = f[k]
    if f.get("bucket") is not None:
        item["bucket"] = f["bucket"]
    return item


def signature(findings: list[dict]) -> str:
    slim = sorted((_sig_item(f) for f in findings),
                  key=lambda d: json.dumps(d, sort_keys=True))
    return hashlib.sha256(
        json.dumps(slim, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- output

def _fmt_pct(v) -> str:
    return f"{v}%" if isinstance(v, (int, float)) else "?"


def note_text(cur_date: str, prev_date: str, cur: dict, prev: dict,
              findings: list[dict]) -> str:
    lines = [f"nesttools-parity delta {cur_date} vs {prev_date} — "
             f"{len(findings)} finding(s)"]
    # compact per-lane coverage deltas (the 'changed rows')
    prev_cov = (prev.get("coverage") or {})
    cov_bits = []
    for lane, cc in (cur.get("coverage") or {}).items():
        pc = prev_cov.get(lane) or {}
        cp, pp = cc.get("coverage_pct"), pc.get("coverage_pct")
        if isinstance(cp, (int, float)) and isinstance(pp, (int, float)) \
                and abs(cp - pp) >= 0.5:
            cov_bits.append(f"{lane} {pp}%->{cp}%")
        elif cc.get("lane_status") != pc.get("lane_status"):
            cov_bits.append(f"{lane} probe:{pc.get('lane_status','?')}"
                            f"->{cc.get('lane_status','?')}")
    if cov_bits:
        lines.append("coverage: " + " | ".join(cov_bits[:8]))
    # parity lane-total deltas
    pt_cur = (cur.get("parity") or {}).get("lane_totals") or {}
    pt_prev = (prev.get("parity") or {}).get("lane_totals") or {}
    tot_bits = []
    for lane in sorted(set(pt_cur) | set(pt_prev)):
        c, p = pt_cur.get(lane) or {}, pt_prev.get(lane) or {}
        if (c.get("pass"), c.get("fail")) != (p.get("pass"), p.get("fail")):
            tot_bits.append(f"{lane} p{p.get('pass', 0)}->"
                            f"{c.get('pass', 0)} f{p.get('fail', 0)}->"
                            f"{c.get('fail', 0)}")
    if tot_bits:
        lines.append("parity: " + " | ".join(tot_bits[:8])
                     + " (pass/fail)")
    ordered = sorted(findings, key=lambda f: (
        SEV_RANK.get(f["severity"], 9),
        -(abs((f.get("to") or 0) - (f.get("from") or 0))
          if isinstance(f.get("to"), (int, float))
          and isinstance(f.get("from"), (int, float)) else 0)))
    for i, f in enumerate(ordered[:3], 1):
        target = f.get("lane") or f.get("fixture") or "fleet"
        lines.append(f"{i}. [{f['severity']}] {f['kind']} "
                     f"{target}: {f['detail'][:200]}")
    if len(ordered) > 3:
        lines.append(f"… +{len(ordered) - 3} more — see "
                     f"reports/nesttools-parity/{cur_date}.{{json,md}} "
                     "and Reports:NestTools-Parity")
    return "\n".join(lines)[:3900]


def post_inbox(text: str, priority: str) -> bool:
    body = {"text": text, "label": "nesttools-parity-delta",
            "priority": priority,
            "tags": ["nesttools", "parity", "scorecard", "observability"],
            "owner": "tony", "session": "nesttools-parity-scorecard"}
    res = http_json("POST", f"{BOARD_API}/inbox", body, timeout=30)
    if res.get("ok"):
        # stderr keeps --json stdout machine-clean
        print(f"[+] inbox note posted (http {res.get('http')})",
              file=sys.stderr)
        return True
    print(f"[!] inbox post failed: http={res.get('http')} "
          f"{res.get('error') or res.get('body')}", file=sys.stderr)
    return False


# ---------------------------------------------------------------- auto-card

def _card_id(f: dict) -> str:
    if f["kind"] == "all_lanes_dark":
        return "nesttools-parity-all-lanes-dark"
    if f["kind"] == "policy_bypass":
        return ("nesttools-parity-bypass-"
                + _slug(f.get("fixture") or "fx") + "-"
                + _slug(f.get("lane") or "lane"))[:72]
    return ""


def _card_body(f: dict, cur_date: str, prev_date: str) -> dict:
    crit = f["severity"] == "critical"
    title = ("NestTools parity: POLICY BYPASS "
             f"{f.get('fixture')} on {f.get('lane')}"
             if f["kind"] == "policy_bypass" else
             "NestTools parity: ALL lanes dark")
    return {
        "id": _card_id(f),
        "title": title[:120],
        "column": "backlog",
        "priority": "high" if crit else "medium",
        "tags": ["nesttools", "parity", "scorecard"]
                + (["security"] if f["kind"] == "policy_bypass" else []),
        "brief": ("Auto-filed by scripts/nesttools/parity-delta.py from "
                  f"the {cur_date} scorecard (vs {prev_date}). "
                  f"{f['detail']}. Evidence: reports/nesttools-parity/"
                  f"{cur_date}.{{json,md}} on the job host + "
                  "Reports:NestTools-Parity wiki page. Investigate the "
                  "lane/fixture, reconcile registry or gate; close when "
                  "the next scorecard is clean."),
        "note": f"delta finding {f['kind']} sev={f['severity']}",
        "text": "auto-card from parity-delta",
        "from": "chaba",
    }


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error'."""
    res = http_json("GET", f"{BOARD_API}/card/{card_id}", timeout=20)
    if res.get("http") == 404:
        return "missing"
    card = (res.get("body") or {}).get("card") or {}
    if res.get("ok") and card:
        return "done" if card.get("column") == "done" else "open"
    return "error"


def post_card_action(path: str, body: dict) -> tuple[bool, str]:
    res = http_json("POST", f"{BOARD_API}{path}", body, timeout=30)
    ok = bool(res.get("ok")) or res.get("http") == 200
    msg = str((res.get("body") or {}).get("message")
              or res.get("error") or res.get("http"))
    return ok, msg


def ensure_critical_card(f: dict, cur_date: str, prev_date: str) -> str:
    """Create-or-update the auto card for one critical finding.
    Returns a short status string for the run log."""
    cid = _card_id(f)
    if not cid:
        return "no-card-id"
    state = card_state(cid)
    if state == "missing":
        ok, msg = post_card_action("/card", _card_body(f, cur_date,
                                                       prev_date))
        if ok:
            return f"carded {cid}"
        if "exists" not in msg:
            return f"card-failed {cid}: {msg}"
        # raced — the card appeared between GET and POST; comment below
        state = card_state(cid)
    text = (f"[parity-delta] still failing — scorecard {cur_date} "
            f"(vs {prev_date}): {f['detail'][:300]}")
    if state == "done":
        ok, msg = post_card_action(
            "/action", {"id": cid, "do": "move", "column": "backlog",
                        "from": "chaba", "reason": "parity-delta recurrence"})
        if ok:
            post_card_action("/comment", {"id": cid, "from": "chaba",
                                          "text": text[:500]})
            return f"reopened+commented {cid}"
        return f"reopen-failed {cid}: {msg}"
    if state == "open" or state == "error":
        ok, msg = post_card_action("/comment", {"id": cid, "from": "chaba",
                                                "text": text[:500]})
        return (f"commented {cid}" if ok
                else f"comment-failed {cid}: {msg}")
    return f"unknown-state {cid}: {state}"


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--reports-dir", default=str(OUT_DIR))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--drop-pp", type=float, default=COVERAGE_DROP_PP)
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print; no posts, no state write")
    ap.add_argument("--no-card", action="store_true",
                    help="skip auto-card even for critical findings")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.reports_dir)
    cur_path = out_dir / f"{args.date}.json"
    if not cur_path.exists():
        print(f"[!] no scorecard at {cur_path} — run "
              "parity-scorecard.py first", file=sys.stderr)
        return 1
    cur = load_report(cur_path)
    if cur is None:
        return 1

    prev_path = find_previous(out_dir, args.date)
    if prev_path is None:
        print(f"[*] no previous report before {args.date} — "
              "baseline run, nothing to delta")
        return 0
    prev_name = DATE_RE.match(prev_path.name).group(1)
    prev = load_report(prev_path)
    if prev is None:
        return 1

    findings = compute_findings(prev, cur, args.drop_pp)
    sig = signature(findings)
    critical = [f for f in findings if f["severity"] == "critical"]

    state_path = Path(args.state)
    prev_state = {}
    if state_path.exists():
        try:
            prev_state = json.loads(state_path.read_text())
        except Exception:
            prev_state = {}
    dup = prev_state.get("sig") == sig and bool(findings)

    result = {
        "date": args.date, "prev_date": prev_name,
        "findings": len(findings), "critical": len(critical),
        "signature": sig, "deduped": dup,
        "posted": False, "carded": [],
        "findings_detail": findings,
    }

    if not args.json:
        print(f"[*] delta {args.date} vs {prev_name}: "
              f"{len(findings)} finding(s), {len(critical)} critical, "
              f"sig={sig}"
              + (" (dup — suppressed)" if dup else ""))
        for f in findings:
            print(f"    [{f['severity']}] {f['kind']} "
                  f"{f.get('lane') or f.get('fixture') or ''}: "
                  f"{f['detail'][:140]}")

    if args.dry_run:
        result["dry_run"] = True
        return 0

    # persist evaluation artifact next to the scorecard (local, gitignored)
    try:
        (out_dir / f"{args.date}.delta.json").write_text(json.dumps(
            {"date": args.date, "prev_date": prev_name,
             "generated_at": datetime.now(timezone.utc).isoformat(
                 timespec="seconds"),
             "signature": sig, "findings": findings},
            indent=2, default=str))
    except OSError as exc:
        print(f"[!] delta artifact write failed: {exc}", file=sys.stderr)

    if findings and not dup:
        priority = "high" if critical else "medium"
        result["posted"] = post_inbox(
            note_text(args.date, prev_name, cur, prev, findings),
            priority)
        # auto-card criticals only on a changed finding set — a dup run
        # must not re-comment the same open card
        if critical and not args.no_card:
            for f in critical:
                result["carded"].append(
                    ensure_critical_card(f, args.date, prev_name))
                if not args.json:
                    print(f"    card: {result['carded'][-1]}")

    # always record the signature — empty findings still advance state so
    # a resolved-then-recurring regression re-pages correctly
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "sig": sig, "at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "scorecard_date": args.date, "prev_date": prev_name,
            "findings": len(findings),
            "critical": len(critical),
            "posted": result["posted"],
            "carded": result["carded"],
        }, indent=1))
        tmp.replace(state_path)
    except OSError as exc:
        print(f"[!] state write failed: {exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
