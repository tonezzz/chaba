#!/usr/bin/env python3
"""Build OPS-2697 catalog v2 — BOI approvals as sector-basket events.

Input:  ~/gold-eval/forecast/event_contracts/boi_candidates.jsonl
        (extract_boi_events.py output — OSOS E-NEWS titles, 2021→2026)
Map:    hand-curated BOI-id -> beneficiary sectors from
        data/set_pit_sectors.csv (official SET sector codes)
Output: catalog/boi_v2.jsonl — group-format events for analyze_boi.py
        {beneficiary: [...], control: [...]} (+ affected for named tickers)

Only project-level approvals get CARs; aggregate stat releases and
policy/framework headlines are recorded with groups={} (skipped by the
analyzer) so the catalog stays a complete audit trail.
"""
import csv, json, os

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if not os.path.isdir(os.path.join(DATA, "set_pit_stocks")):
    DATA = os.path.expanduser(
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
CAND = os.path.expanduser(
    "~/gold-eval/forecast/event_contracts/boi_candidates.jsonl")
SECTORS_CSV = os.path.join(DATA, "set_pit_sectors.csv")
PIT_DIR = os.path.join(DATA, "set_pit_stocks")
OUT = os.path.join(ROOT, "catalog", "boi_v2.jsonl")

# BOI-id -> (note, [beneficiary sector codes], [affected tickers])
PROJECT_MAP = {
    "BOI-1227": ("biotech projects 2.4B baht", ["HELTH"], []),
    "BOI-1232": ("NatureWorks PLA plant 15B baht", ["PKG"], []),
    "BOI-1332": ("Foxconn-PTT EV venture US$6.2bn + battery",
                 ["AUTO"], ["PTT"]),
    "BOI-1503": ("Changan RHD EV production base 9.8B baht",
                 ["AUTO"], []),
    "BOI-1718": ("USD1.1bn EV + renewable + data centers + travel",
                 ["AUTO", "ENERG", "PROP"], []),
    "BOI-1783": ("USD535M sustainable aviation fuel + logistics",
                 ["TRANS", "ENERG"], []),
    "BOI-2045": ("Hyundai BEV assembly + batteries",
                 ["AUTO"], []),
    "BOI-2047": ("JV incentives automotive parts",
                 ["AUTO"], []),
    "BOI-2084": ("Haier USD400M smart air conditioners export",
                 ["CONS"], []),
    "BOI-2140": ("Foxsemicon semi subsidiary 10.5B baht",
                 ["ETRON"], ["PTT"]),
    "BOI-2163": ("US$5bn incl TikTok data hosting",
                 ["PROP", "ICT"], []),
    "BOI-2168": ("Mazda 5B baht EV compact SUV hub",
                 ["AUTO"], []),
    "BOI-2185": ("Sunwoda USD1bn+ EV battery cells",
                 ["AUTO"], []),
    "BOI-2187": ("200B baht rail + digital infrastructure",
                 ["TRANS", "ICT"], []),
    "BOI-2269": ("Homa Appliances 2.96B baht smart refrigerators",
                 ["CONS"], []),
    "BOI-2386": ("USD29B data center investment wave",
                 ["PROP"], []),
    "BOI-2418": ("USD1.99B AI + advanced electronics",
                 ["ETRON", "ICT"], []),
    "BOI-2420": ("Nestle USD688M AI coffee hub",
                 ["FOOD"], []),
}
DROP_DUP = {"BOI-1785"}   # identical title/date to BOI-1783


def load_sectors():
    """symbol -> sector code, restricted to names with PIT prices."""
    priced = {t[:-4] for t in os.listdir(PIT_DIR) if t.endswith(".csv")}
    sec = {}
    with open(SECTORS_CSV) as f:
        for r in csv.DictReader(f):
            s = (r.get("symbol") or "").strip().upper()
            c = (r.get("sector") or "").strip().upper()
            if s in priced and c and c != "UNKNOWN":
                sec[s] = c
    return sec


def main():
    sec = load_sectors()
    by_sector = {}
    for s, c in sec.items():
        by_sector.setdefault(c, []).append(s)
    universe = sorted(sec)
    rows = []
    for line in open(CAND):
        e = json.loads(line)
        eid = e.get("id", "")
        if eid in DROP_DUP:
            continue
        rec = {
            "id": "BOI2-" + eid.split("-", 1)[1],
            "date": e.get("date", ""),
            "type": "boi_approval",
            "title": e.get("title", ""),
            "source": "osos.boi.go.th",
            "groups": {},
        }
        if eid in PROJECT_MAP:
            note, sectors, affected = PROJECT_MAP[eid]
            ben_syms = sorted({t for c in sectors
                               for t in by_sector.get(c, [])})
            control = [t for t in universe if t not in ben_syms]
            rec["groups"] = {"beneficiary": ben_syms,
                             "control": control}
            if affected:
                rec["groups"]["affected"] = affected
            rec["map_note"] = note
            rec["sectors"] = sectors
        rows.append(rec)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    n_car = sum(1 for r in rows if r["groups"])
    print(f"wrote {len(rows)} events ({n_car} with CAR groups) -> {OUT}")
    for r in rows:
        if r["groups"]:
            print(" ", r["id"], r["date"], r.get("sectors"),
                  "ben_n=", len(r["groups"]["beneficiary"]))


if __name__ == "__main__":
    main()
