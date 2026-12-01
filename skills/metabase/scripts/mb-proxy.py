#!/usr/bin/env python3
"""Local Metabase proxy that adds an API-key header, so the key never enters a tool call.

Usage: mb-proxy.py HEADER_FILE PORT UPSTREAM_URL

HEADER_FILE holds one line, "x-api-key: <key>", and must not be readable by
group or others (mode 0600). The proxy binds 127.0.0.1 only. For each request
it refuses (403) a request whose Host is not 127.0.0.1:PORT or
localhost:PORT, or whose Origin or Sec-Fetch-Site shows another site, so a
web page cannot use the key through DNS rebinding or a cross-site request. It
refuses (400) a target that is not a path and a body without a valid
Content-Length, and closes the connection after each refusal.
Otherwise it forwards the method, path, query and body to UPSTREAM_URL, sets
the x-api-key header, removes cookies in both directions, drops hop-by-hop headers,
and does not follow redirects. A plain-http (loopback) upstream is reached
directly, never through an http_proxy variable; an https upstream honours the
proxy variables, and its key stays inside the TLS tunnel. Any process on this
machine can reach the port, so run the proxy only on a machine whose other
users you trust. It logs the method, path and status, never a header. Standard
library only.
"""

import http.server
import ipaddress
import os
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "trailers", "transfer-encoding", "upgrade",
}
# Request headers the proxy sets or must not forward. accept-encoding is
# dropped so that the upstream sends an uncompressed body.
DROP_REQUEST = HOP_BY_HOP | {"host", "content-length", "cookie", "x-api-key", "accept-encoding"}
# Response headers the proxy rewrites or must not forward to a page on
# 127.0.0.1: the upstream's CSP and HSTS name its own origin, and the local
# server sends its own date and server headers.
DROP_RESPONSE = HOP_BY_HOP | {
    "content-length", "content-encoding", "set-cookie",
    "content-security-policy", "strict-transport-security", "date", "server",
}
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")


class ProxyError(Exception):
    """A setup error. Its message never holds the key."""


def read_key(path):
    try:
        info = os.stat(path)
    except OSError as error:
        raise ProxyError(f"cannot read the header file: {error.strerror}") from None
    if info.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ProxyError("the header file is readable by group or others; run chmod 600 on it")
    with open(path, encoding="utf-8") as handle:
        line = handle.read().strip()
    name, sep, value = line.partition(":")
    if not sep or name.strip().lower() != "x-api-key" or not value.strip() or "\n" in line:
        raise ProxyError("the header file must hold exactly one line: x-api-key: <key>")
    return value.strip()


def check_upstream(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ProxyError("UPSTREAM_URL must be an http or https URL")
    if parts.scheme == "http" and not is_loopback(parts.hostname):
        raise ProxyError("plain http is allowed only for a loopback upstream")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise ProxyError("UPSTREAM_URL must not hold a query, fragment or credentials")
    return url.rstrip("/")


def is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Return 3xx responses to the browser; never resend the key to another URL."""

    def redirect_request(self, *args, **kwargs):
        return None


def local_origins(port):
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
    return set(hosts), {"http://" + host for host in hosts}


def make_opener(upstream):
    handlers = [NoRedirect]
    if upstream.startswith("http://"):
        # check_upstream allows plain http only for loopback. Connect directly:
        # an http_proxy variable must not receive the key in plain text.
        handlers.insert(0, urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def make_handler(key, upstream):
    opener = make_opener(upstream)

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def allowed(self):
            # A page on another site must not reach the key: DNS rebinding sends
            # a foreign Host, and a cross-site request sends a foreign Origin or
            # Sec-Fetch-Site. Tools such as curl send neither Origin header.
            hosts, origins = local_origins(self.server.server_address[1])
            if self.headers.get("Host") not in hosts:
                return False
            origin = self.headers.get("Origin")
            if origin is not None and origin not in origins:
                return False
            return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

        def refuse(self, status, message):
            # Close the connection: an unread body must not be parsed as a
            # second request that skips these checks.
            self.close_connection = True
            data = f"mb-proxy: {message}\n".encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def body_length(self):
            if "Transfer-Encoding" in self.headers:
                return None
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            return length if length >= 0 else None

        def forward(self):
            # The target must be a path: upstream + "@host/x" would name another
            # host, and an absolute-form target would ignore the upstream.
            if not self.path.startswith("/"):
                return self.refuse(400, "the request target must be a path")
            if not self.path.isascii():
                return self.refuse(400, "the request target must be ASCII; percent-encode it")
            if not self.allowed():
                return self.refuse(403, "foreign host or origin")
            length = self.body_length()
            if length is None:
                return self.refuse(400, "a request body needs a valid Content-Length")
            body = self.rfile.read(length) if length else None
            named = {
                token.strip().lower()
                for line in self.headers.get_all("Connection", [])
                for token in line.split(",")
            }
            headers = {
                k: v for k, v in self.headers.items()
                if k.lower() not in DROP_REQUEST and k.lower() not in named
            }
            headers["x-api-key"] = key
            request = urllib.request.Request(upstream + self.path, data=body, headers=headers, method=self.command)
            try:
                response = opener.open(request, timeout=300)
            except urllib.error.HTTPError as error:
                response = error
            except (urllib.error.URLError, OSError) as error:
                reason = getattr(error, "reason", error)
                self.reply(502, {"Content-Type": "text/plain; charset=utf-8"}, f"upstream error: {reason}\n".encode())
                return
            with response:
                data = response.read()
                status = response.status if hasattr(response, "status") else response.code
                self.reply(status, response.headers, data)

        def reply(self, status, headers, data):
            named = {v.strip().lower() for v in (headers.get("Connection") or "").split(",")}
            self.send_response(status)
            for k, v in headers.items():
                low = k.lower()
                if low in DROP_RESPONSE or low in named:
                    continue
                if low == "location" and (v == upstream or v.startswith(upstream + "/")):
                    v = v[len(upstream):] or "/"
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def log_message(self, fmt, *args):
            # BaseHTTPRequestHandler logs the request line only; no headers.
            sys.stderr.write("mb-proxy: " + (fmt % args) + "\n")

    for method in METHODS:
        setattr(Handler, "do_" + method, Handler.forward)
    return Handler


def make_server(key, port, upstream):
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(key, upstream))


def main(argv):
    if len(argv) != 4:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        key = read_key(argv[1])
        upstream = check_upstream(argv[3])
        port = int(argv[2])
        if not 0 < port < 65536:
            raise ValueError
    except ProxyError as error:
        print(f"mb-proxy: {error}", file=sys.stderr)
        return 2
    except ValueError:
        print("mb-proxy: PORT must be 1-65535", file=sys.stderr)
        return 2
    server = make_server(key, port, upstream)
    print(f"mb-proxy: http://127.0.0.1:{port} -> {upstream}", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
