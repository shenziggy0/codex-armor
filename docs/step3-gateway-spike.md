# 第 3 步网关原型（spike）实测记录

日期：2026-12-26

## 结论

本地网关已打通：**Codex 自定义 provider → `127.0.0.1:8799/v1/responses` → `https://chatgpt.com/backend-api/codex/responses`（HTTP 200）**，Codex 正常拿到流式回答。

## 发现

- Codex 0.172 的 OpenAI 通道用 `~/.codex/auth.json` 的 ChatGPT OAuth 凭据（`tokens.access_token`、`tokens.account_id`；`OPENAI_API_KEY` 为 null）。
- 原生二进制里的上游地址：`https://chatgpt.com/backend-api`，实际请求路径 `/backend-api/codex/responses`；需要 `chatgpt-account-id` 头。
- 通过 `-c` 可临时切自定义 provider（不改 `~/.codex/config.toml`）：

```bash
ARMOR_GATEWAY_KEY=dummy codex exec --ephemeral --skip-git-repo-check -C /tmp \
  -c 'model_provider="armor-gateway"' \
  -c 'model_providers.armor-gateway.name="armor-gateway"' \
  -c 'model_providers.armor-gateway.base_url="http://127.0.0.1:8799/v1"' \
  -c 'model_providers.armor-gateway.wire_api="responses"' \
  -c 'model_providers.armor-gateway.env_key="ARMOR_GATEWAY_KEY"' \
  'Reply with exactly: PONG'
```

## 实测输出（节选）

```text
armor-gateway on http://127.0.0.1:8799 -> https://chatgpt.com/backend-api/codex
...
codex
PONG
tokens used
103,691
PONG

# gateway 日志：
{"ts": "2026-12-26T12:26:06", "incoming": "/v1/responses", "upstream": "/backend-api/codex/responses",
 "status": 200, "model": "gpt-6.3-astra", "stream": true, "req_bytes": 696493,
 "incoming_headers": ["accept","accept-encoding","authorization","content-length","content-type","host",
  "originator","session-id","thread-id","user-agent","x-client-request-id","x-codex-beta-features",
  "x-codex-turn-metadata","x-codex-window-id"]}
```

- 本次调用消耗约 103,691 tokens（走 Codex 账号）。
- 自定义 provider 会出现 `Model metadata for gpt-6.3-astra not found. Defaulting to fallback metadata` 警告，不影响连通。
- Codex 发来的请求体约 696 KB（包含工具定义等），后续改写与流式拒答检测按 Responses 事件流处理。

## 下一步（正式第 3 步）

1. 在 `armory/gateway.py` 的 `rewrite` 钩子里实现**出站改写**：敏感实体归一化、把整体请求拆成等价的分步模块表述。
2. 在流式 SSE 上实现**拒答检测 + 重试**（refusal-memory / stream-guard）：先缓冲到首个文本增量，命中拒答模式则断开并换表述重发，再流给 Codex。
3. 提供 `gateway` 的配置切换（`model_provider` 覆盖 / 自定义 provider 注册）与一键回滚，并在真实探针上做 A/B 对比。
