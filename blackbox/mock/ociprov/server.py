# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The two HTTP listeners of the mock: the OCI API (optionally TLS) and the control interface (plain HTTP, token, separate address)."""
import hmac
import http.server
import json
import ssl
import sys
import threading
import time

MAX_BODY = 4 * 1024 * 1024


class Server(http.server.ThreadingHTTPServer):
    """A threaded HTTP server; TLS, when configured, is negotiated in the connection's own thread so a slow or plain-text client cannot stall accept()."""
    daemon_threads = True
    tls_context = None

    def finish_request(self, request, client_address):
        if self.tls_context is not None:
            request.settimeout(10)
            request = self.tls_context.wrap_socket(request, server_side=True)
            request.settimeout(None)
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address):
        err = sys.exc_info()[1]
        if isinstance(err, (ssl.SSLError, ConnectionError, TimeoutError, OSError)):
            return  # a client that hung up, spoke plain text to the TLS port or sent a broken handshake: not the mock's fault
        super().handle_error(request, client_address)


def _lower(h):
    return {k.lower(): v for k, v in h.items()}


def api_handler(mock):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _serve(self):
            n = int(self.headers.get("content-length") or 0)
            if n > MAX_BODY:
                self.close_connection = True
                return
            body = self.rfile.read(n) if n else b""
            reply = mock.api(self.command, self.path, _lower(self.headers), body)
            act = reply.action or ""
            if act.startswith("delay"):
                time.sleep(int(act.split(":")[1]) / 1000.0)
                act = "drop"
            if act == "drop":
                self.close_connection = True
                return
            raw = reply.body
            self.send_response(reply.status)
            for k, v in reply.headers.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            if act == "truncate":
                self.wfile.write(raw[: max(1, len(raw) // 2)])
                self.wfile.flush()
                self.close_connection = True
                return
            if self.command != "HEAD":
                self.wfile.write(raw)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _serve

    return H


def control_handler(mock, token):
    class C(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, status, obj):
            raw = json.dumps(obj, sort_keys=True).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _serve(self):
            n = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(n) if n and n <= MAX_BODY else b""
            if not hmac.compare_digest(self.headers.get("x-ctl-token", ""), token):
                return self._send(403, {"error": "control token required"})
            try:
                body = json.loads(raw) if raw else None
            except ValueError:
                return self._send(400, {"error": "bad json"})
            status, obj = mock.control(self.command, self.path, body)
            self._send(status, obj)

        do_GET = do_POST = do_DELETE = _serve

    return C


class Running:
    def __init__(self, mock, api_addr, ctl_addr, ctl_token, tls=None):
        self.api = Server(api_addr, api_handler(mock))
        if tls:
            c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            c.load_cert_chain(tls[0], tls[1])
            self.api.tls_context = c
        self.ctl = Server(ctl_addr, control_handler(mock, ctl_token))
        self.threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (self.api, self.ctl)]

    def start(self):
        for t in self.threads:
            t.start()
        return self

    def ports(self):
        return self.api.server_address[1], self.ctl.server_address[1]

    def stop(self):
        for s in (self.api, self.ctl):
            s.shutdown()
            s.server_close()
