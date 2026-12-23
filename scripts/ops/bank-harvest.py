#!/usr/bin/env python3
"""bank-harvest — pull bank statement PDFs from Hotmail via Graph -> gdrive.

Reads ~/hotmail-meta.jsonl (sender/subject/date/hasAttach index), fetches
attachments for statement-grade senders, decrypts PDFs (empty pw, then DOB
DDMMYYYY from ~/.config/secrets/dob.txt, then per-institution e-doc passwords
from EDOC_PW_FILES — e.g. TNS tns<last4-id>*/ttbw<last4-id>*), uploads to
gdrive:bank-statements/<domain-folder>/<yyyymm>-<name>.pdf, appends
manifest.jsonl. Resumable via state.json (done msgids).
"""
import base64, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

HOME = Path.home()
ENV_FILE = HOME / ".config/secrets/hotmail-graph.env"
DOB_FILE = HOME / ".config/secrets/dob.txt"
# Extra per-institution e-doc passwords (0600 files, one password each).
# TNS e-docs: tns<last4-id>* (Thanachart era) / ttbw<last4-id>* (TTB Wealth era).
EDOC_PW_FILES = [
    HOME / ".config/secrets/tns-edoc-password.txt",
    HOME / ".config/secrets/ttbw-edoc-password.txt",
]
META = HOME / "hotmail-meta.jsonl"
WORK = HOME / "bank-harvest"
MANIFEST = WORK / "manifest.jsonl"
STATE = WORK / "state.json"
TMP = WORK / "tmp"
GRAPH = "https://graph.microsoft.com/v1.0"
TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
UA = "chaba-bank-harvest/1.0"
SLEEP = 0.3

SENDERS = {
    "k-emailstatement@kasikornbank.com", "k-electronicstatement@kasikornbank.com",
    "k-electronicdocument@kasikornbank.com", "k-consolidatedstatement@kasikornbank.com",
    "kplus@kasikornbank.com", "k-mobilebanking@kasikornbank.com",
    "wealthplus@kasikornbank.com", "kbiz@kasikornbank.com",
    "info@kasikornbank.com", "k-cyberservice@kasikornbank.com",
    "no_reply_kpowerpay@kasikornbank.com",
    "citibankthestm@edelivery.citi.com", "citiestm@edelivery.citi.com",
    "clickktc@ktc.co.th",
    "kkpdeposit@kkpfg.com",
    "tns.edoc@tks.co.th", "ttbwealth.edoc@tks.co.th",
    "noreply@krungthai.com",
    "bizemailadvice@bangkokbank.com", "bualuangmbanking@bangkokbank.com",
    "bualuangibanking@bangkokbank.com",
    "internet@thanachartsec.co.th",
}
DOMAIN_FOLDER = {
    "kasikornbank.com": "kasikorn", "edelivery.citi.com": "citi",
    "ktc.co.th": "ktc", "kkpfg.com": "kkp", "tks.co.th": "thanachart-sec",
    "krungthai.com": "krungthai", "bangkokbank.com": "bangkokbank",
    "thanachartsec.co.th": "thanachartsec",
}


def load_env():
    env = {}
    for line in open(ENV_FILE):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def save_refresh_token(rt):
    lines = []
    for line in open(ENV_FILE):
        lines.append(f"HOTMAIL_REFRESH_TOKEN={rt}\n"
                     if line.startswith("HOTMAIL_REFRESH_TOKEN=") else line)
    tmp = ENV_FILE.with_suffix(".tmp")
    tmp.write_text("".join(lines))
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)


class Graph:
    def __init__(self):
        self.env = load_env()
        self.tok = None
        self.tok_at = 0

    def access_token(self, force=False):
        if self.tok and not force and time.time() - self.tok_at < 3000:
            return self.tok
        self.env = load_env()
        body = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "client_id": self.env["HOTMAIL_CLIENT_ID"],
            "refresh_token": self.env["HOTMAIL_REFRESH_TOKEN"],
            "scope": self.env.get("HOTMAIL_SCOPES",
                "https://graph.microsoft.com/Mail.Read offline_access")}).encode()
        req = urllib.request.Request(
            TOKEN_URL.format(tenant=self.env.get("HOTMAIL_TENANT", "consumers")),
            data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        if resp.get("refresh_token"):
            save_refresh_token(resp["refresh_token"])
        self.tok, self.tok_at = resp["access_token"], time.time()
        return self.tok

    def get(self, path, raw=False, _retry=True):
        url = path if path.startswith("http") else f"{GRAPH}/{path.lstrip('/')}"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.access_token()}", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
                return data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            if e.code == 401 and _retry:
                self.access_token(force=True)
                return self.get(path, raw=raw, _retry=False)
            if e.code in (429, 503) and _retry:
                wait = int(e.headers.get("Retry-After", "10"))
                print(f"  throttled, sleep {wait}s", flush=True)
                time.sleep(wait)
                return self.get(path, raw=raw, _retry=False)
            raise


def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._")
    return s[:120] or "attachment"


def decrypt_pdf(data, dob):
    """Return (bytes_or_None, status)."""
    try:
        from pypdf import PdfReader, PdfWriter
        from io import BytesIO
        rdr = PdfReader(BytesIO(data))
        if not rdr.is_encrypted:
            return data, "plain"
        pws = ["", dob]
        for pf in EDOC_PW_FILES:
            try:
                pws.append(pf.read_text().strip())
            except OSError:
                pass
        for pw in pws:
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
    except Exception as e:
        return None, f"pdf-error:{type(e).__name__}"


def main():
    WORK.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    dob = DOB_FILE.read_text().strip()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"done": [], "fail": {}}
    done = set(state["done"])
    uploaded = set()
    if MANIFEST.exists():
        for line in open(MANIFEST):
            try:
                uploaded.add(json.loads(line)["drive_path"])
            except Exception:
                pass

    targets = []
    for line in open(META):
        r = json.loads(line)
        if not r.get("hasAttach"):
            continue
        frm = r.get("from", "").lower()
        if frm in SENDERS:
            targets.append(r)
    targets.sort(key=lambda r: r.get("date", ""))
    backfill = bool(os.environ.get("BACKFILL"))
    if backfill:
        manifested = set()
        locked_paths = set()
        locked_msgids = set()
        if MANIFEST.exists():
            rows = []
            for line in open(MANIFEST):
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
            for row in rows:
                manifested.add(row["msgid"])
                if row.get("enc") == "locked":
                    locked_paths.add(row["drive_path"])
                    locked_msgids.add(row["msgid"])
        uploaded -= locked_paths
        todo = [r for r in targets
                if r["id"] not in manifested or r["id"] in locked_msgids]
    else:
        todo = [r for r in targets if r["id"] not in done]
    print(f"targets={len(targets)} todo={len(todo)} done={len(done)}", flush=True)

    g = Graph()
    ok = skip = fail = 0
    for i, r in enumerate(todo):
        mid = r["id"]
        frm = r.get("from", "").lower()
        domain = frm.split("@")[-1]
        folder = DOMAIN_FOLDER.get(domain, domain.split(".")[0])
        yyyymm = (r.get("date") or "0000")[:7].replace("-", "")
        try:
            atts = g.get(f"me/messages/{urllib.parse.quote(mid, safe='')}/attachments")
            n_pdf = 0
            for a in atts.get("value", []):
                if "fileAttachment" not in a.get("@odata.type", ""):
                    continue
                name = a.get("name", "att")
                data = None
                if a.get("contentBytes"):
                    data = base64.b64decode(a["contentBytes"])
                else:
                    aid = a.get("id")
                    if aid:
                        data = g.get(
                            f"me/messages/{urllib.parse.quote(mid, safe='')}"
                            f"/attachments/{urllib.parse.quote(aid)}/$value",
                            raw=True)
                if not data or data[:5] != b"%PDF-":
                    continue
                out, status = decrypt_pdf(data, dob)
                if out is None:
                    out, status = data, "locked"
                base = safe_name(Path(name).stem if "." in name else name)
                if not base.lower().endswith(".pdf"):
                    base += ".pdf"
                fname = f"{yyyymm}-{base}"
                drive_path = f"gdrive:bank-statements/{folder}/{fname}"
                if drive_path in uploaded:
                    fname = f"{yyyymm}-{safe_name(mid[-8:])}-{base}"
                    drive_path = f"gdrive:bank-statements/{folder}/{fname}"
                local = TMP / fname
                local.write_bytes(out)
                subprocess.run(
                    ["rclone", "copyto", "--quiet", str(local), drive_path],
                    check=True, timeout=300)
                local.unlink()
                uploaded.add(drive_path)
                n_pdf += 1
                with open(MANIFEST, "a") as mf:
                    mf.write(json.dumps({
                        "msgid": mid, "from": frm,
                        "from_name": r.get("from_name"),
                        "subject": r.get("subject"), "date": r.get("date"),
                        "attach": name, "drive_path": drive_path,
                        "bytes": len(out), "enc": status},
                        ensure_ascii=False) + "\n")
            done.add(mid)
            ok += n_pdf
            skip += 0 if n_pdf else 1
            if (i + 1) % 25 == 0:
                state["done"] = sorted(done)
                state["fail"] = {}
                STATE.write_text(json.dumps(state))
                print(f"[{i+1}/{len(todo)}] pdfs={ok} msgs-no-pdf={skip} "
                      f"last={r.get('date','')[:10]} {frm}", flush=True)
        except Exception as e:
            fail += 1
            state["fail"][mid] = f"{type(e).__name__}: {e}"
            print(f"  FAIL {mid[:20]} {frm}: {e}", flush=True)
            time.sleep(2)
        time.sleep(SLEEP)

    state["done"] = sorted(done)
    STATE.write_text(json.dumps(state))
    print(f"DONE pdfs={ok} no-pdf-msgs={skip} errors={fail}", flush=True)


if __name__ == "__main__":
    main()
