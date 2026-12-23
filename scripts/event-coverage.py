#!/usr/bin/env python3
"""event-coverage.py — event-class coverage matrix (card
ops-event-research-framework, OPS-2705; Layer 4).

Reads the taxonomy registry + canonical event store + pipeline config
and emits docs/ssot/generated/event-coverage.yml:

  * classes x stages heatmap  (untested -> harvested -> cataloged ->
    studied -> verdict; furthest stage reached per class)
  * store-vs-taxonomy counts  (drift detection: store rows the
    taxonomy doesn't know about, taxonomy rows with empty shards)
  * cataloged-not-studied backlog  (classes holding events nobody has
    scored — the parallel-card queue)
  * thin-n flags             (n_events below --thin-n; verdicts on
    thin classes are MONITOR-grade at best)

Run:  python3 scripts/event-coverage.py [--out PATH] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
TAXONOMY = REPO / "docs/ssot/event-taxonomy.yml"
OUT_YML = REPO / "docs/ssot/generated/event-coverage.yml"
PIPE_CFG = REPO / "research/event_pipeline.classes.yml"
PREREG_DIR = REPO / "research/prereg"
PIPE_OUT_DIR = (REPO / "experiments/fdi-sector-impact/data")
STORE_DIR = REPO / "experiments/event-store"

STAGES = ["untested", "harvested", "cataloged", "studied", "verdict"]
VERDICTS = ["NULL", "MONITOR", "KILL", "PROMOTE"]


def store_stats():
    """Per-shard counts via the store module (read-only)."""
    sys.path.insert(0, str(STORE_DIR))
    try:
        import store as ESTORE  # noqa: E402
        return {r["class"]: r for r in ESTORE.stats()}
    except Exception as e:  # store missing -> empty, still emit matrix
        print(f"warn: event-store stats failed: {e}", file=sys.stderr)
        return {}


def pipeline_state(cls_row):
    """Pipeline coverage for one taxonomy class: config row, prereg
    file, latest run verdict (gitignored output — best-effort)."""
    name = cls_row.get("class")
    store_cls = cls_row.get("store_class") or name
    out = {"config": False, "prereg": False, "last_run": None}
    try:
        cfgs = (yaml.safe_load(PIPE_CFG.read_text()) or {}) \
            .get("classes") or {}
        hit = None
        for cname, c in cfgs.items():
            if (c.get("store_class") or cname) == store_cls \
                    or cname == name:
                hit = cname
                break
        out["config"] = bool(hit)
        out["config_class"] = hit
    except FileNotFoundError:
        pass
    if (PREREG_DIR / f"{name}.yml").exists() \
            or (out.get("config_class")
                and (PREREG_DIR / f"{out['config_class']}.yml").exists()):
        out["prereg"] = True
    run = PIPE_OUT_DIR / f"event_pipeline_{store_cls}.json"
    if run.exists():
        try:
            d = json.loads(run.read_text())
            out["last_run"] = {
                "verdict": d.get("verdict"),
                "n_obs": d.get("n_obs"),
                "generated_at": d.get("generated_at"),
            }
        except Exception:
            pass
    return out


def build(thin_n=30):
    tax = (yaml.safe_load(TAXONOMY.read_text()) or {}) \
        .get("classes") or []
    sstats = store_stats()

    rows = []
    heat = {s: 0 for s in STAGES}
    verdict_counts = {v: 0 for v in VERDICTS}
    verdict_counts["n/a"] = 0
    backlog = []
    orphans = []          # store shards with no taxonomy row
    tax_classes = set()

    for c in tax:
        name = c.get("class")
        tax_classes.add(name)
        store_cls = c.get("store_class") or name
        st = sstats.get(store_cls) or {}
        n_store = st.get("n_events")
        n_tax = c.get("n_events")
        status = c.get("status") or "untested"
        if status in heat:
            heat[status] += 1
        verdict = c.get("verdict") or "n/a"
        verdict_counts[verdict] = verdict_counts.get(verdict, 0) + 1

        flags = []
        eff_n = n_store if n_store is not None else (n_tax or 0)
        if status in ("cataloged", "studied", "verdict") \
                and eff_n < thin_n:
            flags.append("thin-n")
        if status in ("harvested", "cataloged"):
            flags.append("cataloged-not-studied")
            backlog.append({"class": name, "status": status,
                            "n_events": eff_n,
                            "store_class": store_cls})
        if n_store is not None and n_tax is not None \
                and abs(n_store - n_tax) > max(5, 0.2 * max(n_tax, 1)):
            flags.append("count-drift")

        rows.append({
            "class": name,
            "label": c.get("label"),
            "market": c.get("market"),
            "status": status,
            "verdict": verdict,
            "n_events_taxonomy": n_tax,
            "n_events_store": n_store,
            "store_first": st.get("first"),
            "store_last": st.get("last"),
            "pipeline": pipeline_state(c),
            "cards": c.get("cards") or [],
            "last_studied": c.get("last_studied"),
            "flags": flags,
        })

    for shard, st in sstats.items():
        if shard not in tax_classes:
            orphans.append({"store_class": shard,
                            "n_events": st.get("n_events"),
                            "first": st.get("first"),
                            "last": st.get("last")})

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "sources": {
            "taxonomy": "docs/ssot/event-taxonomy.yml",
            "store": "experiments/event-store/events/*.jsonl",
            "pipeline_config": "research/event_pipeline.classes.yml",
        },
        "stages": STAGES,
        "stage_counts": heat,
        "verdict_counts": verdict_counts,
        "classes": rows,
        "backlog_cataloged_not_studied": sorted(
            backlog, key=lambda b: -(b["n_events"] or 0)),
        "store_orphans_no_taxonomy_row": orphans,
        "thin_n_threshold": thin_n,
    }


def emit(doc, out_path=OUT_YML):
    header = (
        "# GENERATED by scripts/event-coverage.py — do not hand-edit.\n"
        "# Event-class coverage matrix (card ops-event-research-framework).\n"
        f"# generated_at: {doc['generated_at']}\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + yaml.safe_dump(
        doc, sort_keys=False, allow_unicode=True, width=110))
    return out_path


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT_YML))
    ap.add_argument("--thin-n", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    doc = build(args.thin_n)
    if args.json:
        print(json.dumps(doc, indent=1, default=str))
    else:
        p = emit(doc, Path(args.out))
        n_cls = len(doc["classes"])
        n_back = len(doc["backlog_cataloged_not_studied"])
        print(f"wrote {p}: {n_cls} classes, "
              f"{n_back} cataloged-not-studied, "
              f"stages={doc['stage_counts']}")


if __name__ == "__main__":
    main()
