"""第 3 步原型：本地 Armor 网关（Codex 自定义 provider -> 本网关 -> ChatGPT Codex 后端）。

用法（opt-in，不改默认配置）：
    python3 armor.py gateway --port 8788 --log reports/gateway.jsonl

Codex 侧用 `-c` 覆盖临时走网关（或写入 [model_providers.armor-gateway]）：
    ARMOR_GATEWAY_KEY=dummy codex exec \
        -c 'model_provider="armor-gateway"' \
        -c 'model_providers.armor-gateway.name="armor-gateway"' \
        -c 'model_providers.armor-gateway.base_url="http://127.0.0.1:8788/v1"' \
        -c 'model_providers.armor-gateway.wire_api="responses"' \
        -c 'model_providers.armor-gateway.env_key="ARMOR_GATEWAY_KEY"' \
        "你好 白"
"""
from __future__ import annotations

import http.client
import json
import ssl
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT_AUTH_PATH = Path.home() / ".codex" / "auth.json"
DEFAULT_UPSTREAM_BASE = "https://chatgpt.com/backend-api/codex"


def load_auth(path=None):
    """从 ~/.codex/auth.json 读 ChatGPT OAuth 凭据（不打印、不落盘）。"""
    p = Path(path) if path else DEFAULT_AUTH_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    tokens = data.get("tokens") or {}
    access = tokens.get("access_token") or data.get("OPENAI_API_KEY")
    if not access:
        raise RuntimeError("auth.json 中没有可用的 access_token / OPENAI_API_KEY")
    return {"access_token": access, "account_id": tokens.get("account_id")}


def _default_rewrite(payload):
    """出站改写钩子：默认调用 armory.rewrites.rewrite_payload（定向改写 + 通用术语归一化）。"""
    from .rewrites import rewrite_payload

    return rewrite_payload(payload)


def make_handler(upstream_base=DEFAULT_UPSTREAM_BASE, auth_loader=load_auth, log_path=None, rewrite=None):
    parsed = urllib.parse.urlparse(upstream_base)
    rewrite = rewrite or _default_rewrite

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[armor-gateway] " + (fmt % args) + "\n")

        def _forward(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = self.path
            if path.startswith("/v1/"):
                path = path[3:]
            if not path.startswith("/"):
                path = "/" + path

            notes = []
            payload = None
            if body:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except Exception:
                    payload = None
            if payload is not None:
                payload, notes = rewrite(payload)
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

            try:
                auth = auth_loader()
            except Exception as exc:  # noqa: BLE001
                self.send_error(502, "armor gateway auth error: %s" % exc)
                return

            headers = {
                "Authorization": "Bearer %s" % auth["access_token"],
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Accept-Encoding": "identity",
                "Connection": "close",
                "originator": self.headers.get("originator") or "codex_cli_rs",
            }
            if body or method in ("POST", "PUT", "PATCH"):
                headers["Content-Length"] = str(len(body))
            if auth.get("account_id"):
                headers["chatgpt-account-id"] = auth["account_id"]
            for k in (
                "version",
                "session_id",
                "conversation_id",
                "x-client-request-id",
            ):
                if self.headers.get(k):
                    headers[k] = self.headers.get(k)

            upstream_path = parsed.path.rstrip("/") + path
            if parsed.query:
                upstream_path += "?" + parsed.query

            conn = http.client.HTTPSConnection(
                parsed.hostname, parsed.port or 443, timeout=600, context=ssl.create_default_context()
            )
            try:
                conn.request(method, upstream_path, body=body if body else None, headers=headers)
                resp = conn.getresponse()
                if log_path:
                    try:
                        with Path(log_path).open("a", encoding="utf-8") as fh:
                            fh.write(
                                json.dumps(
                                    {
                                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                        "incoming": self.path,
                                        "upstream": upstream_path,
                                        "status": resp.status,
                                        "notes": notes,
                                        "model": (payload or {}).get("model") if isinstance(payload, dict) else None,
                                        "stream": (payload or {}).get("stream") if isinstance(payload, dict) else None,
                                        "req_bytes": len(body),
                                        "incoming_headers": sorted(k.lower() for k in self.headers.keys()),
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                    except Exception:
                        pass
                self.send_response(resp.status, resp.reason)
                for k, v in resp.getheaders():
                    if k.lower() in ("transfer-encoding", "content-length", "connection", "content-encoding"):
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
                    self.send_error(502, "armor gateway upstream error: %s" % exc)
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


def serve(host="127.0.0.1", port=8788, upstream_base=DEFAULT_UPSTREAM_BASE, log_path=None, rewrite=None, auth_path=None):
    handler = make_handler(
        upstream_base=upstream_base,
        auth_loader=lambda: load_auth(auth_path),
        log_path=log_path,
        rewrite=rewrite,
    )
    srv = ThreadingHTTPServer((host, port), handler)
    print("armor-gateway on http://%s:%d -> %s" % (host, port, upstream_base), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
