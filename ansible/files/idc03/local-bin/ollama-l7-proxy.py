#!/usr/bin/env python3
"""ollama-l7-proxy — Host-rewriting HTTP reverse proxy for ollama.

ollama 403s any request whose Host header is not localhost-ish (DNS-rebinding
guard). Consumers reach the Colab tunnel via upstream-fwd-11448 with
Host=100.102.134.91:11448 -> 403. This proxy rewrites Host to
127.0.0.1:11434 and streams requests/responses (SSE-safe).
OPS-3166. Listens 127.0.0.1:11449 -> 127.0.0.1:11434.
"""
import http.client, http.server, sys, threading

LISTEN = ("127.0.0.1", 11449)
TARGET = ("127.0.0.1", 11434)
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "te", "trailers", "transfer-encoding", "upgrade", "content-length",
       "host"}

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _proxy(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        conn = http.client.HTTPConnection(*TARGET, timeout=300)
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in HOP}
        headers["Host"] = "127.0.0.1:11434"
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except Exception as e:
            self.send_error(502, f"upstream: {e}")
            return
        self.send_response(resp.status, resp.reason)
        for k, v in resp.getheaders():
            if k.lower() not in HOP:
                self.send_header(k, v)
        # No Content-Length forwarded: stream till upstream closes.
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _proxy

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

if __name__ == "__main__":
    http.server.ThreadingHTTPServer(LISTEN, Handler).serve_forever()
