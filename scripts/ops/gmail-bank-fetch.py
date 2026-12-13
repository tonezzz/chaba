#!/usr/bin/env python3
"""gmail-bank-fetch — targeted statement/attachment fetch from Gmail -> gdrive.

Resolves a bank + date range via the bank-mail watchlist SSOT
(docs/ssot/apps/ssot.apps.bank-mail.yml), scans the Gmail metadata index
for candidate messages, downloads PDF attachments
(messages.get?format=full -> attachments.get), best-effort decrypts
bank-password PDFs (pypdf + ~/.config/secrets/dob.txt when importable),
and uploads:

  gdrive:bank-statements/<folder>/<yyyymm>-<name>.pdf
  manifest -> ~/.local/state/gmail-bank-fetch/manifest.jsonl
           -> gdrive:bank-statements/_manifest-gmail.jsonl

Naming matches scripts/ops/bank-harvest.py (Hotmail lane) so both lanes
share the gdrive:bank-statements/<bank>/ namespace.

Request-file mode (used by the gmail-bank-fetch timer): drop JSON at
~/.config/gmail-bank-fetch.request —
  {"bank": "kasikorn", "from": "2009-01", "to": "2012-12",
   "kinds": ["statement", "alert"], "limit": 500, "dry_run": false}
The file is renamed to <name>.done-<epoch> after a successful run.
CLI flags override the request file; with neither, the script exits 0
(the timer no-ops cheaply).

Usage:
  gmail-bank-fetch.py --bank kasikorn --from 2009-01 --to 2012-12
  gmail-bank-fetch.py --bank kasikorn --from 2009-01 --to 2012-12 --dry-run
  gmail-bank-fetch.py --request ~/.config/gmail-bank-fetch.request
State: ~/.local/state/gmail-bank-fetch/{state.json,manifest.jsonl}
"""
import argparse
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from email.utils import parsedate_to_datetime
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parents[2]
DEFAULT_WATCHLIST = REPO / "docs/ssot/apps/ssot.apps.bank-mail.yml"
STATE_DIR = Path(os.environ.get(
    "GMAIL_FETCH_STATE", HOME / ".local/state/gmail-bank-fetch"))
STATE_FILE = STATE_DIR / "state.json"
MANIFEST = STATE_DIR / "manifest.jsonl"
TMP = STATE_DIR / "tmp"
REQUEST_FILE = HOME / ".config/gmail-bank-fetch.request"
INDEX_CANDIDATES = [
    STATE_DIR.parent / "gmail-statement-index" / "bank-mail.jsonl",
    HOME / "gmail-bank.jsonl",
]
GDRIVE_MANIFEST = "gdrive:bank-statements/_manifest-gmail.jsonl"
DOB_FILE = HOME / ".config/secrets/dob.txt"
SLEEP = 0.4
KINDS = ("statement", "alert", "marketing", "other")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GAPI = None  # lazy: sibling gmail-index.py module (token + api + retry)


def gapi():
    """gmail-index.py module — its api(path, params) is GET-only, which is
    all this script needs (messages.get / attachments.get)."""
    global GAPI
    if GAPI is None:
        GAPI = load_module(
            "gmail_index",
            Path(__file__).resolve().with_name("gmail-index.py"))
    return GAPI


# ---------- watchlist ----------

def load_watchlist(path):
    """Return {bank: {domains, folder, buckets}} from the SSOT watchlist.

    Prefers PyYAML (present on job hosts); falls back to a stdlib subset
    parser for the exact shapes this file uses."""
    try:
        import yaml
        doc = yaml.safe_load(Path(path).read_text())
        out = {}
        for name, b in (doc.get("gmail", {}).get("banks") or {}).items():
            buckets = {k: [str(s).lower()
                           for s in (b.get("buckets") or {}).get(k) or []]
                       for k in KINDS}
            out[name] = {
                "domains": [str(d).lower() for d in b.get("domains") or []],
                "folder": b.get("folder") or name,
                "buckets": buckets,
            }
        return out
    except ImportError:
        pass
    return _load_watchlist_stdlib(path)


def _load_watchlist_stdlib(path):
    """Stdlib fallback — parses only the shapes used in ssot.apps.bank-mail.yml:
    banks: (2) -> <bank>: (4) -> domains:/folder:/buckets:/notes: (6)
    -> <kind>: [inline] or <kind>: (8) -> - item (10)."""
    banks, cur_bank, cur_key, cur_bucket = {}, None, None, None
    in_gmail = in_banks = False
    for raw in Path(path).read_text().splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        s = raw.strip()
        if indent == 0 and s.endswith(":"):
            in_gmail = (s[:-1] == "gmail")
            in_banks = False
            cur_bank = None
            continue
        if not in_gmail:
            continue
        if indent == 2:
            in_banks = (s == "banks:")
            cur_bank = None
            continue
        if not in_banks:
            continue
        if indent == 4 and s.endswith(":"):
            cur_bank = s[:-1]
            banks[cur_bank] = {"domains": [], "folder": cur_bank,
                               "buckets": {k: [] for k in KINDS}}
            cur_key = cur_bucket = None
            continue
        if cur_bank is None:
            continue
        b = banks[cur_bank]
        if indent == 6 and ":" in s:
            k, v = (x.strip() for x in s.split(":", 1))
            cur_bucket = None
            if k == "domains":
                cur_key = "domains"
                if v.startswith("["):
                    b["domains"] += [x.strip().strip('"\'')
                                     for x in v.strip("[]").split(",") if x.strip()]
            elif k == "folder":
                cur_key = None
                if v:
                    b["folder"] = v.strip('"\'')
            elif k == "buckets":
                cur_key = "buckets"
            else:
                cur_key = None
            continue
        if cur_key == "domains" and indent >= 8 and s.startswith("- "):
            b["domains"].append(s[2:].strip().strip('"\''))
            continue
        if cur_key == "buckets":
            if indent == 8 and ":" in s:
                k, v = (x.strip() for x in s.split(":", 1))
                cur_bucket = k if k in KINDS else None
                if cur_bucket and v.startswith("["):
                    b["buckets"][cur_bucket] += [
                        x.strip().strip('"\'')
                        for x in v.strip("[]").split(",") if x.strip()]
                continue
            if indent >= 10 and cur_bucket and s.startswith("- "):
                b["buckets"][cur_bucket].append(s[2:].strip().strip('"\''))
                continue
        if indent <= 6:
            cur_key = cur_bucket = None
    for b in banks.values():
        b["domains"] = [d.lower() for d in b["domains"]]
        for k in KINDS:
            b["buckets"][k] = [s.lower() for s in b["buckets"][k]]
    return banks


def sender_addr(frm):
    m = re.search(r"<([^>]+)>", frm or "")
    return (m.group(1) if m else (frm or "")).strip().lower()


def bucket_of(bank_cfg, addr):
    for kind in KINDS:
        if addr in [s.lower() for s in bank_cfg["buckets"].get(kind, [])]:
            return kind
    # domain-level fallback: any sender at a bank domain not explicitly
    # bucketed counts as "other" (still fetchable when requested)
    dom = addr.split("@")[-1]
    if dom in [d.lower() for d in bank_cfg["domains"]]:
        return "other"
    return None


def ym(row):
    """YYYY-MM of a row's Date header, or None."""
    try:
        dt = parsedate_to_datetime(row.get("date", ""))
    except Exception:
        return None
    return f"{dt.year:04d}-{dt.month:02d}" if dt else None


def in_range(row_ym, frm, to):
    if frm and (row_ym or "") < frm:
        return False
    if to and (row_ym or "") > to:
        return False
    return True


# ---------- index source ----------

def index_rows():
    for p in INDEX_CANDIDATES:
        if p.exists() and p.stat().st_size > 0:
            with open(p) as f:
                for line in f:
                    try:
                        yield json.loads(line)
                    except Exception:
                        pass
            return
    # fall back to pulling the gdrive baseline
    tmp = STATE_DIR / "index-baseline.jsonl"
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["rclone", "copyto", "--quiet",
         "gdrive:bank-statements/index/gmail-bank.jsonl", str(tmp)],
        capture_output=True, text=True, timeout=600)
    if r.returncode == 0 and tmp.exists():
        with open(tmp) as f:
            for line in f:
                try:
                    yield json.loads(line)
                except Exception:
                    pass
    else:
        raise SystemExit(
            f"no local index and gdrive pull failed: {r.stderr.strip()[:300]}")


# ---------- gmail fetch ----------

def iter_pdf_parts(payload):
    """Yield (filename, attachmentId, size) for PDF parts, recursive."""
    stack = [payload]
    while stack:
        p = stack.pop()
        fn = p.get("filename") or ""
        mime = p.get("mimeType", "")
        aid = (p.get("body") or {}).get("attachmentId")
        if aid and (mime == "application/pdf" or fn.lower().endswith(".pdf")):
            yield fn, aid, (p.get("body") or {}).get("size", 0)
        stack.extend(p.get("parts") or [])


def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._")
    return s[:120] or "attachment"


def decrypt_pdf(data, dob):
    """(bytes_or_None, status) — mirrors bank-harvest.decrypt_pdf."""
    try:
        from pypdf import PdfReader, PdfWriter
        from io import BytesIO
        rdr = PdfReader(BytesIO(data))
        if not rdr.is_encrypted:
            return data, "plain"
        for pw in ("", dob):
            try:
                if rdr.decrypt(pw):
                    out = BytesIO()
                    w = PdfWriter()
                    w.append(rdr)
                    w.write(out)
                    return out.getvalue(), "decrypted"
            except Exception:
                continue
        return None, "decrypt-failed"
    except ImportError:
        return data, "no-pypdf"
    except Exception as e:
        return None, f"pdf-error:{type(e).__name__}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", help="watchlist bank key (e.g. kasikorn, citi)")
    ap.add_argument("--from", dest="date_from", help="YYYY-MM or YYYY-MM-DD (inclusive)")
    ap.add_argument("--to", dest="date_to", help="YYYY-MM or YYYY-MM-DD (inclusive)")
    ap.add_argument("--kinds", default="statement,alert",
                    help="comma list: statement,alert,marketing,other")
    ap.add_argument("--limit", type=int, default=0, help="max messages (0=all)")
    ap.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST))
    ap.add_argument("--request", help="request JSON file (default "
                    "~/.config/gmail-bank-fetch.request when no --bank)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    args = ap.parse_args()

    opts = {"bank": args.bank, "from": args.date_from, "to": args.date_to,
            "kinds": args.kinds, "limit": args.limit,
            "dry_run": args.dry_run, "no_upload": args.no_upload}

    # request-file mode: only when --bank not given
    req_path = Path(args.request) if args.request else (
        REQUEST_FILE if not args.bank else None)
    if req_path and req_path.exists():
        req = json.loads(req_path.read_text())
        # request file fills only unset CLI options
        if not args.bank:
            opts["bank"] = req.get("bank")
        if not args.date_from:
            opts["from"] = req.get("from")
        if not args.date_to:
            opts["to"] = req.get("to")
        if args.kinds == "statement,alert" and "kinds" in req:
            opts["kinds"] = req["kinds"]
        if args.limit == 0 and req.get("limit"):
            opts["limit"] = int(req["limit"])
        if req.get("dry_run") and not args.dry_run:
            opts["dry_run"] = True
        req_consumed = req_path
    else:
        req_consumed = None

    if not opts["bank"]:
        # timer no-op path
        return

    wl = load_watchlist(args.watchlist)
    bank = opts["bank"].lower()
    if bank not in wl:
        # allow folder-name or domain lookup
        for k, v in wl.items():
            if bank in v["folder"] or bank in [d.lower() for d in v["domains"]]:
                bank = k
                break
    if bank not in wl:
        raise SystemExit(
            f"unknown bank {opts['bank']!r}; known: {', '.join(sorted(wl))}")
    cfg = wl[bank]

    _k = opts["kinds"]
    if isinstance(_k, (list, tuple)):
        _k = ",".join(str(x) for x in _k)
    kinds = [k.strip() for k in str(_k).split(",") if k.strip()]
    for k in kinds:
        if k not in KINDS:
            raise SystemExit(f"bad kind {k!r}; valid: {','.join(KINDS)}")

    # normalize date bounds to YYYY-MM
    def norm(v):
        if not v:
            return None
        v = str(v).strip()
        return v[:7] if re.match(r"^\d{4}-\d{2}", v) else None
    d_from, d_to = norm(opts["from"]), norm(opts["to"])
    if opts["from"] and not d_from:
        raise SystemExit(f"bad --from {opts['from']!r} (want YYYY-MM)")
    if opts["to"] and not d_to:
        raise SystemExit(f"bad --to {opts['to']!r} (want YYYY-MM)")

    # candidates from the index
    cands = []
    for row in index_rows():
        addr = sender_addr(row.get("from"))
        kind = bucket_of(cfg, addr)
        if kind is None or kind not in kinds:
            continue
        row_ym = ym(row)
        if not in_range(row_ym, d_from, d_to):
            continue
        cands.append((row, addr, kind))
    cands.sort(key=lambda t: t[0].get("date", ""))
    if opts["limit"]:
        cands = cands[: int(opts["limit"])]
    print(f"bank={bank} folder={cfg['folder']} range={d_from or '*'}..{d_to or '*'} "
          f"kinds={kinds} candidates={len(cands)}", file=sys.stderr)
    if opts["dry_run"]:
        for row, addr, kind in cands[:50]:
            print(f"  {ym(row)} {kind:9s} {addr:45s} {row.get('subject','')[:60]}",
                  file=sys.stderr)
        if len(cands) > 50:
            print(f"  ... +{len(cands)-50} more", file=sys.stderr)
        if req_consumed:
            done_path = req_consumed.with_name(
                req_consumed.name + f".done-{int(time.time())}")
            req_consumed.rename(done_path)
            print(f"dry-run request consumed -> {done_path}", file=sys.stderr)
        return

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(exist_ok=True)
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"done": []}
    done = set(state["done"])
    manifested = set()
    if MANIFEST.exists():
        for line in open(MANIFEST):
            try:
                manifested.add(json.loads(line)["drive_path"])
            except Exception:
                pass
    dob = DOB_FILE.read_text().strip() if DOB_FILE.exists() else ""

    g = gapi()
    ok = skip = fail = 0
    t0 = time.time()
    for i, (row, addr, kind) in enumerate(cands):
        mid = row["id"]
        if mid in done:
            skip += 1
            continue
        try:
            msg = g.api(f"messages/{mid}", {"format": "full"})
            n_pdf = 0
            for fn, aid, _size in iter_pdf_parts(msg.get("payload", {})):
                att = g.api(f"messages/{mid}/attachments/{urllib.parse.quote(aid, safe='')}")
                data = base64.urlsafe_b64decode(att["data"] + "==")
                if not data.startswith(b"%PDF-"):
                    continue
                out, enc = decrypt_pdf(data, dob)
                if out is None:
                    out, enc = data, "locked"
                stem = Path(fn).stem if "." in fn else fn
                base = safe_name(stem)
                if not base.lower().endswith(".pdf"):
                    base += ".pdf"
                yyyymm = (ym(row) or "0000-00").replace("-", "")
                fname = f"{yyyymm}-{base}"
                drive_path = f"gdrive:bank-statements/{cfg['folder']}/{fname}"
                if drive_path in manifested:
                    fname = f"{yyyymm}-{safe_name(mid[-8:])}-{base}"
                    drive_path = f"gdrive:bank-statements/{cfg['folder']}/{fname}"
                if opts["no_upload"]:
                    n_pdf += 1
                    continue
                local = TMP / fname
                local.write_bytes(out)
                subprocess.run(
                    ["rclone", "copyto", "--quiet", str(local), drive_path],
                    check=True, timeout=300)
                local.unlink(missing_ok=True)
                manifested.add(drive_path)
                n_pdf += 1
                with open(MANIFEST, "a") as mf:
                    mf.write(json.dumps({
                        "msgid": mid, "lane": "gmail", "bank": bank,
                        "from": addr, "from_name": row.get("from"),
                        "subject": row.get("subject"), "date": row.get("date"),
                        "bucket": kind, "attach": fn,
                        "drive_path": drive_path,
                        "bytes": len(out), "enc": enc},
                        ensure_ascii=False) + "\n")
            done.add(mid)
            ok += n_pdf
            if (i + 1) % 20 == 0:
                if not opts["no_upload"]:
                    state["done"] = sorted(done)
                    STATE_FILE.write_text(json.dumps(state))
                print(f"[{i+1}/{len(cands)}] pdfs={ok} "
                      f"elapsed={int(time.time()-t0)}s", file=sys.stderr)
        except Exception as e:
            fail += 1
            print(f"  FAIL {mid[:20]} {addr}: {type(e).__name__}: {e}",
                  file=sys.stderr)
            time.sleep(2)
        time.sleep(SLEEP)

    if not opts["no_upload"]:
        state["done"] = sorted(done)
        STATE_FILE.write_text(json.dumps(state))
    print(f"DONE bank={bank} msgs={len(cands)} pdfs={ok} "
          f"skipped-done={skip} errors={fail} "
          f"elapsed={int(time.time()-t0)}s", file=sys.stderr)

    if not opts["no_upload"] and MANIFEST.exists():
        r = subprocess.run(
            ["rclone", "copyto", "--quiet", str(MANIFEST), GDRIVE_MANIFEST],
            capture_output=True, text=True, timeout=300)
        if r.returncode == 0:
            print(f"manifest -> {GDRIVE_MANIFEST}", file=sys.stderr)
        else:
            print(f"manifest upload failed: {r.stderr.strip()[:300]}",
                  file=sys.stderr)

    if req_consumed and fail == 0:
        done_path = req_consumed.with_name(
            req_consumed.name + f".done-{int(time.time())}")
        req_consumed.rename(done_path)
        print(f"request consumed -> {done_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
