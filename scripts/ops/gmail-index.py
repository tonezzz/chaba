#!/usr/bin/env python3
"""gmail-index — scan Gmail metadata into JSONL (stdlib only).

Phases:
  estimate   — resultSizeEstimate for a query (no fetching)
  scan       — paginate messages.list + format=metadata -> JSONL rows
  fetch      — format=full per input row -> body text + attachment
               manifest; --attdir also downloads attachments
  attachment — fetch one attachment by message_id+attachment_id -> file

Token: ~/.config/secrets/ada-gmail-token.json (refresh-token flow).

Usage:
  gmail-index.py estimate "from:kasikornbank"
  gmail-index.py scan "from:kasikornbank" --out /tmp/kbank.jsonl [--max 20000]
  gmail-index.py scan "..." --rcat gdrive:bank-statements/index/kbank.jsonl
  gmail-index.py fetch --in idx.jsonl --out bodies.jsonl \
      [--attdir DIR] [--limit N]
"""
import argparse, base64, html, json, re, sys, time
import urllib.parse, urllib.request
from pathlib import Path

TOKEN_FILE = Path.home() / ".config/secrets/ada-gmail-token.json"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URI = "https://oauth2.googleapis.com/token"
PAGE = 500


def access_token():
    t = json.loads(TOKEN_FILE.read_text())
    req = urllib.request.Request(TOKEN_URI, data=urllib.parse.urlencode({
        "grant_type": "refresh_token", "client_id": t["client_id"],
        "client_secret": t["client_secret"],
        "refresh_token": t["refresh_token"]}).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


TOK = None
def api(path, params=None):
    global TOK
    if TOK is None:
        TOK = access_token()
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOK}"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                TOK = access_token()
                req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOK}"})
                continue
            if e.code in (403, 429) and attempt < 3:
                # 403 = Gmail per-user rate limit (parallel fetchers trip it)
                time.sleep(2 ** attempt * 2)
                continue
            raise


def hdr(msg, name):
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def estimate(q):
    r = api("messages", {"q": q, "maxResults": 1})
    print(f"{r.get('resultSizeEstimate', '?')}")


def scan(q, out, maxn):
    n = 0
    page_token = None
    with open(out, "w") as f:
        while True:
            params = {"q": q, "maxResults": PAGE}
            if page_token:
                params["pageToken"] = page_token
            r = api("messages", params)
            ids = [m["id"] for m in r.get("messages", [])]
            for mid in ids:
                m = api(f"messages/{mid}", {"format": "metadata",
                          "metadataHeaders": ["From", "Subject", "Date"]})
                row = {"id": mid, "tid": m.get("threadId"),
                       "from": hdr(m, "From"), "subject": hdr(m, "Subject"),
                       "date": hdr(m, "Date"),
                       "labels": m.get("labelIds", []),
                       "snippet": (m.get("snippet") or "")[:200]}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                n += 1
                if n >= maxn:
                    break
            if n >= maxn or not r.get("nextPageToken"):
                break
            page_token = r["nextPageToken"]
            if n % 2000 == 0:
                print(f"  {n} rows...", file=sys.stderr)
    print(f"wrote {n} rows -> {out}", file=sys.stderr)


def attachment(msg_id, att_id, out):
    a = api(f"messages/{msg_id}/attachments/{att_id}")
    data = base64.urlsafe_b64decode(a["data"] + "==")
    Path(out).write_bytes(data)
    print(f"wrote {len(data)} bytes -> {out}", file=sys.stderr)


def _b64url(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _html_text(h):
    h = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    return re.sub(r"[ \t]+", " ", h)


def _walk(payload, plain, htmls, atts):
    mt = payload.get("mimeType", "")
    body = payload.get("body", {})
    fn = payload.get("filename") or ""
    if fn and body.get("attachmentId"):
        atts.append({"filename": fn, "mime": mt,
                     "attachmentId": body["attachmentId"],
                     "size": body.get("size", 0)})
    elif body.get("data"):
        if mt == "text/plain":
            plain.append(_b64url(body["data"]))
        elif mt == "text/html":
            htmls.append(_b64url(body["data"]))
    for part in payload.get("parts", []) or []:
        _walk(part, plain, htmls, atts)


def fetch_rows(inp, out, attdir=None, limit=0):
    """For each metadata row in `inp` (needs .id), fetch format=full and
    append body + attachment manifest to `out`. Resumable: rows already
    present in `out` (by id) are skipped."""
    done = set()
    op = Path(out)
    if op.exists():
        with open(op, errors="replace") as f:
            for line in f:
                try:
                    done.add(json.loads(line).get("id"))
                except Exception:
                    pass
    n = 0
    with open(inp, errors="replace") as fi, open(out, "a") as fo:
        for line in fi:
            if not line.strip():
                continue
            row = json.loads(line)
            mid = row.get("id")
            if not mid or mid in done:
                continue
            try:
                m = api(f"messages/{mid}", {"format": "full"})
            except Exception as e:
                print(f"  ! {mid}: {e}", file=sys.stderr)
                continue
            pl = m.get("payload", {})
            plain, htmls, atts = [], [], []
            _walk(pl, plain, htmls, atts)
            if plain:
                body = b"".join(plain).decode("utf-8", "replace")
            elif htmls:
                body = _html_text(
                    b"".join(htmls).decode("utf-8", "replace"))
            else:
                data = pl.get("body", {}).get("data")
                body = (_b64url(data).decode("utf-8", "replace")
                        if data else "")
            row["body"] = body[:200_000]
            row["attachments"] = atts
            fo.write(json.dumps(row, ensure_ascii=False) + "\n")
            fo.flush()
            n += 1
            if attdir and atts:
                adir = Path(attdir)
                adir.mkdir(parents=True, exist_ok=True)
                for a in atts:
                    try:
                        ad = api(f"messages/{mid}/attachments/"
                                 f"{a['attachmentId']}")
                        data = base64.urlsafe_b64decode(ad["data"] + "==")
                        safe = re.sub(r"[^\w.\-]+", "_",
                                      a["filename"])[:80] or "att"
                        (adir / f"{mid}-{safe}").write_bytes(data)
                    except Exception as e:
                        print(f"  ! att {mid}: {e}", file=sys.stderr)
            if n % 50 == 0:
                print(f"  {n} fetched...", file=sys.stderr)
            if limit and n >= limit:
                break
    print(f"fetched {n} new rows -> {out}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("estimate").add_argument("q")
    p = sub.add_parser("scan")
    p.add_argument("q"); p.add_argument("--out", required=True)
    p.add_argument("--max", type=int, default=100000)
    a = sub.add_parser("attachment")
    a.add_argument("msg_id"); a.add_argument("att_id"); a.add_argument("out")
    f = sub.add_parser("fetch")
    f.add_argument("--in", dest="inp", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--attdir")
    f.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    if args.cmd == "estimate":
        estimate(args.q)
    elif args.cmd == "scan":
        scan(args.q, args.out, args.max)
    elif args.cmd == "fetch":
        fetch_rows(args.inp, args.out, args.attdir, args.limit)
    else:
        attachment(args.msg_id, args.att_id, args.out)


if __name__ == "__main__":
    main()
