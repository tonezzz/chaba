"""Gmail REST client for doc-archive — stdlib only, same shape as
drive_client.py.

Token: JSON file minted by the manual consent flow
(scripts/ada/gmail-auth.py) — {client_id, client_secret, refresh_token,
token_uri, scopes} — default ~/.config/secrets/ada-gmail-token.json,
override with the GMAIL_TOKEN_FILE env var. Scopes already consented:
gmail.readonly + gmail.modify + gmail.send. The refresh grant is
exchanged lazily; the access token is cached and re-minted once on a
401. Rate limits (403/429) back off like drive_client.

No third-party deps — urllib only.
"""
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_TOKEN_FILE = os.path.expanduser("~/.config/secrets/ada-gmail-token.json")

# Transient statuses worth retrying (per-user-per-minute quota 403s and
# 429s are routine — see scripts/gmail.py).
RETRY_CODES = (403, 429, 500, 502, 503, 504)


def load_token_file(path=None):
    """Return the OAuth JSON dict from the token file."""
    p = os.path.expanduser(path or os.environ.get(
        "GMAIL_TOKEN_FILE", DEFAULT_TOKEN_FILE))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"gmail token file not found: {p}")
    return json.loads(open(p, encoding="utf-8").read())


def refresh_access_token(creds, timeout=30):
    """Exchange a refresh_token for an access token. Returns the token."""
    body = urllib.parse.urlencode({
        "client_id": creds["client_id"],
        "client_secret": creds["client_secret"],
        "refresh_token": creds["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()
    resp = urllib.request.urlopen(
        urllib.request.Request(TOKEN_URL, data=body), timeout=timeout)
    return json.loads(resp.read())["access_token"]


def _headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in (msg.get("payload") or {}).get("headers", [])}


def body_text(payload):
    """Best-effort plain text from a message payload (text/plain first,
    HTML stripped as fallback)."""
    def walk(part):
        mime = part.get("mimeType", "")
        data = (part.get("body") or {}).get("data")
        if data and mime == "text/plain":
            return base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", "replace")
        for sub in part.get("parts") or []:
            r = walk(sub)
            if r:
                return r
        if data and mime == "text/html":
            import re
            html = base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", html)
        return None
    return walk(payload or {}) or ""


def summarize(msg):
    """Compact view of a format=metadata message."""
    h = _headers_of(msg)
    return {"id": msg.get("id"), "threadId": msg.get("threadId"),
            "date": h.get("date", ""), "from": h.get("from", ""),
            "to": h.get("to", ""), "subject": h.get("subject", ""),
            "snippet": msg.get("snippet", ""),
            "labels": msg.get("labelIds", []),
            "sizeEstimate": msg.get("sizeEstimate")}


class Gmail:
    """Minimal Gmail v1 client: profile/search/read/labels/send.

    token_file: path to the OAuth JSON (None -> GMAIL_TOKEN_FILE env ->
        ~/.config/secrets/ada-gmail-token.json). Read lazily on first
        request so tests can inject fakes without touching disk.
    """

    def __init__(self, token_file=None, timeout=60, retries=4,
                 sleep=time.sleep):
        self.token_file = token_file
        self.timeout = timeout
        self.retries = retries
        self.sleep = sleep  # injectable so tests don't wait
        self._creds = None
        self._token = None

    def _headers(self):
        if self._token is None:
            if self._creds is None:
                self._creds = load_token_file(self.token_file)
            self._token = refresh_access_token(self._creds)
        return {"Authorization": f"Bearer {self._token}"}

    def req(self, method, path, params=None, body=None):
        """One Gmail API call. Retries RETRY_CODES with exponential
        backoff; on 401 drops the cached token and retries once."""
        url = f"{API}/{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        data = json.dumps(body).encode() if body is not None else None
        refreshed = False
        last_exc = None
        for i in range(self.retries):
            h = dict(self._headers())
            h["Content-Type"] = "application/json"
            try:
                r = urllib.request.urlopen(
                    urllib.request.Request(url, data=data, headers=h,
                                           method=method),
                    timeout=self.timeout)
                return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                last_exc = e
                if e.code == 401 and not refreshed:
                    refreshed = True
                    self._token = None
                    continue
                if e.code in RETRY_CODES and i < self.retries - 1:
                    self.sleep(2 ** (i + 1))
                    continue
                raise
            except urllib.error.URLError as e:
                last_exc = e
                if i < self.retries - 1:
                    self.sleep(2 ** (i + 1))
                    continue
                raise
        raise last_exc

    # -- reads ---------------------------------------------------------

    def profile(self):
        return self.req("GET", "profile")

    def list_labels(self):
        return self.req("GET", "labels").get("labels", [])

    def _query(self, q=None, unread=False, label=None):
        parts = [p for p in (q,) if p]
        if unread:
            parts.append("is:unread")
        if label:
            parts.append(f"label:{label}")
        return " ".join(parts) or None

    def list_messages(self, q=None, unread=False, label=None,
                      max_results=20, pace_s=0.2):
        """messages.list + per-message metadata fetch -> [summary].

        N+1 API calls by design (list returns ids only); `pace_s` spaces
        the metadata fetches for the tight per-user quota."""
        query = self._query(q, unread, label)
        params = {"maxResults": max(1, min(int(max_results), 100))}
        if query:
            params["q"] = query
        ids = self.req("GET", "messages", params).get("messages", [])
        out = []
        for m in ids:
            msg = self.req("GET", f"messages/{m['id']}", {
                "format": "metadata",
                "metadataHeaders": ["From", "To", "Subject", "Date"]})
            out.append(summarize(msg))
            if pace_s:
                self.sleep(pace_s)
        return out

    def get_message(self, message_id, full=False, text_max=65536):
        """One message: metadata summary always; full=True adds the
        decoded text body (capped at text_max chars)."""
        if full:
            msg = self.req("GET", f"messages/{message_id}",
                           {"format": "full"})
        else:
            msg = self.req("GET", f"messages/{message_id}", {
                "format": "metadata",
                "metadataHeaders": ["From", "To", "Cc", "Subject", "Date"]})
        out = summarize(msg)
        out["labels"] = msg.get("labelIds", [])
        out["internalDate"] = msg.get("internalDate")
        if full:
            out["text"] = body_text(msg.get("payload") or {})[:text_max]
        return out

    # -- writes --------------------------------------------------------

    def send(self, to, subject="", body="", cc=None, bcc=None):
        """messages.send — raw RFC822 (text/plain; charset=utf-8)."""
        to = ",".join(a.strip() for a in str(to).split(",") if a.strip())
        if not to:
            raise ValueError("send needs a 'to' address")
        if not body:
            raise ValueError("send needs a 'body'")
        raw = (f"To: {to}\r\n"
               + (f"Cc: {cc}\r\n" if cc else "")
               + (f"Bcc: {bcc}\r\n" if bcc else "")
               + f"Subject: {subject or ''}\r\n"
               + "Content-Type: text/plain; charset=utf-8\r\n\r\n"
               + body)
        return self.req("POST", "messages/send",
                        body={"raw": base64.urlsafe_b64encode(
                            raw.encode()).decode()})
