#!/usr/bin/env python3
"""lane-classify-probe — hourly accuracy/drift probe for the PRODUCTION
lane-classification backend.

jev-bench (ada-voice tests/bench/jev-bench.py, con01 hourly -> tony-omen
:8778) scores the gemma-3-1b *student* — a pre-filter lane that almost
nothing routes through (card stamps: kw=260, fallback=105, jevos=13).
Production dispatch lane classification falls through to jevos —
classify_lane in scripts/board/dispatch_repos.py, JEV_LANE=1 on the
idc02 runner-agent, POST idc02:8017 /v1/systemone. This probe replays
the labeled corpus scripts/jev/lane-classify-cases.jsonl through the
exact payload production sends (dispatch_repos.LANE_QUESTIONS +
lane_state + jevos_lane — imported, not copied, so a wording change in
the classifier can't silently diverge the probe) and emits one
bench/jevcls-<ts> doc per run to ada-ha-scenario-reports — the score
series for the lane that actually routes cards.

Corpus label_source semantics (see lane-corpus-build.py):
  explicit        human-declared action.lane — absolute accuracy
  rule            deterministic kw/codemod/timer-alert router hit —
                  agreement-with-router, not ground truth
  jevos-baseline  jevos's own answer at corpus build time — flip rate +
                  confidence drift, not absolute accuracy

Usage:
  lane-classify-probe.py [cases.jsonl] [--base-url URL] [--limit N]
      [--min-conf F] [--timeout S] [--stats-out PATH]
      [--emit-mddb] [--mddb-url URL] [--dry-run]

Env: JEVOS_URL (default: dispatch_repos.JEVOS), JEV_LANE_MIN_CONF
(default 0.5 — same floor classify_lane applies), MDDB_OPS_URL
(default http://100.123.163.11:11025/v1 — ada-ha-scenario-reports lives
on the ops plane since the mddb split; :11023 is memory-plane only).

Card: jev-bench-covers-wrong-lane — option (c): daily student bench +
hourly jevos classify probe.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

DEFAULT_CASES = Path(__file__).with_name("lane-classify-cases.jsonl")
COLLECTION = "ada-ha-scenario-reports"
KEY_PREFIX = "bench/jevcls-"
GENERATOR = "lane-classify-probe"


def _post(base: str, path: str, payload: dict, timeout: float = 30):
    req = urllib.request.Request(
        f"{base.rstrip('/')}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def _effective_lane(ans: dict, min_conf: float, card: dict = None):
    """Mirror classify_lane's post-processing: below the confidence floor
    production routes 'devin' (source=fallback); an answer outside the
    lane tables also routes 'devin'; a free_lane pick vetoed by the
    data-locality rules (OPS-2612 — spec Runs-on host pin away from
    idc02, or host-local repo data) routes 'devin' too. Returns
    (lane, source, conf)."""
    lane = ans.get("choice")
    conf = float(ans.get("confidence") or 0.0)
    if conf < min_conf:
        return "devin", "fallback", conf
    lane = lane if lane in dr.LANE_MODELS or lane in dr.LANE_EXECUTORS \
        else "devin"
    if lane == "free_lane" and card is not None \
            and dr.free_lane_blocked(card):
        lane = "devin"
    return lane, "jevos", conf


def _pct(vals, q):
    if not vals:
        return None
    s = sorted(vals)
    return s[min(len(s) - 1, int(q * len(s)))]


def probe_case(case: dict, base: str, min_conf: float, timeout: int):
    """One labeled case -> result row. Never raises — a dead jevos is
    itself a signal (source='error'), not a crash."""
    card = {"id": case["id"], "title": case.get("title", ""),
            "brief": case.get("brief") or ""}
    state = dr.lane_state(card)
    t0 = time.time()
    try:
        ans = dr.jevos_lane(state, base=base, timeout=timeout)
        dt = time.time() - t0
        lane, source, conf = _effective_lane(ans, min_conf, card=card)
        return {"id": case["id"], "expected": case["expected"],
                "label_source": case["label_source"],
                "predicted": lane, "source": source, "conf": conf,
                "raw_choice": ans.get("choice"),
                "correct": lane == case["expected"],
                "ms": round(dt * 1000)}
    except Exception as e:
        return {"id": case["id"], "expected": case["expected"],
                "label_source": case["label_source"], "predicted": None,
                "source": "error", "conf": 0.0, "err": str(e)[:200],
                "correct": False, "ms": round((time.time() - t0) * 1000)}


def summarize(rows: list, base: str) -> dict:
    ok = [r for r in rows if r["source"] != "error"]

    def acc(sub):
        return round(sum(r["correct"] for r in sub) / len(sub), 4) \
            if sub else None

    groups = {}
    for r in ok:
        groups.setdefault(r["label_source"], []).append(r)
    independent = [r for r in ok
                   if r["label_source"] in ("explicit", "rule")]
    baseline = [r for r in ok if r["label_source"] == "jevos-baseline"]
    lat = [r["ms"] for r in ok]
    flips = [{"id": r["id"], "expected": r["expected"],
              "predicted": r["predicted"], "conf": r["conf"]}
             for r in baseline if not r["correct"]][:25]
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")
              .replace("+00:00", "Z"),
        "generator": GENERATOR,
        "target": base,
        "n": len(rows),
        "errors": len(rows) - len(ok),
        "acc": acc(ok),
        "acc_independent": acc(independent),
        "acc_jevos_baseline": acc(baseline),
        "baseline_flips": sum(1 for r in baseline if not r["correct"]),
        "fallbacks": sum(1 for r in ok if r["source"] == "fallback"),
        "mean_conf": round(sum(r["conf"] for r in ok) / len(ok), 4)
                     if ok else None,
        "min_conf": min((r["conf"] for r in ok), default=None),
        "latency_ms": {"p50": _pct(lat, 0.5), "p95": _pct(lat, 0.95),
                       "max": max(lat) if lat else None},
        "by_source": {k: {"n": len(v), "acc": acc(v)}
                      for k, v in sorted(groups.items())},
        "flips": flips,
    }


def emit_mddb(summary: dict, rows: list, mddb: str) -> bool:
    ts = summary["ts"].replace(":", "").replace("-", "")
    key = f"{KEY_PREFIX}{ts}"
    md = [
        f"# jev lane-classify probe — {summary['ts']}",
        "",
        f"**target:** `{summary['target']}` — the production dispatch "
        "lane classifier (jevos /v1/systemone), NOT the gemma-3-1b "
        "student jev-bench scores on :8778.",
        "",
        f"- cases: {summary['n']} (errors: {summary['errors']})",
        f"- accuracy: **{summary['acc']}** "
        f"(independent labels: {summary['acc_independent']}, "
        f"jevos-baseline agreement: {summary['acc_jevos_baseline']})",
        f"- baseline flips: {summary['baseline_flips']} · "
        f"fallbacks: {summary['fallbacks']} · "
        f"mean conf: {summary['mean_conf']} · min conf: {summary['min_conf']}",
        f"- latency ms p50/p95/max: {summary['latency_ms']['p50']} / "
        f"{summary['latency_ms']['p95']} / {summary['latency_ms']['max']}",
        "",
        "| label_source | n | acc |", "|---|---|---|",
    ]
    for k, v in summary["by_source"].items():
        md.append(f"| {k} | {v['n']} | {v['acc']} |")
    if summary["flips"]:
        md += ["", "## baseline flips", "",
               "| card | expected | predicted | conf |", "|---|---|---|---|"]
        for f in summary["flips"]:
            md.append(f"| {f['id']} | {f['expected']} | "
                      f"{f['predicted']} | {f['conf']} |")
    payload_json = json.dumps({"summary": summary, "rows": rows},
                              ensure_ascii=False)
    md += ["", "```json", payload_json, "```", ""]
    meta = {
        "kind": ["bench"], "domain": ["bench"], "bank": ["reports"],
        "suite": ["jev-lane-classify"], "generated_by": [GENERATOR],
        "written_by": [GENERATOR], "target": [summary["target"]],
        "ts": [summary["ts"]], "n": [str(summary["n"])],
        "acc": [str(summary["acc"])],
        "acc_independent": [str(summary["acc_independent"])],
        "acc_jevos_baseline": [str(summary["acc_jevos_baseline"])],
        "baseline_flips": [str(summary["baseline_flips"])],
        "errors": [str(summary["errors"])],
        "fresh_for": ["26h"],
        "sources": [f"{COLLECTION}:{KEY_PREFIX}*",
                    "scripts/jev/lane-classify-cases.jsonl"],
    }
    try:
        _post(mddb, "add", {"collection": COLLECTION, "key": key,
                            "lang": "en", "contentMd": "\n".join(md),
                            "meta": meta}, timeout=60)
        print(f"mddb: wrote {COLLECTION}/{key}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"mddb add failed: {e}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="?", default=str(DEFAULT_CASES))
    ap.add_argument("--base-url", default=os.environ.get(
        "JEVOS_URL", dr.JEVOS))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-conf", type=float, default=float(
        os.environ.get("JEV_LANE_MIN_CONF", "0.5")))
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--stats-out", default="")
    ap.add_argument("--emit-mddb", action="store_true")
    ap.add_argument("--mddb-url", default=os.environ.get(
        "MDDB_OPS_URL", "http://100.123.163.11:11025/v1"))
    ap.add_argument("--dry-run", action="store_true",
                    help="print the payload for the first case only")
    args = ap.parse_args()

    cases = [json.loads(l) for l in open(args.cases) if l.strip()]
    if args.limit:
        cases = cases[: args.limit]
    if args.dry_run:
        card = {"id": cases[0]["id"], "title": cases[0].get("title", ""),
                "brief": cases[0].get("brief") or ""}
        print(json.dumps({"state": dr.lane_state(card),
                          "questions": dr.LANE_QUESTIONS,
                          "model": "jev-latest",
                          "base": args.base_url}, indent=2))
        return 0

    rows = [probe_case(c, args.base_url, args.min_conf, args.timeout)
            for c in cases]
    summary = summarize(rows, args.base_url)
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    if args.stats_out:
        try:
            p = Path(args.stats_out)
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a") as f:
                f.write(json.dumps({k: summary[k] for k in (
                    "ts", "target", "n", "errors", "acc",
                    "acc_independent", "acc_jevos_baseline",
                    "baseline_flips", "fallbacks", "mean_conf",
                    "min_conf", "latency_ms")},
                    ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"stats-out write failed: {e}", file=sys.stderr)

    if args.emit_mddb and not emit_mddb(summary, rows, args.mddb_url):
        return 1
    # nonzero when jevos was unreachable for EVERY case — the hourly job
    # should surface a dead classifier, not silently "succeed"
    return 1 if summary["errors"] == summary["n"] and summary["n"] else 0


if __name__ == "__main__":
    sys.exit(main())
