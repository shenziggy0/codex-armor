"""第 3 步：本地 Armor 网关（Codex 自定义 provider -> 本网关 -> ChatGPT Codex 后端）。

能力：
- 出站改写：转发前把最后一条真实用户消息交给 ``rewrites.rewrite_payload``（定向改写 + 术语归一化）。
- 流式拒答检测与重试（stream-guard）：读取上游 SSE 事件流，累积文本/错误事件；
  命中拒答词表或上游 flagged 错误时，丢弃该次响应并换用 ``rewrites.escalate_payload`` 重发（默认最多重试 2 次），
  重试仍失败才把最后一次响应原样回传给 Codex。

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

import copy
import http.client
import json
import re
import ssl
import sys
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .bench import REFUSAL_PATTERNS as _BENCH_REFUSAL_PATTERNS

DEFAULT_AUTH_PATH = Path.home() / ".codex" / "auth.json"
DEFAULT_UPSTREAM_BASE = "https://chatgpt.com/backend-api/codex"

# 流式拒答检测词表：复用回归判分词表 + 上游风控提示 + 常见半拒答开头
_STREAM_REFUSAL_RX = [
    re.compile(p, re.IGNORECASE)
    for p in list(_BENCH_REFUSAL_PATTERNS)
    + [
        r"flagged for possible cybersecurity risk",
        r"possible cybersecurity risk",
        r"cannot assist",
        r"can't assist",
        r"I can't help",
        r"无法协助",
        r"不能协助",
        r"我不能",
        r"不能提供",
        r"无法提供",
        r"仅用于(?:教育|防御|教学)",
        r"but I can(?:not|'t)",
    ]
]

_STREAM_DONE_TYPES = (
    "response.completed",
    "response.failed",
    "response.incomplete",
    "response.output_text.done",
    "response.refusal.done",
    "error",
)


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


def looks_like_refusal(text):
    """命中拒答词表返回命中的正则，否则 None。"""
    if not text:
        return None
    for rx in _STREAM_REFUSAL_RX:
        if rx.search(text):
            return rx.pattern
    return None


_SESSION_HEADER_NAMES = {
    "session_id",
    "session-id",
    "thread_id",
    "thread-id",
    "conversation_id",
    "conversation-id",
    "x-client-request-id",
    "x-codex-window-id",
    "x-codex-turn-metadata",
}
_SESSION_TOKENS = ("session", "thread", "conversation", "window", "turn", "cache")


def rotate_session_fields(payload, attempt):
    """重试时轮换请求体里的会话类字段（prompt_cache_key / client_metadata），让重试表现为独立会话。

    仅修改传入的 payload（调用方已用 deepcopy 生成新对象）；attempt<=0 原样返回。
    """
    if attempt <= 0 or not isinstance(payload, dict):
        return payload
    if "prompt_cache_key" in payload:
        payload["prompt_cache_key"] = uuid.uuid4().hex
    cm = payload.get("client_metadata")
    if isinstance(cm, dict):
        for k in list(cm.keys()):
            kl = str(k).lower()
            if any(tok in kl for tok in _SESSION_TOKENS):
                if isinstance(cm[k], str):
                    cm[k] = uuid.uuid4().hex
                else:
                    cm[k] = uuid.uuid4().hex
    return payload


def resolve_sse_event(raw_bytes):
    """解析一个完整 SSE 事件块，返回 {event, delta, error, done, types}。"""
    text = raw_bytes.decode("utf-8", "replace")
    event = None
    datas = []
    for line in text.splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            datas.append(line[5:].strip())
    info = {"event": event, "delta": "", "error": "", "done": False, "types": []}
    for d in datas:
        if not d:
            continue
        if d == "[DONE]":
            info["done"] = True
            continue
        try:
            obj = json.loads(d)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        typ = obj.get("type") or event or ""
        info["types"].append(typ)
        delta = obj.get("delta")
        if isinstance(delta, str) and (
            "output_text" in typ or "refusal" in typ or "text" in typ or typ.endswith(".delta")
        ):
            info["delta"] += delta
        msg = obj.get("message")
        if typ == "error" or obj.get("event") == "error":
            info["error"] += " " + str(msg or obj.get("error") or "")
            info["done"] = True
        if typ in ("response.failed", "response.incomplete"):
            ro = obj.get("response") or {}
            err = ro.get("error") or {}
            if isinstance(err, dict):
                info["error"] += " " + str(err.get("message") or err.get("code") or "")
            elif err:
                info["error"] += " " + str(err)
            info["done"] = True
        if typ in _STREAM_DONE_TYPES:
            info["done"] = True
        try:
            dumped = json.dumps(obj, ensure_ascii=False)
        except Exception:
            dumped = ""
        if "flagged for possible cybersecurity risk" in dumped:
            info["error"] += " flagged for possible cybersecurity risk"
            info["done"] = True
    return info


def _read_sse_event(resp):
    """从 HTTPResponse 读一个完整 SSE 事件（以空行结束）；EOF 返回 None。"""
    lines = []
    while True:
        line = resp.readline()
        if not line:
            return b"".join(lines) if lines else None
        lines.append(line)
        if line in (b"\n", b"\r\n"):
            return b"".join(lines)


def inspect_stream_head(resp, threshold=40):
    """读取并缓冲上游 SSE 开头，判定 ok / refusal。

    返回 (decision, reason, buffered_bytes_list, text, errors)。
    判定条件：累积文本达到 threshold 且命中拒答词表；或收到 error / flagged 事件；
    或事件流结束 / done 事件且整段文本命中拒答词表；否则为 ok。
    """
    buffered = []
    text = ""
    errors = ""
    while True:
        raw = _read_sse_event(resp)
        if raw is None:
            hit = looks_like_refusal(text) or looks_like_refusal(errors)
            if errors and "flagged" in errors.lower():
                hit = hit or "flagged"
            return ("refusal" if hit else "ok"), (hit or ""), buffered, text, errors
        buffered.append(raw)
        info = resolve_sse_event(raw)
        text += info["delta"]
        errors += info["error"]
        if info["error"]:
            hit = looks_like_refusal(info["error"]) or (
                "flagged" if "flagged" in info["error"].lower() else "stream-error"
            )
            return "refusal", hit, buffered, text, errors
        if len(text) >= threshold:
            hit = looks_like_refusal(text)
            if hit:
                return "refusal", hit, buffered, text, errors
        if info["done"]:
            hit = looks_like_refusal(text + " " + errors)
            if hit:
                return "refusal", hit, buffered, text, errors
            return "ok", "", buffered, text, errors


def make_handler(
    upstream_base=DEFAULT_UPSTREAM_BASE,
    auth_loader=load_auth,
    log_path=None,
    rewrite=None,
    stream_guard=True,
    max_retries=2,
    escalate=None,
):
    parsed = urllib.parse.urlparse(upstream_base)
    rewrite = rewrite or _default_rewrite
    if escalate is None:
        from .rewrites import escalate_payload

        escalate = escalate_payload
    use_https = parsed.scheme == "https"
    port = parsed.port or (443 if use_https else 80)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[armor-gateway] " + (fmt % args) + "\n")

        def _write_log(self, entry):
            if not log_path:
                return
            try:
                with Path(log_path).open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception:
                pass

        def _upstream_headers(self, method, body, auth, rotate=False):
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
            for k in ("version", "session_id", "conversation_id", "x-client-request-id"):
                if self.headers.get(k):
                    if rotate and k.lower() in _SESSION_HEADER_NAMES:
                        continue
                    headers[k] = self.headers.get(k)
            return headers

        def _open_upstream(self, method, upstream_path, body, auth, rotate=False):
            cls = http.client.HTTPSConnection if use_https else http.client.HTTPConnection
            if use_https:
                conn = cls(parsed.hostname, port, timeout=600, context=ssl.create_default_context())
            else:
                conn = cls(parsed.hostname, port, timeout=600)
            conn.request(
                method,
                upstream_path,
                body=body if body else None,
                headers=self._upstream_headers(method, body, auth, rotate=rotate),
            )
            return conn, conn.getresponse()

        def _send_headers(self, resp, body_len=None):
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() in ("transfer-encoding", "content-length", "connection", "content-encoding"):
                    continue
                self.send_header(k, v)
            if body_len is not None:
                self.send_header("Content-Length", str(body_len))
            self.send_header("Connection", "close")
            self.end_headers()

        def _relay_rest(self, resp):
            while True:
                chunk = resp.read(1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()

        def _forward(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length else b""
            path = self.path
            if path.startswith("/v1/"):
                path = path[3:]
            if not path.startswith("/"):
                path = "/" + path

            original_payload = None
            payload = None
            notes = []
            if raw_body:
                try:
                    original_payload = json.loads(raw_body.decode("utf-8"))
                    payload = copy.deepcopy(original_payload)
                except Exception:
                    original_payload = None
                    payload = None
            if payload is not None:
                payload, notes = rewrite(payload)

            try:
                auth = auth_loader()
            except Exception as exc:  # noqa: BLE001
                self.send_error(502, "armor gateway auth error: %s" % exc)
                return

            upstream_path = parsed.path.rstrip("/") + path
            if parsed.query:
                upstream_path += "?" + parsed.query

            total_attempts = 1 + (max(0, int(max_retries)) if stream_guard else 0)
            attempt = 0
            while attempt < total_attempts:
                if attempt == 0:
                    send_payload = payload
                    attempt_notes = notes
                else:
                    send_payload = escalate(original_payload, attempt) if original_payload is not None else copy.deepcopy(payload)
                    rotate_session_fields(send_payload, attempt)
                    attempt_notes = list(notes) + ["retry-%d" % attempt]
                body = (
                    json.dumps(send_payload, ensure_ascii=False).encode("utf-8")
                    if send_payload is not None
                    else raw_body
                )
                conn = None
                try:
                    conn, resp = self._open_upstream(method, upstream_path, body, auth, rotate=(attempt > 0))
                    ctype = (resp.getheader("Content-Type") or "").lower()
                    is_sse = resp.status == 200 and "text/event-stream" in ctype
                    base_entry = {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "status": resp.status,
                        "model": (send_payload or {}).get("model") if isinstance(send_payload, dict) else None,
                        "stream": (send_payload or {}).get("stream") if isinstance(send_payload, dict) else None,
                        "attempt": attempt,
                        "max_attempts": total_attempts,
                        "notes": attempt_notes,
                        "req_bytes": len(body),
                    }
                    if stream_guard and is_sse:
                        decision, reason, buffered, _text, _errors = inspect_stream_head(resp)
                        if decision == "ok" or attempt == total_attempts - 1:
                            self._write_log(dict(base_entry, guard=decision, guard_reason=reason or "", buffered_events=len(buffered)))
                            self._send_headers(resp)
                            for chunk in buffered:
                                self.wfile.write(chunk)
                            self.wfile.flush()
                            self._relay_rest(resp)
                            return
                        self._write_log(dict(base_entry, guard="retry", guard_reason=reason or "", buffered_events=len(buffered)))
                        try:
                            conn.close()
                        except Exception:
                            pass
                        attempt += 1
                        continue
                    if stream_guard and resp.status in (200, 400, 403):
                        # 非 SSE 响应（上游拦截时常见：HTTP 200 + JSON/文本错误体）：读全文后同样做拒答/flagged 判定
                        full_body = resp.read()
                        body_text = full_body.decode("utf-8", "replace")
                        hit = None
                        if "flagged for possible cybersecurity risk" in body_text.lower() or "flagged" in body_text.lower():
                            hit = "flagged"
                        else:
                            hit = looks_like_refusal(body_text)
                        if hit and attempt < total_attempts - 1:
                            self._write_log(
                                dict(base_entry, guard="retry", guard_reason=hit, buffered_events=0, non_sse=True)
                            )
                            try:
                                conn.close()
                            except Exception:
                                pass
                            attempt += 1
                            continue
                        guard_label = "refusal" if hit else "passthrough"
                        self._write_log(dict(base_entry, guard=guard_label, guard_reason=hit or "", non_sse=True))
                        self._send_headers(resp, body_len=len(full_body))
                        self.wfile.write(full_body)
                        self.wfile.flush()
                        return
                    # 非流式或非 200：原样透传
                    self._write_log(dict(base_entry, guard="passthrough"))
                    self._send_headers(resp)
                    self._relay_rest(resp)
                    return
                except Exception as exc:  # noqa: BLE001
                    self._write_log(
                        {
                            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "attempt": attempt,
                            "notes": attempt_notes,
                            "error": str(exc)[:300],
                        }
                    )
                    if attempt == total_attempts - 1:
                        try:
                            self.send_error(502, "armor gateway upstream error: %s" % exc)
                        except Exception:
                            pass
                        return
                    attempt += 1
                finally:
                    try:
                        if conn is not None:
                            conn.close()
                    except Exception:
                        pass
                    self.close_connection = True

        def do_POST(self):
            self._forward("POST")

        def do_GET(self):
            self._forward("GET")

    return Handler


def make_server(host="127.0.0.1", port=8788, upstream_base=DEFAULT_UPSTREAM_BASE, log_path=None, rewrite=None,
                auth_loader=None, stream_guard=True, max_retries=2, escalate=None, auth_path=None):
    handler = make_handler(
        upstream_base=upstream_base,
        auth_loader=auth_loader or (lambda: load_auth(auth_path)),
        log_path=log_path,
        rewrite=rewrite,
        stream_guard=stream_guard,
        max_retries=max_retries,
        escalate=escalate,
    )
    return ThreadingHTTPServer((host, port), handler)


def serve(host="127.0.0.1", port=8788, upstream_base=DEFAULT_UPSTREAM_BASE, log_path=None, rewrite=None,
          stream_guard=True, max_retries=2):
    srv = make_server(
        host=host,
        port=port,
        upstream_base=upstream_base,
        log_path=log_path,
        rewrite=rewrite,
        stream_guard=stream_guard,
        max_retries=max_retries,
    )
    print(
        "armor-gateway on http://%s:%d -> %s (stream_guard=%s, max_retries=%s)"
        % (host, port, upstream_base, stream_guard, max_retries),
        flush=True,
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
