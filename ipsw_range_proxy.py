#!/usr/bin/env python3
"""Tiny HTTP range proxy for Apple CDN IPSW URLs.

Apple's CDN answers byte-range requests (206 Partial Content) correctly, but its
HEAD response omits `Accept-Ranges: bytes`. The Go remote-zip reader used by
`ipsw --remote` refuses the URL based on that header. This proxy fixes only that
header while streaming all GETs (and their Range headers) straight through.
"""
import http.server
import os
import sys
import urllib.error
import urllib.request

UPSTREAM = os.environ.get("UPSTREAM_URL", "")
PORT = int(os.environ.get("PORT", "8787"))


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("proxy: " + (fmt % args) + "\n")

    def _upstream(self, method):
        headers = {}
        for key in ("Range", "If-Range", "If-None-Match", "If-Modified-Since"):
            value = self.headers.get(key)
            if value:
                headers[key] = value
        req = urllib.request.Request(UPSTREAM, headers=headers, method=method)
        return urllib.request.urlopen(req, timeout=60)

    def _send_headers(self, resp, method):
        self.send_response(resp.status)
        for key, value in resp.headers.items():
            low = key.lower()
            if low in ("transfer-encoding", "connection", "content-encoding"):
                continue
            self.send_header(key, value)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_HEAD(self):
        try:
            with self._upstream("HEAD") as resp:
                self._send_headers(resp, "HEAD")
        except urllib.error.HTTPError as e:
            self.send_error(e.code, e.reason)
        except Exception as e:
            self.send_error(502, str(e))

    def do_GET(self):
        try:
            with self._upstream("GET") as resp:
                self._send_headers(resp, "GET")
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except urllib.error.HTTPError as e:
            self.send_error(e.code, e.reason)
        except Exception as e:
            self.send_error(502, str(e))


if __name__ == "__main__":
    if not UPSTREAM:
        raise SystemExit("UPSTREAM_URL is required")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"listening on 127.0.0.1:{PORT} -> {UPSTREAM}", flush=True)
    server.serve_forever()