#!/usr/bin/env python3
"""trl_sweep.py — TRL weekly sweep (card trl-sweep-job, OPS-2599;
spec docs/ssot/trading-lifecycle.yml `automation.sweep`).

Reads the board via board-api /cards, reads stage artifacts from the
repo checkout (docs/reports/trading-lifecycle/<card-id>/stage-<n>.json),
maps every in-scope card to its TRL stage, verifies the frontier
artifact's exit gate, auto-files next-stage dispatch cards on pass
(deduped by trl_stage.next's deterministic ids), flags stalls older
than --stall-days, detects inter-artifact gaps on retrofit cards,
regenerates the stage-map/scoreboard feed, and posts ONE digest
comment to the program card.

TRIPWIRE (card comms 2026-12-15): if runtime exceeds 30min OR the
stall digest flags >50% of mapped cards as stalled, stages 1-5
collapse into a single 'eval' stage in the map and a decision card
(trl-stage-collapse-eval) is filed — the process must not become the
bureaucracy it was designed to prevent. Once filed, the collapse card
keeps the map collapsed until a human resolves it.

Usage:
  python3 scripts/trading/trl_sweep.py                 # dry-run (default)
  python3 scripts/trading/trl_sweep.py --apply         # POST /card + /comment + write reports
  python3 scripts/trading/trl_sweep.py --api http://127.0.0.1:8787 --today 2026-12-19

Env: BOARD_API (default http://127.0.0.1:8787, tailnet fallback).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trl_stage  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_API = "http://127.0.0.1:8787"
TAILNET_API = "https://idc03.taila0626a.ts.net:10000"
API = os.environ.get("BOARD_API", LOOPBACK_API).rstrip("/")

CARD_FIELDS = "id,title,column,program,tags,updated"
SCOPE_RE = re.compile(r"^(trading-|edge-exhaust-|signal-geom-|vi-|trl-)")
PROGRAM_CARD = "trading-lifecycle-program"
COLLAPSE_CARD = "trl-stage-collapse-eval"
MAX_RUNTIME_S = 30 * 60
STALL_RATIO_TRIP = 0.5
# stage ids 1..5 (screen..stress) collapse to 'eval' on tripwire
COLLAPSE_STAGES = set(range(1, 6))
# non-strategy work inside the id prefixes — program machinery,
# tooling, monitors, data plumbing. These are lifecycle *support*, not
# strategy candidates, so they never enter the mapped/stall math.
INFRA_RE = re.compile(
    r"(program|tooling|monitor|scoreboard|sweep|schema|registry|digest|"
    r"lifecycle|gym|weaviate|freshness|session-intraday|surrogate|"
    r"data-quality|data-feed|corporate-action|total-return|pit-universe|"
    r"cost-model|verdicts|adapter|extension|reweight|recalibrate|"
    r"scorer|semantics|coverage|edgar|assess|watchlist|forensic|"
    r"mid-cap|quant|rank-pilot|calibration|wave2|replay|backtest|"
    r"paper-|bench|build|design|audit|expansion|value-investor)",
    re.I)


# ------------------------------------------------------------------ board

def _http(method: str, path: str, payload: dict | None,
          api: str = API, timeout: int = 60) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        api + path, data=body, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or "{}")


def board_call(method: str, path: str, payload: dict | None = None) -> dict:
    """board-api call; loopback first, tailnet fallback (board-cli
    parity — a stale loopback shadow must not wedge the sweep)."""
    try:
        return _http(method, path, payload, API)
    except Exception:
        if API != LOOPBACK_API:
            raise
        return _http(method, path, payload, TAILNET_API)


def fetch_cards(limit: int = 5000) -> list[dict]:
    """All cards matching CARD_FIELDS, paginating /cards (cap 1000/page)
    until the filtered set is exhausted. A single page silently drops
    cards once the board passes CARDS_MAX_LIMIT — observed 2026-12-22:
    exactly 1000 returned and in-scope awaiting-entry cards sat beyond
    the window (trl-scoreboard intake read 0 vs the real backlog)."""
    out: list[dict] = []
    offset = 0
    while len(out) < limit:
        resp = board_call("GET", f"/cards?fields={CARD_FIELDS}"
                                f"&limit=1000&offset={offset}")
        if isinstance(resp, list):      # legacy full-dump payload
            return resp
        cards = resp.get("cards") or []
        out.extend(cards)
        if not resp.get("truncated") or not cards:
            break
        total = resp.get("total")
        if total is not None and len(out) >= total:
            break
        offset += len(cards)
    return out


def post_comment(card_id: str, text: str, frm: str = "chaba") -> dict:
    return board_call("POST", "/comment",
                      {"id": card_id, "from": frm, "text": text})


def post_card(payload: dict) -> dict:
    return board_call("POST", "/card", payload)


# ------------------------------------------------------------------ scope

def in_scope(card: dict) -> bool:
    return bool(SCOPE_RE.match(str(card.get("id") or "")))


def is_infra(card: dict) -> bool:
    """Program/machine/support cards inside the id prefixes — never
    stage-mapped, never counted in the stall ratio. Matches on the id
    slug (controlled vocabulary) plus explicit program-parent titles —
    card titles are prose and must NOT feed the keyword match."""
    cid = str(card.get("id") or "")
    prog = str(card.get("program") or "")
    title = str(card.get("title") or "").lower()
    if prog == "trading-lifecycle" or cid.startswith("trl-"):
        return True
    if cid.endswith("-program") or " program" in title \
            or title.startswith("signal-geometry program"):
        return True
    return bool(INFRA_RE.search(cid))


# --------------------------------------------------------------- artifacts

def artifact_files(repo: Path, card_id: str) -> list[Path]:
    d = repo / "docs" / "reports" / "trading-lifecycle" / card_id
    if not d.is_dir():
        return []
    return sorted(d.glob("stage-*.json"))


def load_card_artifacts(repo: Path, card_id: str,
                        lifecycle: dict) -> tuple[dict, list[str]]:
    """{stage_n: artifact} + warnings. Invalid JSON/schema -> warning,
    artifact skipped (a corrupt artifact must not fake a stage)."""
    arts: dict[int, dict] = {}
    warns: list[str] = []
    for p in artifact_files(repo, card_id):
        m = re.search(r"stage-(\d+)\.json$", p.name)
        if not m:
            continue
        n = int(m.group(1))
        try:
            art = trl_stage.load_artifact(p)
        except Exception as e:  # noqa: BLE001 - report, don't die
            warns.append(f"{p.name}: unreadable ({e})")
            continue
        errs = trl_stage.validate_artifact(art, lifecycle, artifact_path=p)
        if errs:
            warns.append(f"{p.name}: invalid ({'; '.join(errs[:3])})")
            continue
        prev = arts.get(n)
        if prev is None or str(art.get("created") or "") >= \
                str(prev.get("created") or ""):
            arts[n] = art
    return arts, warns


def detect_gaps(arts: dict[int, dict]) -> list[int]:
    """Intermediate stages with no artifact that are NOT covered by the
    retrofit rule (stages before the earliest emitted artifact on a
    retrofit card) and NOT excused by a terminal shortcut (a dead
    verdict at stage n<6 followed by a stage-6 VERDICT artifact).

    sector-mom12 emits {2,3,6,7}: retrofit covers 0-1, but 4-5 are owed
    work — the stage-6 marginal was filed early (schema report
    'Known gaps'). A dead/terminal frontier means the strategy is
    finished — nothing downstream is owed, so gaps are moot."""
    if not arts:
        return []
    earliest = min(arts)
    latest = max(arts)
    if latest == 8 or arts[latest].get("verdict") == "dead":
        return []
    retrofit = any(bool(a.get("retrofit")) for a in arts.values())
    dead_stages = [n for n, a in arts.items() if a.get("verdict") == "dead"]
    shortcut_from = min(dead_stages) if dead_stages else None
    gaps = []
    for n in range(0, latest + 1):
        if n in arts:
            continue
        if n < earliest and retrofit:
            continue                     # legacy-complete prefix
        if shortcut_from is not None and n > shortcut_from and 6 in arts:
            continue                     # terminal shortcut to VERDICT
        gaps.append(n)
    return gaps


# ------------------------------------------------------------------ dates

def _parse_day(v) -> date | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")
                                      ).date()
    except ValueError:
        s = str(v)[:10]
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return None


# ------------------------------------------------------------- stage map

def map_card(card: dict, repo: Path, lifecycle: dict, registry: dict,
             today: date, stall_days: int,
             collapsed: bool = False) -> dict:
    """One stage-map row for an in-scope card."""
    cid = str(card.get("id") or "")
    row = {
        "id": cid,
        "title": (card.get("title") or "")[:80],
        "column": card.get("column"),
        "program": card.get("program"),
        "stage": None,
        "stage_id": None,
        "stage_name": None,
        "verdict": None,
        "artifact": None,
        "gate_advance": None,
        "status": None,
        "days_in_stage": None,
        "gap_stages": [],
        "owed_stages": [],
        "next_stage": None,
        "owed": [],
        "warnings": [],
    }
    if is_infra(card):
        row["status"] = "infra"
        return row

    arts, warns = load_card_artifacts(repo, cid, lifecycle)
    row["warnings"] = warns

    if not arts:
        col = str(card.get("column") or "")
        if col == "done":
            row["status"] = "legacy"          # completed pre-TRL work
            row["stage_name"] = "pre-TRL"
        else:
            row["status"] = "awaiting-entry"  # stage 0 IDEA, pre-TRL
            row["stage"] = 0
            row["stage_id"] = "idea"
            row["stage_name"] = "IDEA"
            d = _parse_day(card.get("updated"))
            row["days_in_stage"] = (today - d).days if d else None
        return row

    frontier = max(arts)
    art = arts[frontier]
    row["artifact"] = (f"docs/reports/trading-lifecycle/{cid}/"
                       f"stage-{frontier}.json")
    row["stage"] = frontier
    row["verdict"] = art.get("verdict")
    sd = trl_stage._stage_def(lifecycle, frontier) or {}
    row["stage_id"] = sd.get("id")
    row["stage_name"] = ("eval" if collapsed and frontier in COLLAPSE_STAGES
                         else sd.get("name") or f"stage-{frontier}")

    created = _parse_day(art.get("created"))
    row["days_in_stage"] = (today - created).days if created else None

    gate = trl_stage.check_gate(art, lifecycle, registry)
    row["gate_advance"] = gate.get("advance")
    row["gate_reasons"] = gate.get("reasons") or []

    # owed work: intermediate gaps + next stage on an advancing gate +
    # the stage-6 shortcut artifact for terminal kills below VERDICT
    gaps = detect_gaps(arts)
    row["gap_stages"] = gaps
    row["owed"] = [f"stage-{n}" for n in gaps]
    owed_stages = list(gaps)

    verdict = art.get("verdict")
    if verdict == "dead" and frontier < 6:
        row["next_stage"] = 6
        row["owed"].append("stage-6")
        owed_stages.append(6)
        row["status"] = "advance-owed"
    elif gate.get("advance") and frontier < 8:
        row["next_stage"] = frontier + 1
        row["owed"].append(f"stage-{frontier + 1}")
        owed_stages.append(frontier + 1)
        row["status"] = ("human-gate" if frontier + 1 == 8
                         else "advance-owed")
    elif verdict == "fail":
        row["status"] = "rework"
        row["owed"].append(f"stage-{frontier} (rework)")
    elif frontier == 8 or verdict == "dead":
        row["status"] = "terminal"
    else:
        row["status"] = "in-progress"   # gate blocked (e.g. paper clock)

    row["owed_stages"] = sorted(set(owed_stages))

    age = row["days_in_stage"]
    if row["owed_stages"] and age is not None and age > stall_days \
            and row["status"] in ("advance-owed", "rework", "in-progress"):
        row["status"] = "stalled"
    return row


def build_stage_map(cards: list[dict], repo: Path, lifecycle: dict,
                    registry: dict, today: date, stall_days: int,
                    collapsed: bool = False) -> dict:
    rows = []
    for c in cards:
        if not in_scope(c):
            continue
        rows.append(map_card(c, repo, lifecycle, registry, today,
                             stall_days, collapsed=collapsed))
    rows.sort(key=lambda r: (r["status"] or "", r["id"]))
    mapped = [r for r in rows
              if r["status"] not in ("infra", "legacy")]
    stalled = [r for r in mapped if r["status"] == "stalled"]
    by_status: dict[str, int] = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    by_stage: dict[str, int] = {}
    for r in mapped:
        key = r["stage_name"] or "unmapped"
        by_stage[key] = by_stage.get(key, 0) + 1
    return {
        "generated": today.isoformat(),
        "stall_days": stall_days,
        "collapsed": collapsed,
        "counts": {"scanned": len(rows), "mapped": len(mapped),
                   "stalled": len(stalled),
                   "stall_ratio": (round(len(stalled) / len(mapped), 3)
                                   if mapped else 0.0),
                   "by_status": by_status, "by_stage": by_stage},
        "rows": rows,
    }


# --------------------------------------------------------------- tripwire

def tripwire_fired(sm: dict, elapsed_s: float) -> tuple[bool, list[str]]:
    reasons = []
    if elapsed_s > MAX_RUNTIME_S:
        reasons.append(f"runtime {int(elapsed_s)}s > {MAX_RUNTIME_S}s")
    c = sm["counts"]
    if c["mapped"] and c["stall_ratio"] > STALL_RATIO_TRIP:
        reasons.append(
            f"stall ratio {c['stall_ratio']:.0%} > {STALL_RATIO_TRIP:.0%} "
            f"({c['stalled']}/{c['mapped']} mapped cards stalled)")
    return bool(reasons), reasons


# ------------------------------------------------------------------ apply

def next_stage_actions(sm: dict, repo: Path, lifecycle: dict,
                       registry: dict, apply: bool,
                       board: dict[str, dict]) -> list[dict]:
    """Emit + optionally POST next-stage /card payloads — ONE per card:
    the lowest owed stage only (the pipeline advances sequentially; the
    next sweep files the following stage once the artifact lands).

    The payload is built from the artifact at owed-1 (for a gap) or the
    frontier artifact (for a straight advance). Skips ids already on
    the board — a done next-stage card with a still-missing artifact is
    a stall anomaly for the digest, not a reason to resurrect it
    (on_exists=queue would re-arm done->queued). LIVE (stage 8) is
    never auto-filed: promotion is a human gate. Stage-0 gaps are
    card-field work, not dispatches — flagged in the map, not filed."""
    actions = []
    for row in sm["rows"]:
        if row["status"] in ("infra", "legacy", "awaiting-entry",
                             "terminal", "rework", "human-gate"):
            continue
        owed = [n for n in row.get("owed_stages") or [] if n >= 1]
        if not owed:
            continue
        target = min(owed)
        cid = row["id"]
        arts, _ = load_card_artifacts(repo, cid, lifecycle)
        frontier = max(arts) if arts else None
        if target == row.get("next_stage") and frontier is not None:
            src_n = frontier
        else:
            src_n = target - 1
        src = arts.get(src_n)
        if src is None:
            actions.append({"card": cid, "stage": target - 1,
                            "post": None, "result": "no-source-artifact",
                            "payload": None})
            continue
        payload = trl_stage.next_stage_payload(
            src, lifecycle,
            trl_stage.check_gate(src, lifecycle, registry),
            target_host="idc03")
        # next_stage_payload derives the target from src.stage+1 — for a
        # gap the source is target-1 so this lands on `target`
        if payload.get("trl", {}).get("stage") != target:
            actions.append({"card": cid, "stage": src_n, "post": None,
                            "result": "stage-mismatch", "payload": None})
            continue
        pcid = payload.get("id")
        existing = board.get(pcid)
        if existing is not None:
            col = existing.get("column")
            res = ("exists-done-anomaly" if col == "done"
                   else f"exists ({col})")
            actions.append({"card": cid, "stage": src_n, "post": pcid,
                            "result": res, "payload": payload})
            continue
        if apply:
            try:
                r = post_card(payload)
                res = "filed" if "error" not in r else \
                    f"error: {r.get('error') or r}"
            except Exception as e:  # noqa: BLE001
                res = f"post-failed: {e}"
        else:
            res = "would-file"
        actions.append({"card": cid, "stage": src_n, "post": pcid,
                        "result": res, "payload": payload})
    return actions


def ensure_tripwire_card(reasons: list[str], apply: bool,
                         board: dict[str, dict]) -> dict:
    if COLLAPSE_CARD in board:
        return {"id": COLLAPSE_CARD, "result": "exists"}
    body = {
        "id": COLLAPSE_CARD,
        "title": "TRL tripwire: collapse stages 1-5 into 'eval' — "
                 "process overhead exceeds value",
        "brief": ("Auto-filed by trl_sweep.py tripwire. Weekly sweep "
                  "self-limit fired: " + "; ".join(reasons) +
                  ". Decision needed: collapse TRL stages screen..stress "
                  "(1-5) into a single eval stage, or retune the sweep."),
        "spec": ("TRIPWIRE from card trl-sweep-job comms 2026-12-15: "
                 "weekly runtime >30min OR >50% of mapped cards stalled "
                 "=> collapse stages 1-5 into a single 'eval' stage and "
                 "file this card.\n\nReasons: " + "; ".join(reasons) +
                 "\n\nOptions: (a) edit docs/ssot/trading-lifecycle.yml "
                 "to collapse stages 1-5 and update trl_stage.py/"
                 "schemas; (b) keep stages, retune stall_days/sweep "
                 "scope; (c) reject — overhead is acceptable."),
        "program": "trading-lifecycle",
        "tags": ["trading", "lifecycle", "trl", "tripwire"],
        "priority": "high",
        "action": {"type": "manual"},
    }
    if not apply:
        return {"id": COLLAPSE_CARD, "result": "would-file"}
    try:
        r = post_card(body)
        return {"id": COLLAPSE_CARD,
                "result": "filed" if "error" not in r else
                f"error: {r.get('error') or r}"}
    except Exception as e:  # noqa: BLE001
        return {"id": COLLAPSE_CARD, "result": f"post-failed: {e}"}


def compose_digest(sm: dict, actions: list[dict], trip: dict,
                   report_rel: str) -> str:
    c = sm["counts"]
    lines = [
        f"TRL sweep {sm['generated']} — {c['scanned']} in-scope cards, "
        f"{c['mapped']} TRL-mapped, {c['stalled']} stalled "
        f"({c['stall_ratio']:.0%}).",
        "",
        "Stages: " + ", ".join(f"{k}={v}" for k, v in
                               sorted(c["by_stage"].items())),
    ]
    filed = [a for a in actions if a["result"] in ("filed", "would-file")]
    if filed:
        lines += ["", "Next-stage cards: " + ", ".join(
            f"{a['post']} (from {a['card']} s{a['stage']}+1)"
            for a in filed)]
    exists = [a for a in actions if str(a["result"]).startswith("exists")]
    if exists:
        lines += ["", "Already on board: " + ", ".join(
            sorted({a["post"] for a in exists}))]
    anomalies = [a for a in actions
                 if a["result"] == "exists-done-anomaly"]
    if anomalies:
        lines += ["", "ANOMALY — next-stage card done but artifact "
                  "missing: " + ", ".join(
                      sorted({a["post"] for a in anomalies}))]
    broken = [a for a in actions
              if a["result"] in ("no-source-artifact", "stage-mismatch")]
    if broken:
        lines += ["", "UNFILED owed stages (no source artifact / "
                  "stage mismatch): " + ", ".join(
                      f"{a['card']}->{a['result']}" for a in broken)]
    stalled = [r for r in sm["rows"] if r["status"] == "stalled"]
    if stalled:
        lines += ["", f"STALLED (>{sm['stall_days']}d):"]
        lines += [f"- {r['id']} @{r['stage_name']} "
                  f"({r['days_in_stage']}d, owed {', '.join(r['owed'])})"
                  for r in stalled]
    inter = [(r["id"], r["gap_stages"]) for r in sm["rows"]
             if r["gap_stages"]]
    if inter:
        lines += ["", "Inter-artifact gaps owed (retrofit rule does "
                  "not cover):"]
        lines += [f"- {i}: {', '.join('stage-' + str(g) for g in gs)}"
                  for i, gs in inter]
    invalid = [r for r in sm["rows"] if r["warnings"]]
    if invalid:
        lines += ["", "Artifact warnings:"]
        lines += [f"- {r['id']}: {'; '.join(r['warnings'][:2])}"
                  for r in invalid]
    if trip.get("fired"):
        lines += ["", "TRIPWIRE FIRED: " + "; ".join(trip["reasons"])
                  + f" — stages 1-5 collapsed to 'eval' in this map; "
                    f"decision card: {trip.get('card', {}).get('result')}."
                  ]
    elif sm.get("collapsed"):
        lines += ["", "Note: stage map rendered with stages 1-5 "
                  "collapsed to 'eval' (tripwire card open)."]
    lines += ["", f"Report: {report_rel}",
              f"Machine map: docs/reports/trading-lifecycle/"
              f"sweep-{sm['generated']}.json"]
    return "\n".join(lines)


def render_report_md(sm: dict, actions: list[dict], trip: dict,
                     digest: str) -> str:
    c = sm["counts"]
    out = [
        f"# TRL lifecycle sweep — {sm['generated']}",
        "",
        f"Card `trl-sweep-job` (OPS-2599) · program `{PROGRAM_CARD}` · "
        f"stall horizon {sm['stall_days']}d · mode "
        f"{'APPLY' if sm.get('applied') else 'DRY-RUN'}",
        "",
        "## Counts",
        "",
        f"- in-scope cards scanned: {c['scanned']}",
        f"- TRL-mapped (excl. infra/legacy): {c['mapped']}",
        f"- stalled: {c['stalled']} (ratio {c['stall_ratio']:.0%})",
        "",
        "By status: " + ", ".join(
            f"{k}={v}" for k, v in sorted(c["by_status"].items())),
        "",
        "By stage: " + ", ".join(
            f"{k}={v}" for k, v in sorted(c["by_stage"].items())),
        "",
        "## Stage map",
        "",
        "| card | column | stage | verdict | status | days | owed |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in sm["rows"]:
        if r["status"] == "infra":
            continue
        stage = (r["stage_name"] or "—") + \
            (f" (s{r['stage']})" if r["stage"] is not None else "")
        out.append(
            f"| `{r['id']}` | {r['column'] or '—'} | {stage} | "
            f"{r['verdict'] or '—'} | {r['status']} | "
            f"{r['days_in_stage'] if r['days_in_stage'] is not None else '—'} | "
            f"{', '.join(r['owed']) or '—'} |")
    if actions:
        out += ["", "## Next-stage actions", "",
                "| from card | stage | payload id | result |",
                "|---|---|---|---|"]
        for a in actions:
            out.append(f"| `{a['card']}` | s{a['stage']} | "
                       f"{('`' + a['post'] + '`') if a['post'] else '—'} | "
                       f"{a['result']} |")
    out += ["", "## Tripwire", "",
            ("Fired: " + "; ".join(trip["reasons"]) if trip.get("fired")
             else "Clean — runtime and stall ratio within limits."),
            "", "## Digest (as posted to program card)", "", "```", digest,
            "```", ""]
    return "\n".join(out)


# -------------------------------------------------------------------- main

def main() -> int:
    global API
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(ROOT),
                    help="repo checkout root (default: script's repo)")
    ap.add_argument("--api", default=API)
    ap.add_argument("--apply", action="store_true",
                    help="POST /card next-stage + tripwire, POST /comment "
                         "digest, write dated reports")
    ap.add_argument("--program-card", default=PROGRAM_CARD)
    ap.add_argument("--stall-days", type=int, default=7)
    ap.add_argument("--today", default=None,
                    help="override today (YYYY-MM-DD) — testing")
    ap.add_argument("--collapsed", action="store_true",
                    help="render map with stages 1-5 collapsed to 'eval' "
                         "(tripwire state)")
    ap.add_argument("--no-report", action="store_true",
                    help="skip writing sweep-<date>.{md,json} + "
                         "stage-map.json")
    args = ap.parse_args()

    API = args.api.rstrip("/")
    repo = Path(args.repo).resolve()
    today = (_parse_day(args.today) or date.today())
    t0 = time.time()

    lifecycle = trl_stage.load_lifecycle()
    reg_path = repo / "experiments" / "trading-strategy-eval" / \
        "strategy-registry.json"
    registry = json.loads(reg_path.read_text()) if reg_path.exists() \
        else {"strategies": []}

    cards = fetch_cards()
    board = {str(c.get("id")): c for c in cards}

    # a previously filed tripwire card keeps the map collapsed until a
    # human resolves it (the card IS the collapse decision record)
    collapsed = args.collapsed or COLLAPSE_CARD in board

    def _map(coll: bool) -> dict:
        sm = build_stage_map(cards, repo, lifecycle, registry, today,
                             args.stall_days, collapsed=coll)
        sm["applied"] = bool(args.apply)
        return sm

    sm = _map(collapsed)
    elapsed = time.time() - t0
    fired, reasons = tripwire_fired(sm, elapsed)
    trip = {"fired": fired, "reasons": reasons,
            "elapsed_s": round(elapsed, 1)}
    if fired and not collapsed:
        # re-render collapsed so this run's artifacts already show the
        # emergency view the tripwire mandates
        collapsed = True
        sm = _map(True)

    actions = next_stage_actions(sm, repo, lifecycle, registry,
                                 apply=args.apply, board=board)
    if fired:
        trip["card"] = ensure_tripwire_card(reasons, args.apply, board)

    out_dir = repo / "docs" / "reports" / "trading-lifecycle"
    report_rel = (f"docs/reports/trading-lifecycle/"
                  f"sweep-{today.isoformat()}.md")
    digest = compose_digest(sm, actions, trip, report_rel)

    if not args.no_report:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"sweep-{today.isoformat()}.json").write_text(
            json.dumps(
                {"stage_map": sm,
                 "actions": [{k: v for k, v in a.items()
                              if k != "payload"} for a in actions],
                 "tripwire": trip},
                indent=2, ensure_ascii=False) + "\n")
        (out_dir / f"sweep-{today.isoformat()}.md").write_text(
            render_report_md(sm, actions, trip, digest))
        # stable latest pointer — the scoreboard feed (trl-scoreboard-page)
        (out_dir / "stage-map.json").write_text(json.dumps(
            {"stage_map": sm, "generated": sm["generated"]},
            indent=2, ensure_ascii=False) + "\n")

    if args.apply:
        try:
            r = post_comment(args.program_card, digest)
            print(f"digest -> /comment {args.program_card}: "
                  f"{r.get('message') or r}")
        except Exception as e:  # noqa: BLE001
            print(f"digest post FAILED: {e}", file=sys.stderr)
            return 1

    # console summary (ansible captures this)
    c = sm["counts"]
    print(f"TRL-SWEEP {'APPLY' if args.apply else 'DRY-RUN'} "
          f"date={today} scanned={c['scanned']} mapped={c['mapped']} "
          f"stalled={c['stalled']} ratio={c['stall_ratio']:.0%} "
          f"collapsed={collapsed} tripwire={'FIRED' if fired else 'clean'} "
          f"elapsed={elapsed:.1f}s")
    for a in actions:
        print(f"  next-stage {a['card']} s{a['stage']}+1 -> {a['post']}: "
              f"{a['result']}")
    for r in sm["rows"]:
        if r["status"] == "stalled":
            print(f"  STALLED {r['id']} @{r['stage_name']} "
                  f"{r['days_in_stage']}d owed={','.join(r['owed'])}")
    print(f"report: {report_rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
