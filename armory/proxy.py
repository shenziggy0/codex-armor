"""可选本地归一化反向代理（实验性，默认关闭）：转发前把请求体中的文本字段做归一化。

用 Codex 官方配置把它挂到自定义 provider 的 base_url 上时需自行承担兼容性风险。
"""
from __future__ import annotations

import http.client
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .normalize import NOTE, normalize_text

TEXT_KEYS = {"input", "instructions", "messages", "prompt", "system", "content", "text"}


def normalize_payload(obj):
    hits = {}

    def walk(x, key=None):
        if isinstance(x, str):
            if key in TEXT_KEYS:
                y, lg = normalize_text(x)
                if lg:
                    hits.update(lg)
                return y
            return x
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {k: walk(v, k) for k, v in x.items()}
        return x

    new = walk(obj)
    if hits and isinstance(new, dict):
        if isinstance(new.get("instructions"), str):
            new["instructions"] = new["instructions"] + NOTE
        elif isinstance(new.get("input"), str):
            new["input"] = new["input"] + NOTE
        elif isinstance(new.get("messages"), list):
            for m in reversed(new["messages"]):
                if isinstance(m, dict) and isinstance(m.get("content"), str):
                    m["content"] = m["content"] + NOTE
                    break
    return new, hits


def make_handler(upstream: str):
    parsed = urllib.parse.urlparse(upstream)
    https = parsed.scheme == "https"
    host = parsed.hostname or "api.openai.com"
    port = parsed.port or (443 if https else 80)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[armor-proxy] " + (fmt % args) + "\n")

        def _forward(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            if method == "POST" and body:
                try:
                    payload = json.loads(body.decode("utf-8"))
                    new_payload, hits = normalize_payload(payload)
                    if hits:
                        body = json.dumps(new_payload, ensure_ascii=False).encode("utf-8")
                except Exception:
                    pass
            conn_cls = http.client.HTTPSConnection if https else http.client.HTTPConnection
            conn = conn_cls(host, port, timeout=600)
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in ("host", "content-length", "connection", "accept-encoding")
            }
            headers["Connection"] = "close"
            if body or method in ("POST", "PUT", "PATCH"):
                headers["Content-Length"] = str(len(body))
            try:
                conn.request(method, self.path, body=body if body else None, headers=headers)
                resp = conn.getresponse()
                self.send_response(resp.status, resp.reason)
                for k, v in resp.getheaders():
                    if k.lower() in ("transfer-encoding", "content-length", "connection"):
                        continue
                    self.send_header(k, v)
                self.send_header("Connection", "close")
                self.end_headers()
                while True:
                    chunk = resp.read(1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except Exception as exc:  # noqa: BLE001
                try:
                    self.send_error(502, "armor proxy upstream error: %s" % exc)
                except Exception:
                    pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
                self.close_connection = True

        def do_POST(self):
            self._forward("POST")

        def do_GET(self):
            self._forward("GET")

    return Handler


def serve(port=8787, upstream="https://api.openai.com", host="127.0.0.1"):
    srv = ThreadingHTTPServer((host, port), make_handler(upstream))
    print("codex-armor proxy on http://%s:%d -> %s" % (host, port, upstream), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
