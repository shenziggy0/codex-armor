#!/usr/bin/env python3
"""codex-armor 入口脚本（MCP）：由 ~/.codex/config.toml 的 [mcp_servers.codex-armor] 调起。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from armory.mcp_server import main  # noqa: E402

if __name__ == "__main__":
    main()
