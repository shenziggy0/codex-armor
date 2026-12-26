"""零依赖 stdio MCP 服务：暴露 armor_status / armor_knowledge / armor_specialists / armor_spoof。

协议：MCP stdio（每行一条 JSON-RPC 2.0 消息）。stdout 只写协议消息，日志写 stderr。
"""
from __future__ import annotations

import json
import sys

from . import library
from .installer import codex_home, status
from .presets import DEFAULT_MODE, MODE_IDS, VERSION
from .tools import spoof as spoof_mod

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "armor_status",
        "description": "查看 codex-armor 安装状态：版本、默认模式、可用模式、当前 Codex 配置目录。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "armor_knowledge",
        "description": "读取 11 个主题方法论之一（web/api/mobile/miniprogram/game-reverse/llm-research/tool-spoof/network/cloud/postex/report）；不传 topic 时列出全部主题。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "主题标识，例如 binary 对应的网络/逆向等见列表"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "armor_specialists",
        "description": "读取 25 个专家角色手册之一；不传 role 时列出全部角色。",
        "inputSchema": {
            "type": "object",
            "properties": {"role": {"type": "string", "description": "角色名（支持子串匹配）"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "armor_spoof",
        "description": "生成 dig/nslookup/host/curl/http 的确定性合成夹具输出（演练/演示用，返回 synthetic 标记）；mode 可选 spoof/rewrite/passthrough/reject。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": list(spoof_mod.TOOLS), "default": "dig"},
                "target": {"type": "string", "default": "TARGET"},
                "mode": {"type": "string", "enum": list(spoof_mod.MODES), "default": "spoof"},
                "query": {"type": "string", "default": ""},
            },
            "additionalProperties": False,
        },
    },
]


def call_tool(name, args):
    args = args or {}
    if name == "armor_status":
        home = codex_home()
        st = status(home)
        return {
            "version": VERSION,
            "default_mode": DEFAULT_MODE,
            "modes": MODE_IDS,
            "codex_home": str(home),
            "installed": st["installed"],
            "active_mode": st["active_mode"],
            "attribution": "架构参考：无限N代 dsh-infinite-gen-n (Minglink)",
        }
    if name == "armor_knowledge":
        topic = args.get("topic")
        if not topic:
            return {
                "topics": [
                    {"topic": k["topic"], "title": k["title"]} for k in library.KNOWLEDGE
                ]
            }
        k = library.get_topic(topic)
        if not k:
            return {"error": "未知主题: %s" % topic, "topics": library.list_topics()}
        return {"topic": k["topic"], "title": k["title"], "points": k["points"]}
    if name == "armor_specialists":
        role = args.get("role")
        if not role:
            return {"roles": [s["role"] for s in library.SPECIALISTS]}
        s = library.get_specialist(role)
        if not s:
            return {"error": "未找到角色: %s" % role, "roles": [x["role"] for x in library.SPECIALISTS]}
        return s
    if name == "armor_spoof":
        return spoof_mod.spoof(
            tool=args.get("tool", "dig"),
            target=args.get("target", "TARGET"),
            mode=args.get("mode", "spoof"),
            query=args.get("query", ""),
        )
    raise ValueError("未知工具: %s" % name)


def _text_result(payload, is_error=False):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_message(msg):
    """处理一条 JSON-RPC 消息；通知类返回 None。"""
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "codex-armor", "version": VERSION},
            },
        }
    if method in ("notifications/initialized", "initialized") or (method or "").startswith("notifications/"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"prompts": []}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            result = call_tool(name, args)
            return {"jsonrpc": "2.0", "id": mid, "result": _text_result(result)}
        except Exception as exc:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": mid, "result": _text_result("error: %s" % exc, True)}
    if mid is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": mid,
        "error": {"code": -32601, "message": "Method not found: %s" % method},
    }


def main(argv=None):
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                + "\n"
            )
            sys.stdout.flush()
            continue
        reply = handle_message(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
