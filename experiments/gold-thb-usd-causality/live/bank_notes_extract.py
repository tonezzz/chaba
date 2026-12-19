#!/usr/bin/env python3
"""Extract NOTES.DOC/DOCX from SET FIN zips -> normalized .docx + manifest.

Card per-bank-credit-detail-harvest-segment-l-657a13. Runs on tony-dell.
Binary .DOC is converted via libreoffice --headless (batch, one call for
all files). Output:
  data/set50_factsheets/notes_docx/<T>/<zipbase>.docx
  data/set50_factsheets/notes_docx/manifest.jsonl
    {ticker, zip, filed, notes_member, asof_guess, src_ext, out}

Usage (on tony-dell, from experiments/gold-thb-usd-causality/):
  python3 live/bank_notes_extract.py [--tickers BBL,KBANK]
"""
import json
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")
FIL = os.path.join(DATA, "filings")
OUT = os.path.join(DATA, "notes_docx")
TMP = "/tmp/notes_convert"


def filing_date(zname):
    m = re.search(r"(\d{2})(\d{2})(20\d\d)(\d{6})\d*T?\.zip$", zname)
    if m:
        d, mo, y, _ = m.groups()
        return f"{y}-{mo}-{d}"
    return None


def main():
    tickers = sys.argv[sys.argv.index("--tickers") + 1].split(",") \
        if "--tickers" in sys.argv else ["BBL", "KBANK"]
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    man_path = os.path.join(OUT, "manifest.jsonl")
    done = set()
    if os.path.exists(man_path):
        for line in open(man_path):
            try:
                done.add(json.loads(line)["zip"])
            except Exception:
                pass
    manifest = open(man_path, "a")
    to_convert = []
    for t in tickers:
        tdir = os.path.join(OUT, t)
        os.makedirs(tdir, exist_ok=True)
        for zp in sorted(os.listdir(os.path.join(FIL, t))):
            if not zp.endswith(".zip") or zp in done:
                continue
            zpath = os.path.join(FIL, t, zp)
            try:
                with zipfile.ZipFile(zpath) as z:
                    notes = [n for n in z.namelist()
                             if "NOTES" in n.upper()]
                    if not notes:
                        manifest.write(json.dumps({
                            "ticker": t, "zip": zp,
                            "filed": filing_date(zp),
                            "error": "no_notes"}) + "\n")
                        continue
                    n = notes[0]
                    ext = n.rsplit(".", 1)[-1].lower()
                    blob = z.read(n)
            except Exception as e:
                manifest.write(json.dumps({
                    "ticker": t, "zip": zp,
                    "filed": filing_date(zp),
                    "error": f"zip:{e}"}) + "\n")
                continue
            base = zp[:-4]
            out = os.path.join(tdir, base + ".docx")
            if ext == "docx":
                with open(out, "wb") as f:
                    f.write(blob)
                manifest.write(json.dumps({
                    "ticker": t, "zip": zp, "notes_member": n,
                    "filed": filing_date(zp), "src_ext": ext,
                    "out": out}) + "\n")
            else:
                tmpf = os.path.join(TMP, base + ".doc")
                with open(tmpf, "wb") as f:
                    f.write(blob)
                to_convert.append((t, zp, n, tmpf, out))
    manifest.close()
    if to_convert:
        # single libreoffice batch: convert all .doc -> .docx in TMP
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "docx",
             "--outdir", TMP] + [c[3] for c in to_convert],
            timeout=1800)
    man2 = open(man_path, "a")
    for t, zp, n, tmpf, out in to_convert:
        conv = tmpf[:-4] + ".docx"
        ok = os.path.exists(conv) and os.path.getsize(conv) > 1000
        if ok:
            import shutil
            shutil.copyfile(conv, out)
        man2.write(json.dumps({
            "ticker": t, "zip": zp, "notes_member": n,
            "filed": filing_date(zp), "src_ext": "doc",
            "out": out if ok else None,
            "error": None if ok else "convert_fail"}) + "\n")
    man2.close()
    print("done; converted:", len(to_convert))


if __name__ == "__main__":
    main()
