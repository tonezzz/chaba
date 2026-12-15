#!/usr/bin/env python3
"""idea-status — render docs/ssot/idea-register.yml as a status view.

Idea-evaluation pipeline v1 (card OPS-2448). This is the "what are we
exploring?" answer — run it in sweeps, at session start, or on demand:

  python3 scripts/idea-status.py            # human table
  python3 scripts/idea-status.py --json     # machine-readable
  python3 scripts/idea-status.py --check    # exit 1 if parked-past-due
                                            # items exist (sweep hook)

Renders:
  - stage x domain matrix with idea ids
  - parked list with revisit_after; PAST DUE flags items whose revisit
    date has passed (the OPS-2408 "waiting-on-time ideas die" guard)
  - experiment counts per family: declared totals from the register plus
    observed screens-harness runs (experiments/gold-thb-usd-causality/
    screens/runs/*.json) for FDR-style disclosure
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
REGISTER = REPO / "docs/ssot/idea-register.yml"
RUNS_DIR = (REPO / "experiments" / "gold-thb-usd-causality" /
            "screens" / "runs")

STAGE_ORDER = ["captured", "data-audit", "screening", "verdict-survives",
               "verdict-dead", "parked", "ledger", "promoted", "retired"]


def load_register():
    if not REGISTER.exists():
        return {}
    return yaml.safe_load(REGISTER.read_text()) or {}


def parse_revisit(value):
    """Return (kind, date|None, label). kind: date|trigger|none."""
    if not value:
        return "none", None, ""
    s = str(value).strip().strip("'\"")
    m = re.match(r"^(\d{4})-(\d{2})", s)
    if m:
        try:
            return "date", date(int(m.group(1)), int(m.group(2)), 1), s
        except ValueError:
            pass
    return "trigger", None, s


def observed_runs():
    """family -> count of screens/runs/*.json records."""
    counts = {}
    if not RUNS_DIR.is_dir():
        return counts
    for p in RUNS_DIR.glob("*.json"):
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        fam = d.get("family") or "_unfiled"
        counts[fam] = counts.get(fam, 0) + 1
    return counts


REQUIRED_IDEA_FIELDS = ("id", "idea", "domain", "source", "stage",
                        "hypothesis", "updated")
VALID_STAGES = set(STAGE_ORDER)
VALID_SOURCES = {"chat", "voice", "card"}


def schema_warnings(ideas, stages_declared):
    """Register schema check — required fields + enum membership."""
    warns = []
    valid = set(stages_declared or STAGE_ORDER)
    seen = set()
    for i, it in enumerate(ideas):
        if not isinstance(it, dict):
            warns.append(f"ideas[{i}]: not a mapping")
            continue
        iid = it.get("id") or f"#{i}"
        for k in REQUIRED_IDEA_FIELDS:
            if it.get(k) in (None, ""):
                warns.append(f"{iid}: missing required field {k!r}")
        if iid in seen:
            warns.append(f"{iid}: duplicate id")
        seen.add(iid)
        if it.get("stage") and it["stage"] not in valid:
            warns.append(f"{iid}: stage {it['stage']!r} not in "
                         f"stages enum {sorted(valid)}")
        if it.get("source") and it["source"] not in VALID_SOURCES:
            warns.append(f"{iid}: source {it['source']!r} not in "
                         f"{sorted(VALID_SOURCES)}")
        if (it.get("stage") == "parked"
                and not it.get("revisit_after")):
            warns.append(f"{iid}: parked without revisit_after — "
                         "waiting-on-time ideas die (OPS-2408)")
    return warns


def build_view():
    reg = load_register()
    ideas = reg.get("ideas") or []
    today = date.today()
    warnings = schema_warnings(ideas, reg.get("stages"))

    # stage x domain matrix
    domains = sorted({i.get("domain") or "?" for i in ideas})
    matrix = {s: {d: [] for d in domains} for s in STAGE_ORDER}
    for it in ideas:
        matrix.setdefault(it.get("stage") or "captured",
                          {d: [] for d in domains})
        matrix[it.get("stage") or "captured"][it.get("domain") or "?"] \
            .append(it.get("id"))

    # parked view
    parked = []
    for it in ideas:
        if (it.get("stage") or "") != "parked":
            continue
        kind, d, label = parse_revisit(it.get("revisit_after"))
        state = "waiting"
        if kind == "date" and d and d < today:
            state = "PAST DUE"
        elif kind == "date" and d:
            state = f"due {d.isoformat()}"
        elif kind == "trigger":
            state = label if label.lower().startswith("on") \
                else f"on: {label}"
        parked.append({"id": it.get("id"), "idea": it.get("idea"),
                       "revisit_after": it.get("revisit_after"),
                       "state": state})

    # experiment counts
    declared = reg.get("experiment_counts") or {}
    observed = observed_runs()
    families = sorted(set(declared) | set(observed))
    counts = []
    for fam in families:
        d = declared.get(fam) or {}
        counts.append({
            "family": fam,
            "tests_declared": d.get("tests"),
            "approx": bool(d.get("approx")),
            "basis": d.get("basis") or "",
            "harness_runs": observed.get(fam, 0),
        })

    return {"updated": reg.get("updated"), "n_ideas": len(ideas),
            "domains": domains, "matrix": matrix, "parked": parked,
            "experiment_counts": counts, "warnings": warnings,
            "today": today.isoformat()}


def fmt(view):
    out = [f"IDEA REGISTER — updated {view['updated']} — "
           f"{view['n_ideas']} ideas — {view['today']}", ""]
    if view.get("warnings"):
        out.append("SCHEMA WARNINGS:")
        out += [f"  ! {w}" for w in view["warnings"]]
        out.append("")
    # matrix
    domains = view["domains"]
    hdr = "stage".ljust(18) + "".join(d.ljust(10) for d in domains)
    out.append(hdr.rstrip())
    for stage in STAGE_ORDER:
        row = matrix_row = view["matrix"].get(stage) or {}
        cells = []
        any_cell = False
        for d in domains:
            ids = row.get(d) or []
            if ids:
                any_cell = True
                cells.append(f"{len(ids)}")
            else:
                cells.append(".")
        if any_cell:
            out.append(stage.ljust(18) + "".join(
                c.ljust(10) for c in cells).rstrip())
    out.append("")
    # detail per non-empty stage
    for stage in STAGE_ORDER:
        row = view["matrix"].get(stage) or {}
        items = [(d, i) for d in domains for i in (row.get(d) or [])]
        if not items:
            continue
        out.append(f"{stage}:")
        for d, i in items:
            out.append(f"  {i}  ({d})")
    out.append("")

    # parked
    out.append("PARKED:")
    if not view["parked"]:
        out.append("  (none)")
    for p in view["parked"]:
        flag = "  <<< PAST DUE" if p["state"] == "PAST DUE" else ""
        rev = p["revisit_after"]
        shown = p["state"] if str(rev) == p["state"] \
            else f"{rev} ({p['state']})"
        out.append(f"  {p['id']} — revisit {shown}{flag}")
        out.append(f"      {p['idea'][:110]}")
    out.append("")

    # experiment counts
    out.append("EXPERIMENT COUNTS (FDR disclosure):")
    if not view["experiment_counts"]:
        out.append("  (none declared)")
    for c in view["experiment_counts"]:
        t = c["tests_declared"]
        tstr = "?" if t is None else str(t) + ("~" if c["approx"] else "")
        runs = c["harness_runs"]
        runstr = f" +{runs} harness run{'s' if runs != 1 else ''}" \
            if runs else ""
        noun = "test" if t == 1 else "tests"
        out.append(f"  {c['family']}: {tstr} {noun}{runstr}"
                   + (f"  — {c['basis']}" if c["basis"] else ""))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when any parked idea is past due")
    a = ap.parse_args()
    view = build_view()
    if a.json:
        print(json.dumps(view, indent=2, default=str))
    else:
        print(fmt(view))
    if a.check:
        return 1 if any(p["state"] == "PAST DUE"
                        for p in view["parked"]) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
