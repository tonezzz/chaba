#!/usr/bin/env python3
"""dead-tools.py — NestTools dead-tools report + per-lane subset proposal.

Card nesttools-dead-tools-pruning (ref OPS-1925). Consumes the parity
scorecard utilization census (reports/nesttools-parity/<date>.json —
ada call-logs jsonl, ada-control calls.jsonl, devin sessions.db /
tool-calls.jsonl) and the canonical catalog (ssot.tools.yml) to answer:
which declared tools did ZERO lanes actually call in the window?

Per telemetry lane, zero-call canonical rows are split into:

  fleet_dead    — zero observed calls on EVERY lane with telemetry
                  (retire/archive candidates)
  lane_subset   — called on some lanes but not this one (subset
                  candidates — the lane may legitimately not need it)

Rows that WERE called but show failures are reported separately as
`reliability` — a different card's problem, not a pruning signal.

Output is a PROPOSAL, never an edit:

  per lane: core subset = actually-used rows + keep-despite-zero rows
           (owner_only emergency tools, mutates rows, ada-voice hot
           full-schema decls) vs extended opt-in list (zero-call,
           non-keep). Pruning requires per-lane human/agent sign-off;
           this script only quantifies.

Token estimate (ada lanes): the live wire declaration size per tool is
probed on idc03 (realtime_provider builtin decls + tools.d DECLARATION
dicts, lazy-schema skeleton applied, FULL_SCHEMA_TOOLS kept whole) and
priced at ~chars/4. ada-dev shares the same decl source on tony-omen.

Telemetry gap (documented in the report): devin MCP calls ride the
mcp_call_tool meta-tool and are not separately metered — devin
utilization is a FLOOR, its zero-call list overstates dead tools.

Usage:
  dead-tools.py [--date YYYY-MM-DD] [--scorecard PATH]
                [--refresh-util] [--window-days N] [--lanes a,b]
                [--publish] [--json-only]

Outputs reports/nesttools-parity/dead-tools-<date>.{json,md}.
--publish rides the board-api /publish sink (Reports: wiki + board).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
TOOLS_YML = REPO / "docs/ssot/infrastructure/ssot.tools.yml"
OUT_DIR = REPO / "reports/nesttools-parity"
BOARD_API = "https://idc03.taila0626a.ts.net:10000"
ADA_DECL_HOST = "idc03"
ADA_VOICE = "/home/tony/CascadeProjects/ada-voice/backend"


def _load_pscore():
    """parity-scorecard.py is hyphenated — load it as a module."""
    spec = importlib.util.spec_from_file_location(
        "parity_scorecard", Path(__file__).with_name("parity-scorecard.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PSCORE = _load_pscore()


# ------------------------------------------------------- telemetry ingest

def latest_scorecard() -> Path | None:
    cands = sorted(p for p in OUT_DIR.glob("[0-9]*.json"))
    return cands[-1] if cands else None


def lane_observed(util_lane: dict, lane: str,
                  smap: dict[str, str]) -> tuple[dict, dict, list]:
    """(calls, failures, unmapped_names) best-guess canonical->count.

    ada lanes emit by_canonical (already canonical). devin emits
    by_tool / standard.by_tool of as-called names resolved through
    surfaces.<lane>; names that resolve to nothing keep their raw name
    and are dropped by the caller's catalog filter into `unmapped` —
    builtin devin tools (exec/read/...) and the mcp_call_tool
    meta-tool land there, which is the documented telemetry floor."""
    calls: dict[str, int] = {}
    fails: dict[str, int] = {}
    unmapped: list[str] = []
    lane_map = smap.get(lane, {})

    def add(dst: dict, name: str, n, already_canon: bool) -> None:
        if name.startswith("unmapped:"):
            unmapped.append(name.split(":", 1)[1])
            return
        canon = name if already_canon else lane_map.get(name, name)
        dst[canon] = dst.get(canon, 0) + int(n or 0)

    if "by_canonical" in util_lane:
        for k, v in (util_lane.get("by_canonical") or {}).items():
            add(calls, k, v, True)
        for k, v in (util_lane.get("failures") or {}).items():
            add(fails, k, v, True)
    else:
        std = util_lane.get("standard") or {}
        src = std.get("by_tool") or util_lane.get("by_tool") or {}
        fail_src = (std.get("failures") if std.get("by_tool")
                    else util_lane.get("failures")) or {}
        for k, v in src.items():
            add(calls, k, v, False)
        for k, v in fail_src.items():
            add(fails, k, v, False)
    return calls, fails, unmapped


# --------------------------------------------------------- ada decl sizes

_DECL_SIZE_REMOTE = r'''
import ast, json, re, sys

ADA = "/home/tony/CascadeProjects/ada-voice/backend"
RP = ADA + "/realtime_provider.py"
src = open(RP).read()
tree = ast.parse(src)

def lit(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None

# FULL_SCHEMA_TOOLS hot set (kept whole on the wire)
m = re.search(r"FULL_SCHEMA_TOOLS\s*=\s*frozenset\(\{(.*?)\}\)", src, re.S)
hot = set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"', m.group(1))) if m else set()

guest_spans = []
for node in tree.body:
    tgts = node.targets if isinstance(node, ast.Assign) else \
        [node.target] if isinstance(node, ast.AnnAssign) else []
    if any(getattr(t, "id", "") == "CHABA_DECLARATIONS" for t in tgts):
        guest_spans.append((node.lineno, node.end_lineno or node.lineno))

decls = {}
for node in ast.walk(tree):
    if not isinstance(node, ast.Dict):
        continue
    name = desc = params = None
    for k, v in zip(node.keys, node.values):
        key, val = lit(k), lit(v)
        if key == "name" and isinstance(val, str):
            name = val
        elif key == "description" and isinstance(val, str):
            desc = val
        elif key in ("parameters", "parameters_json_schema") \
                and isinstance(val, dict):
            params = val
    if not (isinstance(name, str) and isinstance(desc, str)):
        continue
    if any(lo <= node.lineno <= hi for lo, hi in guest_spans):
        continue
    decls[name] = {"description": desc, "parameters": params}
for node in tree.body:
    if isinstance(node, ast.Assign) and any(
            getattr(t, "id", "") == "CAMERA_DECLARATION"
            for t in node.targets):
        d = lit(node.value)
        if isinstance(d, dict) and d.get("name"):
            decls[d["name"]] = {
                "description": str(d.get("description", "")),
                "parameters": d.get("parameters")
                or d.get("parameters_json_schema")}

import pathlib
for p in sorted(pathlib.Path(ADA + "/tools.d").glob("*.py")):
    try:
        t2 = ast.parse(p.read_text())
    except Exception:
        continue
    for node in t2.body:
        tgts = node.targets if isinstance(node, ast.Assign) else \
            [node.target] if isinstance(node, ast.AnnAssign) else []
        if not any(getattr(t, "id", "") == "DECLARATION" for t in tgts):
            continue
        try:
            d = ast.literal_eval(node.value)
        except Exception:
            d = None
        if isinstance(d, dict) and d.get("name"):
            decls[d["name"]] = {
                "description": str(d.get("description", "")),
                "parameters": d.get("parameters")
                or d.get("parameters_json_schema")}

def lazy(schema):
    props = (schema or {}).get("properties")
    out = {"type": "object",
           "properties": ({str(k): {} for k in props}
                          if isinstance(props, dict) else {})}
    req = (schema or {}).get("required")
    if isinstance(req, list) and req:
        out["required"] = [str(k) for k in req]
    return out

sizes = {}
for name, d in decls.items():
    params = d.get("parameters")
    if name not in hot and isinstance(params, dict):
        params = lazy(params)
    wire = {"name": name, "description": d.get("description", ""),
            "parameters": params or {"type": "object", "properties": {}}}
    sizes[name] = {"chars": len(json.dumps(wire, separators=(",", ":"))),
                   "full_schema": name in hot}
print(json.dumps({"decls": sizes, "hot": sorted(hot)}))
'''


def ada_decl_sizes() -> dict:
    """decl-name -> {chars, full_schema} for the ada-voice wire surface.
    Best-effort: returns {} on probe failure (estimate section omitted)."""
    try:
        rc, out = PSCORE.ssh_python(ADA_DECL_HOST, _DECL_SIZE_REMOTE,
                                    timeout=90)
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(out[out.index("{"):])
        return obj.get("decls") or {}
    except Exception:
        return {}


# ------------------------------------------------------------- analysis

def _keep_reasons(row: dict, lane: str, hot: set[str]) -> list[str]:
    reasons = []
    if row.get("policy") == "owner_only":
        reasons.append("owner_only — emergency/rare-by-design, "
                       "zero calls proves nothing")
    if row.get("mutates"):
        reasons.append("mutates — rare-but-critical state change")
    if lane in ("ada-voice", "ada-dev") and row["name"] in hot:
        reasons.append("hot full-schema decl — prompt-hot path")
    return reasons


def analyze(catalog: dict, utilization: dict, window_days: int,
            date: str, decl_sizes: dict | None = None,
            lanes_filter: list[str] | None = None) -> dict:
    smap = PSCORE.surface_maps(catalog)
    declared = PSCORE.lane_declared(catalog)
    rowmap = {r["name"]: r for r in catalog.get("tools", [])}
    decl_sizes = decl_sizes or {}
    hot = {n for n, s in decl_sizes.items() if s.get("full_schema")}

    # per-lane observed census
    per_lane: dict[str, dict] = {}
    fleet_calls: Counter = Counter()
    telemetry_lanes = []
    for lane, util in utilization.items():
        if lanes_filter and lane not in lanes_filter:
            continue
        calls, fails, unmapped = lane_observed(util, lane, smap)
        # drop non-catalog noise (devin builtin names etc.) from calls
        canon_calls = {k: v for k, v in calls.items()
                       if k in rowmap}
        canon_fails = {k: v for k, v in fails.items() if k in rowmap}
        unmapped += sorted(k for k in calls if k not in rowmap
                           and not k.startswith("unmapped:"))
        has_data = bool(canon_calls) or "by_canonical" in util \
            or "by_tool" in util or "standard" in util
        if not has_data:
            continue
        telemetry_lanes.append(lane)
        per_lane[lane] = {"calls": canon_calls, "failures": canon_fails,
                          "unmapped": sorted(set(unmapped))}
        fleet_calls.update(canon_calls)

    lanes_out = {}
    for lane in telemetry_lanes:
        obs = per_lane[lane]["calls"]
        fails = per_lane[lane]["failures"]
        decl = declared.get(lane, set())
        zero = sorted(decl - set(obs))
        fleet_dead, subset, keep = [], [], []
        for name in zero:
            row = rowmap.get(name, {})
            reasons = _keep_reasons(row, lane, hot)
            entry = {"row": name, "policy": row.get("policy"),
                     "kind": row.get("kind")}
            if fleet_calls.get(name, 0) == 0:
                entry["class"] = "fleet_dead"
                fleet_dead.append(entry)
            else:
                entry["class"] = "lane_subset"
                entry["calls_elsewhere"] = fleet_calls.get(name, 0)
                subset.append(entry)
            if reasons:
                entry["keep"] = reasons
                keep.append(entry)
        # reliability: called AND failing — different card's problem
        reliability = [
            {"row": n, "calls": obs[n], "failures": fails.get(n, 0)}
            for n in sorted(obs)
            if fails.get(n, 0) > 0
        ]
        reliability.sort(key=lambda r: -r["failures"])
        # proposal: core = used + keep-despite-zero; opt-in = the rest
        keep_names = {e["row"] for e in keep}
        core = sorted(set(obs) | keep_names)
        opt_in = sorted(set(zero) - keep_names)
        # token estimate for ada lanes: decl wire chars/4 over the
        # canonical row's exposed surface names on that lane
        token = None
        if lane in ("ada-voice", "ada-dev") and decl_sizes:
            inv = {}
            for r in catalog.get("tools", []):
                for part in re.split(r"[+,\s]+",
                                     str((r.get("surfaces") or {})
                                         .get(lane, ""))):
                    if part:
                        inv.setdefault(r["name"], []).append(part)
            removed_chars = 0
            per_tool = []
            for name in opt_in:
                chars = sum(decl_sizes.get(s, {}).get("chars", 0)
                            for s in inv.get(name, []))
                if chars:
                    per_tool.append({"row": name, "decl_chars": chars,
                                     "est_tokens": round(chars / 4)})
                    removed_chars += chars
            token = {"basis": "live wire decl chars/4 (lazy schemas "
                              "applied, hot set whole)",
                     "removed_decl_chars": removed_chars,
                     "est_tokens_saved": round(removed_chars / 4),
                     "per_tool": per_tool}
        lanes_out[lane] = {
            "declared": len(decl), "observed": len(obs),
            "total_calls": sum(obs.values()),
            "telemetry_floor": lane == "devin",
            "zero_call": len(zero),
            "fleet_dead": fleet_dead, "lane_subset": subset,
            "keep_despite_zero": keep,
            "reliability": reliability[:20],
            "proposal": {"core": core, "extended_opt_in": opt_in,
                         "token_estimate": token},
            "unmapped_count": len(per_lane[lane]["unmapped"]),
            "unmapped_names": per_lane[lane]["unmapped"][:20],
        }

    # fleet-level dead rows: declared somewhere, zero calls everywhere
    all_declared = set().union(*declared.values()) if declared else set()
    fleet_dead_rows = sorted(n for n in all_declared
                             if fleet_calls.get(n, 0) == 0
                             and n in rowmap)
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "date": date, "window_days": window_days,
        "card": "nesttools-dead-tools-pruning",
        "source_scorecard": None,  # filled by caller
        "telemetry_lanes": telemetry_lanes,
        "fleet_dead_rows": fleet_dead_rows,
        "lanes": lanes_out,
        "telemetry_gaps": [
            "devin MCP calls ride the mcp_call_tool meta-tool and are not "
            "separately metered — devin utilization is a FLOOR; its "
            "zero-call list overstates dead tools (builtin exec/read/"
            "grep etc. also land unmapped).",
            "ada-dev call-logs on tony-omen are shared with ada-kk-dev — "
            "per-lane split needs session->lane attribution.",
            "ada-voice-guest shares the ada-voice call-log stream; "
            "antigravity has no configured MCP surfaces — neither has "
            "an independent census.",
            "ada_render_video bypasses session call-logs (direct "
            "/api/tools/call) — render calls undercount.",
        ],
        "signoff": "PROPOSAL ONLY — no manifest/surface edits. Pruning "
                   "is a follow-up card per lane after human/agent "
                   "sign-off; keep_despite_zero rows are explicit "
                   "rare-but-critical candidates, not prune targets.",
    }


# ------------------------------------------------------------ rendering

def _wt_table(headers, rows):
    out = ["{| class=wikitable", "|-", "! " + " !! ".join(headers)]
    for r in rows:
        out.append("|-")
        out.append("| " + " || ".join(str(c) for c in r))
    out.append("|}")
    return "\n".join(out)


def render_markdown(doc: dict) -> str:
    L = [f"# NestTools dead-tools report — {doc['date']}",
         "",
         f"Card `nesttools-dead-tools-pruning` · window: "
         f"{doc['window_days']}d · telemetry lanes: "
         f"{', '.join(doc['telemetry_lanes'])}",
         "",
         "> PROPOSAL ONLY — no pruning applied. Per-lane sign-off "
         "required before any manifest/surface edit; pruning itself "
         "is a follow-up card per lane.",
         ""]
    L.append("## Fleet-dead rows (zero calls on every lane)")
    L.append("")
    fd = doc["fleet_dead_rows"]
    L.append(f"_{len(fd)} canonical rows never called in the window._")
    L.append("")
    if fd:
        L.append(", ".join(f"`{n}`" for n in fd[:40])
                 + (" …" if len(fd) > 40 else ""))
        L.append("")
    for lane, d in doc["lanes"].items():
        L.append(f"## {lane} — {d['observed']}/{d['declared']} tools used, "
                 f"{d['total_calls']} calls")
        L.append("")
        L.append(f"- zero-call rows: **{d['zero_call']}** "
                 f"(fleet-dead {len(d['fleet_dead'])}, "
                 f"lane-subset {len(d['lane_subset'])}, "
                 f"keep-despite-zero {len(d['keep_despite_zero'])})"
                 + (" — ⚠ telemetry floor: MCP calls unmetered, "
                    "zero-call list overstated" if d.get("telemetry_floor")
                    else ""))
        if d.get("unmapped_count"):
            L.append(f"- unmapped as-called names (not catalog rows): "
                     f"{d['unmapped_count']}")
        rel = d.get("reliability") or []
        if rel:
            L.append(f"- reliability (called but failing — separate "
                     f"card): {', '.join(f'`{r['row']}` {r['failures']}/'
                                        f"{r['calls']}" for r in rel[:8])}")
        prop = d["proposal"]
        L.append(f"- proposal: **core {len(prop['core'])}** / "
                 f"**extended opt-in {len(prop['extended_opt_in'])}**")
        tok = prop.get("token_estimate")
        if tok:
            L.append(f"- token estimate: removing the opt-in set drops "
                     f"~{tok['est_tokens_saved']} prompt tokens/turn "
                     f"({tok['removed_decl_chars']} decl chars, "
                     f"{tok['basis']})")
        if d["keep_despite_zero"]:
            L.append("- keep despite zero calls:")
            for e in d["keep_despite_zero"]:
                L.append(f"  - `{e['row']}` ({e['class']}): "
                         + "; ".join(e["keep"]))
        L.append("")
    L.append("## Telemetry gaps")
    L.append("")
    for g in doc["telemetry_gaps"]:
        L.append(f"- {g}")
    L.append("")
    return "\n".join(L) + "\n"


def render_wikitext(doc: dict) -> str:
    L = [f"NestTools dead-tools report — {doc['date']}", ""]
    L.append(f"Window {doc['window_days']}d · telemetry lanes: "
             + ", ".join(doc["telemetry_lanes"]) + " · "
             "<small>PROPOSAL ONLY — per-lane sign-off required</small>")
    L.append("")
    L.append(f"Fleet-dead rows (zero calls everywhere): "
             f"'''{len(doc['fleet_dead_rows'])}'''")
    rows = []
    for lane, d in doc["lanes"].items():
        prop = d["proposal"]
        tok = prop.get("token_estimate") or {}
        rows.append([lane, f"{d['observed']}/{d['declared']}",
                     d["zero_call"], len(d["fleet_dead"]),
                     len(d["lane_subset"]), len(d["keep_despite_zero"]),
                     len(prop["core"]), len(prop["extended_opt_in"]),
                     tok.get("est_tokens_saved", "—")])
    L.append(_wt_table(
        ["lane", "used/declared", "zero-call", "fleet-dead",
         "lane-subset", "keep", "core", "opt-in", "~tok saved"], rows))
    L.append("")
    for lane, d in doc["lanes"].items():
        if d["keep_despite_zero"]:
            names = ", ".join(f"<code>{e['row']}</code>"
                              for e in d["keep_despite_zero"][:15])
            L.append(f"* {lane} keep-despite-zero: {names}")
    L.append("")
    L.append("<small>Full detail: reports/nesttools-parity/"
             f"dead-tools-{doc['date']}.{{json,md}} · producer "
             "scripts/nesttools/dead-tools.py</small>")
    return "\n".join(L) + "\n"


def publish(doc: dict) -> dict:
    payload = {
        "kind": "report",
        "title": f"NestTools dead-tools {doc['date']}",
        "source": "nesttools-dead-tools",
        "from": "nesttools-dead-tools",
        "body": render_wikitext(doc),
        "card": "nesttools-dead-tools-pruning",
        "visibility": "private",
        "confidence": "observed",
        "sinks": ["wiki-reports", "board"],
        "idempotency_key": f"nesttools-dead-tools-{doc['date']}",
        "meta": {
            "wiki_title": "Reports:NestTools-Dead-Tools",
            "report_type": "nesttools-dead-tools",
            "period": doc["date"],
            "format": "wikitext",
            "status": "current",
            "updated": doc["date"],
            "source_key": "nesttools-dead-tools",
        },
    }
    res = PSCORE.http_json("POST", f"{BOARD_API}/publish", payload,
                           timeout=60)
    if not res.get("ok") and res.get("http", 0) >= 400:
        return {"error": f"HTTP {res.get('http')}",
                "body": str(res.get("body"))[:300]}
    body = res.get("body") or {}
    return {"event_id": body.get("event_id"),
            "deduped": body.get("deduped"),
            "receipts": body.get("receipts") or {}}


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--scorecard", default=None,
                    help="scorecard JSON path (default: newest in "
                         "reports/nesttools-parity/)")
    ap.add_argument("--refresh-util", action="store_true",
                    help="re-run the utilization census instead of "
                         "reading the scorecard's stored census")
    ap.add_argument("--window-days", type=int, default=14)
    ap.add_argument("--lanes", default=None)
    ap.add_argument("--no-decl-sizes", action="store_true",
                    help="skip the ada-voice decl-size probe")
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()

    catalog = yaml.safe_load(TOOLS_YML.read_text())
    sc_path = Path(args.scorecard) if args.scorecard else latest_scorecard()
    if not sc_path or not sc_path.exists():
        print(f"[!] no scorecard JSON found — pass --scorecard",
              file=sys.stderr)
        return 1
    scorecard = json.loads(sc_path.read_text())
    utilization = scorecard.get("utilization") or {}
    window_days = args.window_days or scorecard.get("window_days", 14)

    lanes_filter = ([l.strip() for l in args.lanes.split(",") if l.strip()]
                    if args.lanes else None)

    if args.refresh_util:
        lanes = lanes_filter or [l for l in utilization
                                 if l not in ("ada-voice-guest",
                                              "antigravity")]
        print(f"[*] refreshing utilization for {lanes} …", flush=True)
        utilization = PSCORE.run_utilization(lanes, window_days, catalog)

    decl_sizes = {} if args.no_decl_sizes else ada_decl_sizes()
    if decl_sizes:
        print(f"[*] ada decl sizes: {len(decl_sizes)} decls probed")
    else:
        print("[!] decl-size probe failed — token estimates omitted")

    doc = analyze(catalog, utilization, window_days, args.date,
                  decl_sizes=decl_sizes, lanes_filter=lanes_filter)
    doc["source_scorecard"] = str(sc_path)
    doc["source_scorecard_date"] = scorecard.get("generated_at")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"dead-tools-{args.date}.json").write_text(
        json.dumps(doc, indent=2, ensure_ascii=False, default=str))
    (OUT_DIR / f"dead-tools-{args.date}.md").write_text(render_markdown(doc))
    print(f"[+] wrote {OUT_DIR}/dead-tools-{args.date}.{{json,md}}")

    for lane, d in doc["lanes"].items():
        tok = (d["proposal"].get("token_estimate") or {})
        print(f"    {lane:18s} zero-call {d['zero_call']:3d} "
              f"(fleet {len(d['fleet_dead'])}, subset "
              f"{len(d['lane_subset'])}, keep {len(d['keep_despite_zero'])})"
              + (f"  ~{tok.get('est_tokens_saved')} tok saved"
                 if tok.get("est_tokens_saved") else ""))

    if args.publish:
        res = publish(doc)
        print(f"[*] publish: {json.dumps(res, default=str)[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
