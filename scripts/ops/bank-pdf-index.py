#!/usr/bin/env python3
"""bank-pdf-index — download gdrive:bank-statements PDFs -> pdftotext -> SQLite FTS.

Resumable: docs.path is PK; re-run picks up only new files (harvest adds
more over time). Locked/encrypted PDFs recorded with status='locked'.

DB: ~/bank-harvest/pdf-index.db
  docs(path PK, bank, name, bytes, status, text)
  fts(path UNINDEXED, text)  — FTS5 external-content style, simple
"""
import os, re, sqlite3, subprocess, sys, time
from pathlib import Path

REMOTE = "gdrive:bank-statements/"
DB = Path.home() / "bank-harvest" / "pdf-index.db"
TMP = Path.home() / "bank-harvest" / "pdf-tmp"
MAX_TEXT = 400_000


def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS docs(
        path TEXT PRIMARY KEY, bank TEXT, name TEXT, bytes INTEGER,
        status TEXT, textlen INTEGER)""")
    con.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
        path UNINDEXED, text)""")
    return con


def list_pdfs():
    out = subprocess.run(
        ["rclone", "lsf", REMOTE, "--recursive", "--include", "*.pdf", "--files-only"],
        capture_output=True, text=True, timeout=300)
    return [l.strip() for l in out.stdout.splitlines() if l.strip().endswith(".pdf")]


def size_of(path):
    out = subprocess.run(["rclone", "lsjson", f"{REMOTE}{path}"],
                         capture_output=True, text=True, timeout=60)
    try:
        import json
        return json.loads(out.stdout)[0].get("Size", 0)
    except Exception:
        return 0


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    con = db()
    have = {r[0] for r in con.execute("SELECT path FROM docs")}
    paths = list_pdfs()
    todo = [p for p in paths if p not in have]
    print(f"remote={len(paths)} indexed={len(have)} todo={len(todo)}", flush=True)
    ok = locked = fail = 0
    for i, rel in enumerate(todo):
        bank = rel.split("/")[0] if "/" in rel else "misc"
        name = rel.rsplit("/", 1)[-1]
        local = TMP / name.replace("/", "_")
        try:
            subprocess.run(["rclone", "copyto", "--quiet", f"{REMOTE}{rel}", str(local)],
                           check=True, timeout=300)
            # encrypted? pdftotext on locked pdf yields empty/errors
            r = subprocess.run(["pdftotext", "-layout", str(local), "-"],
                               capture_output=True, timeout=120)
            text = r.stdout.decode("utf-8", "replace")
            status = "ok" if len(text.strip()) > 50 else "locked"
            if status == "ok":
                con.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)",
                            (rel, bank, name, size_of(rel), status, len(text)))
                con.execute("INSERT INTO fts(path,text) VALUES(?,?)",
                            (rel, text[:MAX_TEXT]))
                ok += 1
            else:
                con.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)",
                            (rel, bank, name, size_of(rel), "locked", 0))
                locked += 1
        except Exception as e:
            con.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)",
                        (rel, bank, name, 0, f"error:{type(e).__name__}", 0))
            fail += 1
        finally:
            local.unlink(missing_ok=True)
        if (i + 1) % 50 == 0:
            con.commit()
            print(f"[{i+1}/{len(todo)}] ok={ok} locked={locked} err={fail}", flush=True)
    con.commit()
    con.execute("INSERT INTO fts(fts) VALUES('optimize')")
    con.commit()
    print(f"DONE ok={ok} locked={locked} err={fail} total_docs={len(paths)}", flush=True)


if __name__ == "__main__":
    main()
