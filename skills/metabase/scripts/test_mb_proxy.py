#!/usr/bin/env python3
"""Tests for mb-proxy.py against a fake upstream on 127.0.0.1. No network."""

import contextlib
import http.client
import http.server
import importlib.util
import io
import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("mb_proxy", HERE / "mb-proxy.py")
mb_proxy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mb_proxy)

KEY = "mb_TESTKEY_not_a_real_key"


class Upstream(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen = []

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode() if length else ""
        Upstream.seen.append({"method": self.command, "path": self.path,
                              "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", self.server.base + "/next")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = json.dumps({"ok": True}).encode()
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", "metabase.SESSION=abc; HttpOnly")
        self.send_header("Content-Security-Policy", "default-src 'self'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = answer

    def log_message(self, *args):
        pass


def serve(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


class ProxyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        cls.upstream.base = f"http://127.0.0.1:{cls.upstream.server_address[1]}"
        serve(cls.upstream)
        cls.log = io.StringIO()
        cls.patch = mock.patch.object(mb_proxy.sys, "stderr", cls.log)
        cls.patch.start()
        cls.proxy = mb_proxy.make_server(KEY, 0, cls.upstream.base)
        serve(cls.proxy)
        cls.port = cls.proxy.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.proxy.server_close()
        cls.upstream.shutdown()
        cls.upstream.server_close()
        cls.patch.stop()

    def setUp(self):
        Upstream.seen.clear()

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response, data

    def test_refuses_foreign_host_and_origin(self):
        local = f"127.0.0.1:{self.port}"
        cases = (
            {"Host": f"attacker.example:{self.port}"},
            {"Host": local, "Origin": "https://attacker.example"},
            {"Host": local, "Origin": f"http://127.0.0.1:{self.port + 1}"},
            {"Host": local, "Sec-Fetch-Site": "cross-site"},
            {"Host": local, "Sec-Fetch-Site": "same-site"},
        )
        for headers in cases:
            with self.subTest(headers=headers):
                response, _ = self.call("PUT", "/api/card/1", body="{}", headers=headers)
                self.assertEqual(response.status, 403)
        self.assertEqual(Upstream.seen, [])

    def raw(self, data):
        # Read until the proxy closes the connection, or for at most 3 s when
        # it keeps the connection open.
        with socket.create_connection(("127.0.0.1", self.port), timeout=3) as conn:
            conn.sendall(data)
            chunks = []
            while True:
                try:
                    chunk = conn.recv(65536)
                except TimeoutError:
                    break
                if not chunk:
                    break
                chunks.append(chunk)
        return b"".join(chunks)

    def test_refusal_closes_connection_before_a_smuggled_request(self):
        inner = f"PUT /api/card/1 HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nContent-Length: 0\r\n\r\n"
        outer = (f"POST /api/dataset HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                 f"Origin: https://attacker.example\r\nContent-Type: text/plain\r\n"
                 f"Content-Length: {len(inner)}\r\n\r\n{inner}")
        reply = self.raw(outer.encode())
        self.assertTrue(reply.startswith(b"HTTP/1.1 403"))
        self.assertEqual(reply.count(b"HTTP/1.1 "), 1)
        self.assertEqual(Upstream.seen, [])

    def test_refuses_targets_that_are_not_paths(self):
        for target in ("@evil.example/x", "http://evil.example/x"):
            with self.subTest(target=target):
                reply = self.raw(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode())
                self.assertTrue(reply.startswith(b"HTTP/1.1 400"))
        self.assertEqual(Upstream.seen, [])

    def test_refuses_non_ascii_targets_with_a_reply(self):
        # http.client cannot send a non-ASCII target: without a refusal the
        # handler thread dies and the client gets an empty reply.
        reply = self.raw(f"GET /café HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode("latin-1"))
        self.assertTrue(reply.startswith(b"HTTP/1.1 400"))
        self.assertEqual(Upstream.seen, [])

    def test_refuses_bodies_without_valid_length(self):
        for header in ("Transfer-Encoding: chunked", "Content-Length: -1", "Content-Length: x"):
            with self.subTest(header=header):
                reply = self.raw(f"POST /api/dataset HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n{header}\r\n\r\n0\r\n\r\n".encode())
                self.assertTrue(reply.startswith(b"HTTP/1.1 400"))
        self.assertEqual(Upstream.seen, [])

    def test_allows_local_browser_requests(self):
        for host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            with self.subTest(host=host):
                response, _ = self.call("POST", "/api/dataset", body="{}", headers={
                    "Host": host, "Origin": "http://" + host, "Sec-Fetch-Site": "same-origin"})
                self.assertEqual(response.status, 200)
        response, _ = self.call("GET", "/dashboard/1", headers={"Sec-Fetch-Site": "none"})
        self.assertEqual(response.status, 200)

    def test_binds_loopback_only(self):
        self.assertEqual(self.proxy.server_address[0], "127.0.0.1")

    def test_adds_key_and_strips_cookies(self):
        response, data = self.call("GET", "/api/user/current?x=1", headers={
            "Cookie": "metabase.SESSION=browser", "X-Api-Key": "client-value"})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data), {"ok": True})
        seen = Upstream.seen[-1]
        self.assertEqual(seen["path"], "/api/user/current?x=1")
        self.assertEqual(seen["headers"]["x-api-key"], KEY)
        self.assertNotIn("cookie", seen["headers"])
        self.assertIsNone(response.getheader("Set-Cookie"))
        self.assertIsNone(response.getheader("Content-Security-Policy"))

    def test_forwards_method_and_body(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                body = json.dumps({"archived": True})
                response, _ = self.call(method, "/api/card/1", body=body,
                                        headers={"Content-Type": "application/json"})
                self.assertEqual(response.status, 200)
                self.assertEqual(Upstream.seen[-1]["method"], method)
                self.assertEqual(Upstream.seen[-1]["body"], body)

    def test_head_has_no_body(self):
        response, data = self.call("HEAD", "/api/health")
        self.assertEqual(response.status, 200)
        self.assertEqual(data, b"")

    def test_passes_error_status(self):
        response, _ = self.call("GET", "/missing")
        self.assertEqual(response.status, 404)

    def test_drops_hop_by_hop_headers(self):
        self.call("GET", "/api/x", headers={"Connection": "keep-alive, X-Secret-Hop",
                                            "X-Secret-Hop": "1", "TE": "trailers"})
        seen = Upstream.seen[-1]["headers"]
        self.assertNotIn("x-secret-hop", seen)
        self.assertNotIn("te", seen)

    def test_does_not_follow_redirects(self):
        response, _ = self.call("GET", "/redirect")
        self.assertEqual(response.status, 302)
        self.assertEqual(response.getheader("Location"), "/next")
        self.assertEqual([s["path"] for s in Upstream.seen], ["/redirect"])

    def test_never_logs_key(self):
        self.call("GET", "/api/log-check")
        self.assertIn("/api/log-check", self.log.getvalue())
        self.assertNotIn(KEY, self.log.getvalue())


class EnvironmentProxyTest(unittest.TestCase):
    def test_plain_http_upstream_bypasses_environment_proxies(self):
        # check_upstream allows plain http only for loopback. An http_proxy
        # variable must not receive the key that goes to such an upstream.
        env_proxy_hits = []

        class EnvironmentProxy(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                env_proxy_hits.append(self.path)
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        env_proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), EnvironmentProxy)
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        upstream.base = f"http://127.0.0.1:{upstream.server_address[1]}"
        proxy_url = f"http://127.0.0.1:{env_proxy.server_address[1]}"
        environment = {"http_proxy": proxy_url, "HTTP_PROXY": proxy_url, "no_proxy": "", "NO_PROXY": ""}
        quiet = mock.patch.object(mb_proxy.sys, "stderr", io.StringIO())
        quiet.start()
        self.addCleanup(quiet.stop)
        # urllib reads no_proxy again for each request, so the variables stay
        # set until the test ends.
        variables = mock.patch.dict(os.environ, environment)
        variables.start()
        self.addCleanup(variables.stop)
        proxy = mb_proxy.make_server(KEY, 0, upstream.base)
        for server in (env_proxy, upstream, proxy):
            serve(server)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        Upstream.seen.clear()
        conn = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=10)
        conn.request("GET", "/api/user/current")
        conn.getresponse().read()
        conn.close()
        self.assertEqual(env_proxy_hits, [])
        self.assertEqual([seen["path"] for seen in Upstream.seen], ["/api/user/current"])
        self.assertEqual(Upstream.seen[0]["headers"]["x-api-key"], KEY)


class SetupTest(unittest.TestCase):
    def header_file(self, text, mode):
        handle = tempfile.NamedTemporaryFile("w", delete=False)
        handle.write(text)
        handle.close()
        os.chmod(handle.name, mode)
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_reads_private_header_file(self):
        self.assertEqual(mb_proxy.read_key(self.header_file(f"x-api-key: {KEY}\n", 0o600)), KEY)

    def test_refuses_readable_header_file(self):
        with self.assertRaises(mb_proxy.ProxyError) as caught:
            mb_proxy.read_key(self.header_file(f"x-api-key: {KEY}\n", 0o644))
        self.assertNotIn(KEY, str(caught.exception))

    def test_refuses_malformed_header_file(self):
        for text in (KEY, f"authorization: {KEY}", "x-api-key:", f"x-api-key: {KEY}\nx: y"):
            with self.subTest(text=text.replace(KEY, "KEY")):
                with self.assertRaises(mb_proxy.ProxyError) as caught:
                    mb_proxy.read_key(self.header_file(text, 0o600))
                self.assertNotIn(KEY, str(caught.exception))

    def test_upstream_rules(self):
        self.assertEqual(mb_proxy.check_upstream("https://mb.example.com/"), "https://mb.example.com")
        self.assertEqual(mb_proxy.check_upstream("http://127.0.0.1:3000"), "http://127.0.0.1:3000")
        for bad in ("http://mb.example.com", "ftp://x", "https://u:p@mb.example.com", "https://mb.example.com/?a=1"):
            with self.subTest(url=bad):
                with self.assertRaises(mb_proxy.ProxyError):
                    mb_proxy.check_upstream(bad)

    def test_main_rejects_bad_port_without_starting(self):
        path = self.header_file(f"x-api-key: {KEY}\n", 0o600)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(mb_proxy.main(["mb-proxy.py", path, "0", "https://mb.example.com"]), 2)
        self.assertNotIn(KEY, err.getvalue())


if __name__ == "__main__":
    unittest.main()
