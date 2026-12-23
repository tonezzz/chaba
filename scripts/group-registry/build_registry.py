#!/usr/bin/env python3
"""build_registry.py — merge the curated seed (groups.seed.yaml) with the
SET major-shareholder harvest cache into the canonical group registry.

Inputs (all under data/group-registry/, gitignored cache):
  universe.json              coverage universe (SET100 + VI top-80)
  set-api/<T>.json           shareholder + board snapshots
  set-api/<T>.info.json      nameEN/nameTH/sector/mcap

Outputs (committed):
  docs/ssot/trading/groups.yaml    canonical registry (schema v1)
  docs/ssot/trading/groups.json    same content, JSON mirror
  docs/reports/group-registry-<date>.json   coverage stats consumed by
                                   the .md report

Matching: holder names from the filing are normalized (lowercase,
spaces/punctuation stripped, corporate suffixes removed) and matched
against each group's `aliases`. Every alias hit on a member's filing
becomes a verified edge {holder, held, pct, source, date}. A ticker may
hold `associate` memberships in several groups but exactly one
parent/subsidiary/sibling/jv membership — coverage counts canonical
membership only.

Usage:
  python3 scripts/group-registry/build_registry.py [--date 2026-12-15]
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "group-registry"
API = DATA / "set-api"
SEED = Path(__file__).resolve().parent / "groups.seed.yaml"
OUT_YAML = ROOT / "docs" / "ssot" / "trading" / "groups.yaml"
OUT_JSON = ROOT / "docs" / "ssot" / "trading" / "groups.json"
REPORT_DIR = ROOT / "docs" / "reports"

SUFFIXES = re.compile(
    r"(public company limited|company limited|pcl|inc\.?|ltd\.?|co\.,?\s*ltd\.?|"
    r"บริษัท|จำกัด|มหาชน|จำกัด\s*\(มหาชน\))")

_CTRL_STOPWORDS = {
    "diffuse", "institutional", "widely", "unknown", "none", "n/a",
    "thai nvdr", "nvdr", "the", "and", "or", "of", "for", "with",
    "family", "group", "holding", "company", "limited", "public",
    "controller", "control", "see", "note", "via", "per", "filing",
}


def norm(s: str) -> str:
    """Aggressive normalize for Thai/English holder-name matching."""
    s = (s or "").lower()
    s = SUFFIXES.sub(" ", s)
    s = re.sub(r"[^a-z0-9ก-๙]+", "", s)
    return s


def alias_match(holder_norm: str, alias_norm: str) -> bool:
    if not holder_norm or not alias_norm:
        return False
    if holder_norm == alias_norm:
        return True
    # substring only for reasonably distinctive names
    if len(alias_norm) >= 8 and alias_norm in holder_norm:
        return True
    if len(holder_norm) >= 8 and holder_norm in alias_norm:
        return True
    return False


def load_harvest(ticker: str):
    f = API / f"{ticker}.json"
    if not f.exists():
        return None
    return json.loads(f.read_text())


def info(ticker: str):
    f = API / f"{ticker}.info.json"
    if f.exists():
        return (json.loads(f.read_text()).get("info") or {})
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    a = ap.parse_args()

    seed = yaml.safe_load(SEED.read_text())
    universe = json.loads((DATA / "universe.json").read_text())
    uni = universe["universe"]

    # ---- harvest index -------------------------------------------------
    holders = {}   # ticker -> list of {name, pct, isNVDR}
    bookdates = {}
    for t in uni + seed.get("coverage", {}).get("supplemental_tickers", []):
        d = load_harvest(t)
        if not d:
            continue
        sh = d.get("shareholder") or {}
        bookdates[t] = (sh.get("bookCloseDate") or "")[:10]
        holders[t] = [
            {"name": h.get("name") or "",
             "pct": h.get("percentOfShare") or 0.0,
             "nvdr": bool(h.get("isThaiNVDR"))}
            for h in (sh.get("majorShareholders") or [])
        ]

    # ---- alias index ---------------------------------------------------
    # kind: 'group' = curated group alias; 'member_name' = a member's own
    # listed name (indirect exposure — tagged so consumers can filter);
    # 'controller' = controller/person name alias.
    groups = seed["groups"]
    alias_index = []  # (group_idx, alias_norm, raw, kind)
    for gi, g in enumerate(groups):
        for al in g.get("aliases") or []:
            alias_index.append((gi, norm(al), al, "group"))
        cname = (g.get("controller") or {}).get("name")
        if cname:
            for part in re.split(r"[/;(]", cname):
                p = part.strip()
                # skip descriptive fragments ("diffuse — ...", "Thai NVDR")
                if (len(p) >= 4 and not re.search(r"\d|%", p)
                        and p.lower() not in _CTRL_STOPWORDS):
                    alias_index.append((gi, norm(p), p, "controller"))

    # member company names — indirect edges only
    for gi, g in enumerate(groups):
        for m in g.get("members") or []:
            t = str(m["ticker"] if isinstance(m, dict) else m).upper()
            inf = info(t)
            for k in ("nameTH", "nameEN"):
                n = inf.get(k)
                if n:
                    alias_index.append((gi, norm(n), n, "member_name"))

    # ---- edge extraction ----------------------------------------------
    edges = []
    member_of = {}   # ticker -> list of (group_id, role)
    warnings = []
    # own-name set per ticker (self-holdings / treasury lines are noise)
    own_names = {}
    for t in holders:
        inf = info(t)
        own_names[t] = {norm(inf.get("nameTH")), norm(inf.get("nameEN"))}
        own_names[t].discard("")

    # holder-class aliases from the seed's top-level lists — applied ONLY
    # to the group's own member tickers (MOF->AOT belongs to aot, not ptt)
    class_map = {
        "state": seed.get("state_holder_aliases") or [],
        "royal_establishment": seed.get("royal_holder_aliases") or [],
        "foreign_controller": seed.get("foreign_parent_aliases") or [],
    }
    member_tickers = {g["group_id"]: {
        str(m["ticker"] if isinstance(m, dict) else m).upper()
        for m in (g.get("members") or [])} for g in groups}
    class_index = []  # (group_idx, alias_norm, raw, class_kind)
    for gi, g in enumerate(groups):
        ct = g.get("controller_type")
        for al in class_map.get(ct, []):
            class_index.append((gi, norm(al), al, f"{ct}_holder"))

    # group edge_excludes: raw holder-name substrings to skip
    excludes = {g["group_id"]: [norm(x) for x in (g.get("edge_excludes") or [])]
                for g in groups}

    for gi, g in enumerate(groups):
        gid = g["group_id"]
        for m in g.get("members") or []:
            t = m["ticker"] if isinstance(m, dict) else m
            t = str(t).upper()  # YAML 1.1 bool trap: TRUE -> 'TRUE'
            role = (m.get("role") if isinstance(m, dict) else "associate") or "associate"
            member_of.setdefault(t, []).append((gid, role))
        for t, hs in holders.items():
            member_set = member_tickers.get(gid, set())
            for h in hs:
                hn = norm(h["name"])
                if hn in own_names.get(t, set()):
                    continue  # self-holding
                # holder-class edges: members only
                if t in member_set:
                    for gi2, an, raw_alias, kind in class_index:
                        if gi2 != gi:
                            continue
                        if alias_match(hn, an):
                            edges.append({
                                "holder": h["name"], "held": t,
                                "pct": round(h["pct"], 2),
                                "matched_alias": raw_alias, "match": kind,
                                "group": gid,
                                "source": f"SET major-shareholders API ({bookdates.get(t,'?')})",
                                "date": bookdates.get(t),
                                "nvdr_line": h["nvdr"]})
                            break
                for gi2, an, raw_alias, kind in alias_index:
                    if gi2 != gi:
                        continue
                    if any(ex and ex in hn for ex in excludes.get(gid, [])):
                        break
                    if alias_match(hn, an):
                        edges.append({
                            "holder": h["name"],
                            "held": t,
                            "pct": round(h["pct"], 2),
                            "matched_alias": raw_alias,
                            "match": kind,
                            "group": groups[gi2]["group_id"],
                            "source": f"SET major-shareholders API ({bookdates.get(t,'?')})",
                            "date": bookdates.get(t),
                            "nvdr_line": h["nvdr"],
                        })
                        break  # one alias hit per holder per group is enough

    # dedupe edges (same holder->held->group)
    seen = set()
    dedup = []
    for e in edges:
        k = (e["holder"], e["held"], e["group"], e["pct"])
        if k not in seen:
            seen.add(k)
            dedup.append(e)
    edges = dedup

    # canonical membership: prefer parent/subsidiary/sibling/jv over associate
    RANK = {"parent": 0, "subsidiary": 1, "sibling": 2, "jv": 3, "associate": 4}
    canon = {}
    for t, lst in member_of.items():
        canon[t] = sorted(lst, key=lambda x: RANK.get(x[1], 9))[0]

    # ---- assemble canonical groups ------------------------------------
    out_groups = []
    for g in groups:
        gid = g["group_id"]
        members = []
        for m in g.get("members") or []:
            if isinstance(m, str):
                m = {"ticker": m}
            t = str(m["ticker"]).upper()
            inf = info(t)
            members.append({
                "ticker": t,
                "name": inf.get("nameEN") or t,
                "sector": inf.get("sectorName"),
                "role": m.get("role", "associate"),
                "confidence": m.get("confidence", "medium"),
                "note": m.get("note"),
                "in_universe": t in uni,
                "book_close": bookdates.get(t),
            })
        gedges = [e for e in edges if e["group"] == gid]
        out_groups.append({
            "group_id": gid,
            "name": g["name"],
            "controller_type": g["controller_type"],
            "controller": g["controller"],
            "attributes": g.get("attributes") or [],
            "members": members,
            "edges": gedges,
            "notes": g.get("notes"),
            "aliases": g.get("aliases") or [],
        })

    doc = {
        "schema": "chaba.group-registry/v1",
        "version": 1,
        "generated": a.date,
        "generator": "scripts/group-registry/build_registry.py",
        "source": {
            "seed": "scripts/group-registry/groups.seed.yaml",
            "harvest": "data/group-registry/set-api/ (SET major-shareholders + board API, Incapsula-warmed)",
            "universe": "data/group-registry/universe.json",
        },
        "controller_types": [
            "royal_establishment", "state", "family_conglomerate",
            "founder", "foreign_controller", "military_affiliated",
            "widely_held", "mixed",
        ],
        "member_roles": ["parent", "subsidiary", "sibling", "jv", "associate"],
        "groups": out_groups,
    }

    OUT_YAML.parent.mkdir(parents=True, exist_ok=True)
    OUT_YAML.write_text(yaml.safe_dump(doc, allow_unicode=True,
                                       sort_keys=False, width=120))
    OUT_JSON.write_text(json.dumps(doc, indent=1, ensure_ascii=False))

    # ---- coverage ------------------------------------------------------
    grouped = {t for t, (gid, r) in canon.items()
               if r in ("parent", "subsidiary", "sibling", "jv")}
    assoc_only = {t for t, (gid, r) in canon.items() if r == "associate"}
    covered = grouped | assoc_only
    # renamed tickers: stale universe symbols resolve to their canonical
    # successor's group (e.g. THCOM -> GST, renamed 2026-09)
    talias = seed.get("ticker_aliases") or {}
    renamed = {}
    still = []
    for t in [t for t in uni if t not in covered]:
        al = talias.get(t)
        tgt = (al.get("canonical") if isinstance(al, dict) else al) if al else None
        if tgt and tgt in covered:
            renamed[t] = {"canonical": tgt,
                          "note": al.get("note") if isinstance(al, dict) else None}
            covered.add(t)
        else:
            still.append(t)
    unmapped = still
    wh = []
    uncl = []
    for t in unmapped:
        hs = holders.get(t) or []
        top = max(hs, key=lambda h: h["pct"], default=None)
        tpct = top["pct"] if top else 0
        rec = {"ticker": t, "name": (info(t).get("nameEN") or t),
               "top_holder": top["name"] if top else None,
               "top_pct": round(tpct, 2) if top else None,
               "book_close": bookdates.get(t)}
        # honest heuristic: no corporate/individual block >=30% -> widely held
        if tpct and tpct < 30.0:
            wh.append(rec)
        else:
            uncl.append(rec)

    uni_set = set(uni)
    mapped_u = covered & uni_set  # coverage metrics count universe only
    cov = {
        "date": a.date,
        "universe_size": len(uni),
        "set100_size": universe.get("set100") and len(universe["set100"]),
        "vi_top80_size": len(universe.get("vi_top80") or []),
        "groups": len(out_groups),
        "tickers_in_groups": len(mapped_u),
        "canonical_members": len(grouped & uni_set),
        "associate_only": sorted(assoc_only & uni_set),
        "pct_universe_mapped": round(100 * len(mapped_u) / len(uni), 1),
        "pct_universe_canonical": round(100 * len(grouped & uni_set) / len(uni), 1),
        "widely_held_unmapped": wh,
        "unclassified": uncl,
        "renamed_tickers": renamed,
        "no_harvest": [t for t in uni if t not in holders],
        "supplemental": seed.get("coverage", {}).get("supplemental_tickers"),
        "edges_total": len(edges),
    }
    rpath = REPORT_DIR / f"group-registry-{a.date}.json"
    rpath.write_text(json.dumps(cov, indent=1, ensure_ascii=False))

    print(f"groups={len(out_groups)} edges={len(edges)} "
          f"mapped={len(covered)}/{len(uni)} ({cov['pct_universe_mapped']}%) "
          f"canonical={len(grouped)} widely_held_unmapped={len(wh)} "
          f"unclassified={len(uncl)}")
    if uncl:
        print("UNCLASSIFIED:", [r["ticker"] for r in uncl])
    if cov["no_harvest"]:
        print("NO HARVEST:", cov["no_harvest"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
