#!/usr/bin/env python3
"""vi-verdict-triage.py — rank pending assessment drafts by information value.

Card verdict-triage-ranking-order-assessment-15a1c7 (Tony directive
2026-12-14 weakness audit). ~40 drafts in docs/reports/assessments/ wait
for a human verdict at ~1 verdict/session — order matters. This script
scores each PENDING draft on five features and emits a ranked list so
each session starts with the highest-value pick instead of guessing.

Features (all components emitted per name for auditability):

  hypothesis   — inverted-sector collision test, chain-link membership
                 (corporate group map / named theses), gate category
                 (gate-passer vs near-miss vs score-outlier)
  extremeness  — |score - universe median|; extremes teach the
                 calibration curve most
  diversity    — sector not yet covered by a logged verdict
  rarity       — US names (non-.BK) have ~0 human verdicts; first ones
                 set the US calibration baseline
  recency      — newer drafts score slightly higher (older drafts decay;
                 stale machine inputs = less trustworthy verdict target)

Verdict state comes from the draft front-matter (`verdict:` non-empty)
— the same signal vi-verdict-report.py consumes. Scores prefer the
run-2 scorecard, falling back to run-1, matching vi-assess.py.

Usage:
    vi-verdict-triage.py                 # full ranked table -> stdout
    vi-verdict-triage.py --json          # machine-readable ranking
    vi-verdict-triage.py --next          # single top recommendation
    vi-verdict-triage.py --top 10        # top-N only (default 10)
    vi-verdict-triage.py --write         # also write
        docs/reports/verdict-triage-<date>.{md,json}

Refresh weekly or after a new assessment batch lands: rerun with
--write and commit the dated pair.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ASSESS_DIR = REPO / "docs/reports/assessments"
SCORECARDS = [
    REPO / "docs/reports/2026-12-12-vi-score-phase0-run2.json",
    REPO / "docs/reports/2026-12-12-vi-score-phase0.json",
]
GROUP_MAP = REPO / "docs/reports/corporate-group-map-2026-12-15.csv"

# Sector-decay study output — same source vi-assess.py reads. Sectors
# with spearman<0 are "inverted" (machine score anti-predicts). TH-only:
# US names sharing Yahoo sector labels do NOT inherit the verdict.
SECTOR_DECAY_GLOB = "vi-sector-decay-*.json"

# Fallback inverted-sector set, kept in sync with vi-assess.py — used
# only when no vi-sector-decay-*.json report is committed.
INVERTED_FALLBACK = {
    "Communication Services",
    "Consumer Cyclical",
    "Healthcare",
    "Real Estate",
    "Utilities",
}

# Weights — keep small integers-ish so the ranking stays explainable.
W = {
    "inverted_sector": 3.0,
    "chain_link": 2.0,
    "gate_passer": 1.5,
    "near_miss": 1.0,
    "score_outlier": 1.0,
    "extremeness": 3.0,   # scaled: min(3, dist/10)
    "new_sector": 3.0,
    "us_name": 3.0,
    "recency": 1.0,       # scaled: 1.0 -> 0 over ~30d
}


def load_scorecards():
    """sym -> {score, gate, sector} preferring run-2 over run-1."""
    rows = {}
    # run-1 first so run-2 overwrites (later files win)
    for path in reversed(SCORECARDS):
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        for r in data.get("results", []):
            rows[r["symbol"]] = {
                "score": r.get("score"),
                "gate": r.get("gate"),
                "mos_flag": r.get("mos_flag"),
                "sector": r.get("sector"),
            }
    return rows


def load_groups():
    """ticker -> (group, group_size) from the corporate-group map."""
    if not GROUP_MAP.exists():
        return {}
    groups = {}
    with GROUP_MAP.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault(row["group"], set()).add(row["ticker"])
    out = {}
    with GROUP_MAP.open() as f:
        for row in csv.DictReader(f):
            g = row["group"]
            out[row["ticker"]] = (g, len(groups[g]))
    return out


def inverted_sectors():
    """Newest vi-sector-decay-*.json spearman<0 set, else fallback."""
    reports = sorted((REPO / "docs/reports").glob(SECTOR_DECAY_GLOB))
    if reports:
        try:
            sd = json.loads(reports[-1].read_text())
            inv = {s for s, v in sd.get("sectors", {}).items()
                   if (v or {}).get("spearman") is not None
                   and v["spearman"] < 0}
            if inv:
                return inv
        except (json.JSONDecodeError, OSError):
            pass
    return set(INVERTED_FALLBACK)


def parse_draft(path: Path):
    text = path.read_text()
    fm = {}
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            kv = re.match(r"^(\w+):\s*(.*)$", line)
            if kv:
                fm[kv.group(1)] = kv.group(2).strip().strip('"')

    sym = fm.get("sym") or path.name.split("-")[0]
    try:
        d = date.fromisoformat(fm.get("date", path.stem[-10:]))
    except ValueError:
        d = None

    sector_m = re.search(r"^- Sector:\s*(.+)$", text, re.M)
    sector_raw = sector_m.group(1).strip() if sector_m else ""
    sector = sector_raw.split("(")[0].replace("⚠ inverted", "").strip(" —")
    if sector in ("", "—", "(unknown)", "unknown"):
        sector = ""

    score_m = re.search(r"^\|\s*score\s*\|\s*([\d.]+)", text, re.M)
    gate_m = re.search(r"^\|\s*gate\s*\|\s*(\w+)", text, re.M)
    sev_m = re.search(r"worst_severity=(\w+)", text)

    return {
        "file": path.name,
        "body": text,
        "sym": sym,
        "date": d,
        "verdict": fm.get("verdict", ""),
        "sector_raw": sector_raw,
        "sector": sector,
        "score": float(score_m.group(1)) if score_m else None,
        "gate": gate_m.group(1).lower() == "true" if gate_m else None,
        "worst_severity": sev_m.group(1) if sev_m else None,
        "draft_inverted": False,
        "is_us": not sym.endswith(".BK"),
    }


def classify_gate(draft, card):
    """gate-passer / near-miss / score-outlier / other."""
    score = draft["score"] if draft["score"] is not None else (card or {}).get("score")
    gate = draft["gate"] if draft["gate"] is not None else (card or {}).get("gate")
    mos = (card or {}).get("mos_flag")
    if gate:
        return "gate_passer", score
    if score is not None and score >= 50:
        # high machine score but failed the price/MOS leg
        return "near_miss", score
    if score is not None and score < 50:
        return "score_outlier", score  # machine rejects outright — tests the floor
    return "other", score


def rank(top=10, today=None):
    today = today or date.today()
    cards = load_scorecards()
    groups = load_groups()
    inv = inverted_sectors()

    # universe median score across both runs (union, dedup by sym)
    uni = {}
    for p in SCORECARDS:
        if p.exists():
            for r in json.loads(p.read_text()).get("results", []):
                if r.get("score") is not None:
                    uni[r["symbol"]] = r["score"]
    median = statistics.median(uni.values()) if uni else 65.0

    drafts = []
    verdicted_sectors = set()
    for p in sorted(ASSESS_DIR.glob("*.md")):
        if p.name.startswith("index-"):
            continue
        d = parse_draft(p)
        if d["verdict"]:
            if d["sector"]:
                verdicted_sectors.add(d["sector"])
            continue
        card = cards.get(d["sym"], {})
        # fill gaps from scorecard when the draft body lacks them
        if d["score"] is None and card.get("score") is not None:
            d["score"] = card["score"]
        if d["gate"] is None and card.get("gate") is not None:
            d["gate"] = card["gate"]
        if not d["sector"] and card.get("sector"):
            d["sector"] = card["sector"]
        # sector-decay inversion is a TH-universe study — .BK only,
        # same rule as vi-assess.py
        if d["sector"] in inv and not d["is_us"]:
            d["draft_inverted"] = True
        drafts.append((d, card))

    rows = []
    for d, card in drafts:
        comp = {}
        cat, score = classify_gate(d, card)
        comp["gate_class"] = cat
        comp["inverted_sector"] = W["inverted_sector"] if d["draft_inverted"] else 0.0

        # chain-link: member of a multi-name corporate group, or named in
        # an active thesis (linkage/FIDi/bank-credit) inside the draft
        g = groups.get(d["sym"])
        thesis = re.search(r"industry-linkage|corporate.group|FIDi|FDI/BOI|bank credit", d["body"], re.I)
        comp["chain_link"] = W["chain_link"] if ((g and g[1] > 1) or thesis) else 0.0

        comp["gate_pts"] = W.get(cat, 0.0) if cat in W else 0.0
        comp["new_sector"] = W["new_sector"] if d["sector"] and d["sector"] not in verdicted_sectors else 0.0
        comp["us_name"] = W["us_name"] if d["is_us"] else 0.0

        if score is not None:
            dist = abs(score - median)
            comp["extremeness"] = min(W["extremeness"], dist / 10.0)
            comp["score_dist"] = round(dist, 1)
        else:
            comp["extremeness"] = 0.0
            comp["score_dist"] = None

        age = (today - d["date"]).days if d["date"] else 999
        comp["recency"] = round(W["recency"] * max(0.0, 1.0 - age / 30.0), 2)
        comp["age_days"] = age

        total = sum(v for k, v in comp.items() if isinstance(v, (int, float)) and k not in ("score_dist", "age_days"))
        rows.append({
            "rank": 0, "sym": d["sym"], "file": d["file"], "date": str(d["date"]),
            "sector": d["sector"], "score": score, "gate": cat,
            "worst_severity": d["worst_severity"], "is_us": d["is_us"],
            "components": comp, "total": round(total, 2),
            "group": g[0] if g else None,
        })

    rows.sort(key=lambda r: (-r["total"], r["sym"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return {
        "generated": str(today),
        "n_pending": len(rows),
        "n_verdicts": len(list(ASSESS_DIR.glob("*.md"))) - len(rows) - len(list(ASSESS_DIR.glob("index-*.md"))),
        "universe_median_score": round(median, 1),
        "verdicted_sectors": sorted(verdicted_sectors),
        "weights": W,
        "ranking": rows,
    }


def fmt_md(res, top):
    L = []
    L.append(f"# Verdict triage — {res['generated']}")
    L.append("")
    L.append(f"{res['n_pending']} pending draft(s), universe median score "
             f"{res['universe_median_score']}, verdicted sectors: "
             f"{', '.join(res['verdicted_sectors']) or 'none'}.")
    L.append("")
    L.append("Generated by `scripts/trading/vi/vi-verdict-triage.py --write`. "
             "Re-run weekly or after a new assessment batch; commit the dated pair.")
    L.append("")
    L.append("| rank | sym | sector | score | gate class | worst flag | why |")
    L.append("|---|---|---|---|---|---|---|")
    for r in res["ranking"][:top]:
        c = r["components"]
        why = []
        if c["inverted_sector"]:
            why.append("inverted sector")
        if c["chain_link"]:
            why.append(f"chain:{r['group'] or 'thesis'}")
        if r["gate"] == "gate_passer":
            why.append("gate-passer")
        elif r["gate"] == "near_miss":
            why.append("near-miss")
        elif r["gate"] == "score_outlier":
            why.append("score-outlier")
        if c["new_sector"]:
            why.append("new sector")
        if r["is_us"]:
            why.append("US")
        if c["score_dist"]:
            why.append(f"|d-score|={c['score_dist']}")
        L.append(f"| {r['rank']} | {r['sym']} | {r['sector'] or '—'} | "
                 f"{r['score'] if r['score'] is not None else '—'} | {r['gate']} | "
                 f"{r['worst_severity'] or '—'} | {', '.join(why)} |")
    L.append("")
    L.append("## Scoring")
    L.append("")
    L.append("`total = inverted_sector(3) + chain_link(2) + gate-class "
             "(passer 1.5 / near-miss 1.0 / outlier 1.0) + new_sector(3) + "
             "us_name(3) + min(3, |score-median|/10) + recency(≤1, 30d decay)`.")
    L.append("")
    L.append("ADVISORY ONLY — the verdict stays human; this only picks "
             "which draft gets read first. Full component breakdown in the JSON.")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--next", action="store_true")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    res = rank()

    if args.next:
        if not res["ranking"]:
            print("no pending verdicts")
            return
        r = res["ranking"][0]
        print(f"{r['sym']}  (score {r['total']}: {r['file']})")
        print(f"  sector={r['sector']} score={r['score']} gate={r['gate']} "
              f"flags={r['worst_severity']} group={r['group']}")
        return

    if args.json:
        print(json.dumps(res, indent=1))
    else:
        print(fmt_md(res, args.top))

    if args.write:
        today = res["generated"]
        (REPO / f"docs/reports/verdict-triage-{today}.json").write_text(
            json.dumps(res, indent=1) + "\n")
        (REPO / f"docs/reports/verdict-triage-{today}.md").write_text(
            fmt_md(res, args.top))
        print(f"wrote docs/reports/verdict-triage-{today}.{{md,json}}",
              file=sys.stderr)


if __name__ == "__main__":
    main()
