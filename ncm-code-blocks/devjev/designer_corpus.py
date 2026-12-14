#!/usr/bin/env python3
"""Designer requirement corpus: real pack facts -> designer-style docs.

For each of the 73 real packs (p1s5), write a requirement document from its
measured facts (stage families, resource needs, timeout class, counts) in a
designer voice, with sentence variants chosen deterministically per pack.
The gold block sequence is NEVER written into the text -- only aggregates.

Outputs:
  designer-corpus.jsonl       one record per pack (facts + machine line +
                              paragraph + acceptance criteria + doc markdown)
  designer-corpus/<n>.md      the document, numbered by sorted pack order
                              (pack names are not written: they encode roles)
No network, no secrets.
"""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
PARAM_KEYS = ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok", "timeout_s", "venv")


def fam(seq):
    return Counter(b.split("-")[0] for b in seq)


def pick(rng, options):
    return options[int(rng.integers(len(options)))]


def build(pack, stage_rows):
    stage_rows = sorted(stage_rows, key=lambda r: int(r["id"].split(":stage")[1]))
    seq = [r["gold_block"] for r in stage_rows]
    head = stage_rows[0]["task"].split(". So far:")[0]
    params = stage_rows[0]["gold_params"]
    f = fam(seq)
    rng = np.random.default_rng(int(hashlib.sha256(pack.encode()).hexdigest()[:8], 16))

    n = len(seq)
    nf, ne, npr, nr = f.get("fetch", 0), f.get("emit", 0), f.get("prep", 0), f.get("run", 0)
    needs = [k for k in PARAM_KEYS if k in head]
    tc = head.split("timeout class ")[1].split(";")[0]
    na = int(head.split("artifact count ")[1])
    nfh = int(head.split("fetch count ")[1].split(";")[0])

    opening = pick(rng, [
        f"This pipeline assembles {n} stages.",
        f"The pipeline under review has exactly {n} stages.",
        f"A {n}-stage assembly is expected.",
    ])
    shape = pick(rng, [
        f"The shape is {nf} fetch, {ne} emit, {npr} prep and {nr} run stages.",
        f"Stage families must tally to fetch {nf}, emit {ne}, prep {npr}, run {nr}.",
        f"Counts by family: fetch {nf}, emit {ne}, prep {npr}, run {nr}.",
    ])
    para = (f"{opening} {shape} Resource needs are limited to "
            f"{', '.join(needs) if needs else 'no special keys'}; the timeout class "
            f"is {tc}. The assembly must produce {na} artifact(s) from {nfh} "
            f"fetch stage(s).")

    criteria = [
        f"The assembled sequence has exactly {n} stages.",
        f"It contains exactly {nfh} fetch stage(s) and {na} emit stage(s).",
        f"Resource needs stay within gpu_gb={params['gpu_gb']}, "
        f"disk_gb={params['disk_gb']}, ram_gb={params['ram_gb']}.",
        f"The stage timeout is class {tc} (timeout_s={params['timeout_s']}).",
        f"venv usage is {'required' if params['venv'] else 'not required'} and "
        f"egress-only operation is {'allowed' if params['egress_only_ok'] else 'not allowed'}.",
    ]
    if na:
        criteria.append("Every emit stage declares an artifact.")

    doc = "\n".join([
        "# Pipeline requirement (designer draft)", "",
        para, "",
        "## Acceptance criteria", "",
        *[f"- {c}" for c in criteria],
        "",
        "## Machine line", "",
        f"`{head}`", "",
    ])
    return {"pack_index": None, "machine_line": head, "paragraph": para,
            "acceptance": criteria, "doc_md": doc,
            "facts": {"stages": n, "fetch": nf, "emit": ne, "prep": npr, "run": nr,
                      "needs": needs, "timeout_class": tc,
                      "fetch_count": nfh, "artifact_count": na,
                      "params": {k: params[k] for k in PARAM_KEYS}}}


def main():
    rows = [json.loads(l) for l in
            (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    packs = defaultdict(list)
    for r in rows:
        if ":stage" in r["id"]:
            packs[r["source_pack"]].append(r)
    outdir = ROOT / "designer-corpus"
    outdir.mkdir(exist_ok=True)
    recs = []
    for idx, pack in enumerate(sorted(packs)):
        rec = build(pack, packs[pack])
        rec["pack_index"] = idx
        rec["pack"] = pack
        recs.append(rec)
        (outdir / f"{idx:02d}.md").write_text(rec["doc_md"], encoding="utf-8")
    (ROOT / "designer-corpus.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in recs),
        encoding="utf-8")
    print(json.dumps({"packs": len(recs),
                      "docs": len(list(outdir.glob("*.md"))),
                      "avg_paragraph_chars": round(
                          sum(len(r["paragraph"]) for r in recs) / len(recs), 1),
                      "avg_criteria": round(
                          sum(len(r["acceptance"]) for r in recs) / len(recs), 2)},
                     indent=2))


if __name__ == "__main__":
    main()
