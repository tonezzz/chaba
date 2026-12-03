#!/usr/bin/env python3
"""lane-corpus-build — (re)build scripts/jev/lane-classify-cases.jsonl.

The labeled corpus lane-classify-probe.py replays against the production
jevos lane (idc02:8017 /v1/systemone). Three label sources, recorded per
row in ``label_source``:

  explicit        card.action.lane declared by a human (no lane_source
                  provenance) — the only true human labels; lanes outside
                  the jevos choice set (e.g. jules) are skipped.
  rule            deterministic router hit — kw:* / codemod / audit-ro /
                  timer-alert. The kw layer is a pre-filter, not ground
                  truth, so probe accuracy on these rows reads as
                  "agreement with the deterministic router".
  jevos-baseline  cards whose keywords all miss — the set production
                  ACTUALLY sends to jevos. No independent label exists;
                  expected = jevos's own answer at corpus build time
                  (post-processed exactly like classify_lane). Rows track
                  drift/flips, not absolute accuracy.

Card selection runs the REAL classify_lane with urlopen stubbed to
detect which gate each card exits at — the same code path production
uses, so a classifier change re-buckets the corpus on rebuild instead of
silently mislabeling it.

Usage:
  lane-corpus-build.py [--cards-dir DIR] [--out FILE]
      [--explicit-per-lane 6] [--rule-per-lane 5] [--baseline 35]
      [--seed 20261203] [--no-network]

--no-network skips the jevos-baseline arm entirely (offline corpus
rebuild for tests).
"""
import argparse
import glob
import json
import os
import random
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

try:
    import yaml
except ImportError:
    yaml = None

# Lanes jevos can actually answer (the choice criteria) — explicit cards
# routed elsewhere (jules, nlm_batch, ...) have no comparable label.
JEVOS_LANES = {"codemod", "free_lane", "paid_frontier", "devin", "manual"}


def _classify_buckets(cards_dir: str):
    """Bucket every card by the gate classify_lane exits at. urlopen is
    stubbed so jevos-reached cards return ('devin','fallback',0.0) — the
    call counter tells 'reached jevos' apart from a true fallback."""
    calls = {"n": 0}
    real = urllib.request.urlopen

    def stub(req, *a, **k):
        calls["n"] += 1
        raise OSError("corpus-build: jevos stubbed")

    urllib.request.urlopen = stub
    buckets = {"explicit": [], "rule": [], "jevos": []}
    try:
        for f in sorted(glob.glob(os.path.join(cards_dir, "*.yml"))):
            try:
                card = yaml.safe_load(open(f))
            except Exception:
                continue
            if not isinstance(card, dict) or not card.get("id") \
                    or not card.get("title"):
                continue
            before = calls["n"]
            lane, src, _conf = dr.classify_lane(card, with_detail=True)
            reached = calls["n"] > before
            if src == "explicit":
                if lane in JEVOS_LANES:
                    buckets["explicit"].append((card, lane))
            elif reached:
                buckets["jevos"].append(card)
            elif lane in JEVOS_LANES:
                buckets["rule"].append((card, lane))
    finally:
        urllib.request.urlopen = real
    return buckets


def _pick(per_lane: int, items):
    """Stratified deterministic sample of (card, lane) pairs: group by
    lane, sort by id, round-robin so rare lanes (manual, codemod) aren't
    crowded out by devin/free_lane."""
    by_lane = {}
    for card, lane in items:
        by_lane.setdefault(lane, []).append((card["id"], card, lane))
    for lane in by_lane:
        by_lane[lane].sort(key=lambda t: t[0])
    out = []
    lanes = sorted(by_lane)
    i = 0
    while any(by_lane.values()):
        lane = lanes[i % len(lanes)]
        i += 1
        if by_lane.get(lane):
            out.append(by_lane[lane].pop(0)[1:])
            if len(out) >= per_lane * len(lanes):
                break
    return out


def _baseline_label(card):
    """Ask live jevos, post-process exactly like classify_lane, return
    (expected_lane, raw_choice, confidence)."""
    state = dr.lane_state(card)
    ans = dr.jevos_lane(state, timeout=30)
    raw = ans.get("choice")
    conf = float(ans.get("confidence") or 0.0)
    if conf < float(os.environ.get("JEV_LANE_MIN_CONF", "0.5")):
        return "devin", raw, conf          # production fallback -> devin
    lane = raw if raw in dr.LANE_MODELS or raw in dr.LANE_EXECUTORS \
        else "devin"
    return lane, raw, conf


def _row(card, expected, label_source, extra=None):
    r = {"id": card["id"], "title": card.get("title", ""),
         "brief": card.get("brief") or card.get("spec") or "",
         "expected": expected, "label_source": label_source}
    if extra:
        r.update(extra)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards-dir", default=str(
        REPO / "docs/ssot/kanban/cards"))
    ap.add_argument("--out", default=str(
        REPO / "scripts/jev/lane-classify-cases.jsonl"))
    ap.add_argument("--explicit-per-lane", type=int, default=6)
    ap.add_argument("--rule-per-lane", type=int, default=5)
    ap.add_argument("--baseline", type=int, default=35)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--no-network", action="store_true")
    args = ap.parse_args()

    buckets = _classify_buckets(args.cards_dir)
    print(f"buckets: explicit={len(buckets['explicit'])} "
          f"rule={len(buckets['rule'])} jevos={len(buckets['jevos'])}",
          file=sys.stderr)

    rng = random.Random(args.seed)
    rows = []

    for card, lane in _pick(args.explicit_per_lane, buckets["explicit"]):
        rows.append(_row(card, lane, "explicit"))

    for card, lane in _pick(args.rule_per_lane, buckets["rule"]):
        rows.append(_row(card, lane, "rule",
                         {"rule_source": dr.classify_lane(
                             card, with_detail=True)[1]}))

    jevos_cards = buckets["jevos"][:]
    rng.shuffle(jevos_cards)
    picked = jevos_cards[:args.baseline]
    for i, card in enumerate(picked):
        if args.no_network:
            rows.append(_row(card, "devin", "jevos-baseline",
                             {"baseline_note": "unlabeled (--no-network)"}))
            continue
        try:
            exp, raw, conf = _baseline_label(card)
        except Exception as e:
            print(f"  baseline {card['id']}: {e}", file=sys.stderr)
            continue
        rows.append(_row(card, exp, "jevos-baseline",
                         {"baseline_choice": raw,
                          "baseline_conf": round(conf, 4)}))
        if (i + 1) % 10 == 0:
            print(f"  baseline {i + 1}/{len(picked)}", file=sys.stderr)

    rows.sort(key=lambda r: r["id"])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    from collections import Counter
    print(f"wrote {len(rows)} cases -> {args.out}")
    print("by source:", dict(Counter(r["label_source"] for r in rows)))
    print("by expected:", dict(Counter(r["expected"] for r in rows)))


if __name__ == "__main__":
    main()
