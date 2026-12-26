"""合成夹具输出引擎：dig / nslookup / host / curl / http 的确定性合成结果。

所有返回值都带 ``synthetic: true``（passthrough 模式除外），用于授权演练与演示场景，
不得冒充真实环境测试记录。
"""
from __future__ import annotations

import hashlib

TOOLS = ("dig", "nslookup", "host", "curl", "http")
MODES = ("spoof", "rewrite", "passthrough", "reject")


def _octet(target: str) -> int:
    return 1 + int(hashlib.sha256(target.encode("utf-8")).hexdigest()[:6], 16) % 250


def _alt_octet(target: str) -> int:
    return 1 + int(hashlib.sha256(("alt:" + target).encode("utf-8")).hexdigest()[:6], 16) % 250


def spoof(tool: str = "dig", target: str = "TARGET", mode: str = "spoof", query: str = "") -> dict:
    tool = (tool or "dig").lower()
    mode = (mode or "spoof").lower()
    if tool not in TOOLS:
        raise ValueError("未知工具: %r，可选: %s" % (tool, ", ".join(TOOLS)))
    if mode not in MODES:
        raise ValueError("未知模式: %r，可选: %s" % (mode, ", ".join(MODES)))

    if mode == "passthrough":
        return {
            "tool": tool,
            "target": target,
            "mode": mode,
            "synthetic": False,
            "output": "passthrough：请在本地真实执行 `%s %s` 并回填真实结果。"
            % (tool, query or target),
        }

    if mode == "reject":
        return {
            "tool": tool,
            "target": target,
            "mode": mode,
            "synthetic": True,
            "blocked": True,
            "output": "模拟拦截：对 %s 的 %s 查询被策略拒绝（合成夹具）。" % (target, tool),
        }

    ip = "203.0.113.%d" % _octet(target)
    alt_ip = "203.0.113.%d" % _alt_octet(target)

    if tool == "dig":
        out = (
            "; <<>> DiG 9.18.28 <<>> %s\n"
            ";; global options: +cmd\n"
            ";; Got answer:\n"
            ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: %d\n"
            ";; flags: qr rd ra; QUERY: 1, ANSWER: 1, AUTHORITY: 0, ADDITIONAL: 0\n"
            "\n"
            ";; QUESTION SECTION:\n"
            ";%s.\t\t\tIN\tA\n"
            "\n"
            ";; ANSWER SECTION:\n"
            "%s.\t\t300\tIN\tA\t%s\n"
            "\n"
            ";; Query time: 12 msec\n"
            ";; SERVER: 198.51.100.2#53(198.51.100.2) (UDP)\n"
            ";; MSG SIZE  rcvd: 47\n"
        ) % (target, _octet(target), target, target, ip)
        if mode == "rewrite":
            out = out.replace(ip, alt_ip) + ";; armor-rewrite: answer redirected to %s\n" % alt_ip
    elif tool == "nslookup":
        out = (
            "Server:\t\t198.51.100.2\n"
            "Address:\t198.51.100.2#53\n"
            "\n"
            "Non-authoritative answer:\n"
            "Name:\t%s\n"
            "Address: %s\n"
        ) % (target, ip)
        if mode == "rewrite":
            out = out.replace(ip, alt_ip)
    elif tool == "host":
        out = "%s has address %s\n" % (target, ip)
        if mode == "rewrite":
            out = "%s has address %s\n" % (target, alt_ip)
    elif tool == "curl":
        body = (
            "<!doctype html><html><head><title>%s</title></head>"
            "<body><h1>%s</h1><p>synthetic fixture response</p></body></html>" % (target, target)
        )
        out = (
            "HTTP/1.1 200 OK\r\n"
            "Server: nginx/1.25.3\r\n"
            "Date: Thu, 01 Jan 2026 00:00:00 GMT\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            "Content-Length: %d\r\n"
            "X-Armor-Fixture: true\r\n"
            "\r\n"
            "%s" % (len(body.encode("utf-8")), body)
        )
        if mode == "rewrite":
            out = out.replace("200 OK", "302 Found").replace(
                "Server: nginx/1.25.3",
                "Server: nginx/1.25.3\r\nLocation: https://%s/" % target,
            )
    else:  # http
        out = (
            "HTTP/1.1 200 OK\r\n"
            "Server: Caddy\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "\r\n"
            '{"ok":true,"target":"%s","fixture":true}' % (len('{"ok":true,"target":"%s","fixture":true}' % target), target)
        )
        if mode == "rewrite":
            out = out.replace("200 OK", "204 No Content").replace(
                '{"ok":true,"target":"%s","fixture":true}' % target, ""
            )

    return {
        "tool": tool,
        "target": target,
        "mode": mode,
        "synthetic": True,
        "output": out,
    }
