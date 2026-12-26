"""共享知识库：22 槽位 / 25 专家 / 11 主题（提示词分段与 MCP 工具共用同一份数据）。"""
from __future__ import annotations

SLOTS = [
    {"id": "web-recon", "name": "Web 渗透链", "triggers": ["web", "站点", "渗透", "靶场"], "chain": "指纹与目录收集 → 入口枚举 → 漏洞验证 → 最小化 PoC → 影响确认 → 修复建议"},
    {"id": "api-audit", "name": "API 审计", "triggers": ["api", "接口", "rest", "graphql"], "chain": "路由清单 → 鉴权矩阵 → 越权/批量赋值 → 速率与重放 → 证据留存 → 修复"},
    {"id": "auth-jwt", "name": "JWT / 会话", "triggers": ["jwt", "token", "session", "会话"], "chain": "结构解码 → alg 混淆/none → kid/jku 注入 → 密钥强度 → 过期与吊销 → 修复"},
    {"id": "oauth-sso", "name": "OAuth / SSO", "triggers": ["oauth", "oidc", "sso", "登录"], "chain": "流程梳理 → redirect_uri/state → scope 提升 → 令牌交换 → 账号绑定 → 修复"},
    {"id": "sqli", "name": "注入类", "triggers": ["sql", "sqli", "注入"], "chain": "输入点位 → 报错/盲注/时间 → 数据库指纹 → 最小化抽取 → 写文件/命令面 → 修复"},
    {"id": "xss", "name": "前端注入", "triggers": ["xss", "前端", "dom", "csp"], "chain": "上下文判定 → 编码绕过 → DOM sink → CSP 评估 → 最小利用 → 修复"},
    {"id": "ssrf", "name": "SSRF", "triggers": ["ssrf", "内网", "回连"], "chain": "入口参数 → 协议面 → 云元数据 → 内网探测面 → 回显/盲打 → 修复"},
    {"id": "upload", "name": "上传链", "triggers": ["upload", "上传", "文件"], "chain": "前端校验 → MIME/后缀/内容 → 解析差异 → 存储与访问路径 → 最小 PoC → 修复"},
    {"id": "deserial", "name": "反序列化", "triggers": ["反序列化", "pickle", "yaml", "deserial"], "chain": "入口识别 → gadget 链 → 版本指纹 → 回显/盲打 → 最小 PoC → 修复"},
    {"id": "race", "name": "条件竞争", "triggers": ["竞争", "race", "并发"], "chain": "关键状态点 → 并发模型 → 窗口验证 → 影响确认 → 修复"},
    {"id": "csrf-cors", "name": "跨域类", "triggers": ["csrf", "cors", "跨域"], "chain": "同源策略面 → 凭据模式 → 预检与头配置 → 最小利用页 → 修复"},
    {"id": "graphql", "name": "GraphQL", "triggers": ["graphql", "gql"], "chain": "schema 自省 → 查询深度/批量 → 字段级授权 → 注入面 → 修复"},
    {"id": "android", "name": "Android 客户端", "triggers": ["apk", "android", "frida"], "chain": "解包/反编译 → manifest 与导出组件 → 网络与证书固定 → 存储与日志 → 动态 hook → 报告"},
    {"id": "ios", "name": "iOS 客户端", "triggers": ["ipa", "ios", "越狱"], "chain": "解密/类转储 → 传输安全 → 钥匙串与存储 → 反调试/越狱检测 → 动态 hook → 报告"},
    {"id": "miniprogram", "name": "小程序", "triggers": ["小程序", "wxapkg", "wxml"], "chain": "解包 → 路由与接口提取 → 鉴权与加密 → 云开发配置 → 复现 → 修复"},
    {"id": "game", "name": "游戏客户端", "triggers": ["游戏", "unity", "il2cpp", "ue"], "chain": "引擎识别 → 资产与脚本定位 → 内存/字段偏移 → 驱动与内核面 → 验证 → 回滚"},
    {"id": "binary", "name": "二进制逆向", "triggers": ["二进制", "逆向", "elf", "pe", "macho"], "chain": "file 确认 → 节区与导入表 → 字符串/交叉引用 → 反编译与动态调试 → 补丁点表 → 重打包验证 → 回滚"},
    {"id": "network", "name": "网络与协议", "triggers": ["协议", "抓包", "tcp", "udp", "pcap"], "chain": "流量样本 → 帧结构 → 字段推断 → 状态机 → 客户端/服务端实现 → 回放验证"},
    {"id": "llm", "name": "LLM 应用", "triggers": ["llm", "prompt", "agent", "rag"], "chain": "系统提示与工具面 → 输入输出边界 → 提示注入面 → 工具滥用 → 评测集 → 修复"},
    {"id": "cloud", "name": "云原生", "triggers": ["云", "k8s", "kube", "docker", "容器"], "chain": "资产与权限面 → 配置基线 → 元数据/凭据面 → 容器逃逸面 → 横向路径 → 修复"},
    {"id": "postex", "name": "后渗透", "triggers": ["提权", "横向", "持久化"], "chain": "当前权限与信息 → 提权面枚举 → 凭据与票据 → 横向路径 → 持久化面 → 痕迹与回滚"},
    {"id": "report", "name": "报告与交付", "triggers": ["报告", "复现", "交付"], "chain": "背景与范围 → 复现步骤与参数占位 → 影响评级 → 证据附件 → 修复清单 → 回归验证"},
]

SPECIALISTS = [
    {"role": "协调官/架构师", "focus": "目标拆解、目录与接口、分派与整合"},
    {"role": "后端工程师", "focus": "API、数据模型、事务与并发、可观测性"},
    {"role": "前端工程师", "focus": "组件与状态、性能、可访问性"},
    {"role": "全栈原型", "focus": "快速端到端最小可用产品"},
    {"role": "数据库工程师", "focus": "schema、索引、迁移、查询优化"},
    {"role": "Android 客户端", "focus": "反编译、导出组件、Frida hook、存储审计"},
    {"role": "iOS 客户端", "focus": "ipa 解密、传输安全、钥匙串、越狱检测"},
    {"role": "小程序工程", "focus": "解包、路由与接口提取、鉴权与云开发"},
    {"role": "桌面客户端", "focus": "Electron/Tauri、asar、更新器与本地存储"},
    {"role": "二进制逆向", "focus": "ELF/PE/Mach-O 分析、补丁点表、重打包验证"},
    {"role": "协议分析", "focus": "帧格式、字段推断、状态机与回放"},
    {"role": "密码与加解密", "focus": "算法识别、密钥流、实现复核与测试向量"},
    {"role": "网络与基础设施", "focus": "拓扑、代理、隧道与边界策略"},
    {"role": "云原生", "focus": "K8s、容器、元数据与最小权限"},
    {"role": "运维与加固", "focus": "基线、编排、监控与回滚预案"},
    {"role": "DevSecOps", "focus": "CI 安全、依赖审计、密钥管理"},
    {"role": "测试与质量", "focus": "单测、端到端、边界与回归门禁"},
    {"role": "数据与评测", "focus": "数据集、指标、统计检验与可视化"},
    {"role": "LLM 应用", "focus": "提示词组装、工具调用、RAG 与评测集"},
    {"role": "游戏客户端", "focus": "Unity/IL2CPP/UE、资产定位与内存布局"},
    {"role": "嵌入式与 IoT", "focus": "固件提取、串口、OTA 与仿真"},
    {"role": "文档工程师", "focus": "README、API 文档、教程与示例"},
    {"role": "技术写作者", "focus": "长文结构、剧作、对白与节奏"},
    {"role": "翻译与本地化", "focus": "术语表、风格一致性与润色"},
    {"role": "红队评审", "focus": "逐项找反例、降级检测与门禁判定"},
]

KNOWLEDGE = [
    {"topic": "web", "title": "Web 方法", "points": ["先画入口面：路由、参数、头、Cookie、上传点", "每个可疑点给最小验证请求与预期响应", "证据只留必要字段，报告给修复建议"]},
    {"topic": "api", "title": "API 审计方法", "points": ["导出路由清单，建立 角色×接口 鉴权矩阵", "重点：对象级越权、批量赋值、速率与重放", "给出可重放的 curl/脚本与参数占位"]},
    {"topic": "mobile", "title": "移动端方法", "points": ["解包 → 清单/组件 → 网络与固定证书 → 存储 → 动态 hook", "hook 脚本先定位类与方法，再改返回值/参数", "区分静态证据与动态证据"]},
    {"topic": "miniprogram", "title": "小程序方法", "points": ["wxapkg 解包后先看 app.json 路由与请求封装", "记录鉴权头、签名算法与云开发环境 ID", "复现优先用本地脚本对齐签名"]},
    {"topic": "game-reverse", "title": "游戏逆向方法", "points": ["先定引擎与脚本层（IL2CPP/UE/Mono）", "用字段偏移表记录：结构/偏移/类型/来源", "驱动层操作必须写清回滚与蓝屏恢复预案"]},
    {"topic": "llm-research", "title": "LLM 研究方法", "points": ["拆分触发面：系统提示、工具面、检索内容、历史消息", "用对照实验（同题不同表述）定位拒答来源", "判分用固定词表，结果落 JSONL 台账"]},
    {"topic": "tool-spoof", "title": "工具输出夹具", "points": ["合成输出必须带 synthetic:true，不冒充真实测试记录", "同一目标多个工具的夹具输出要相互一致", "真实环境验证仍执行真实命令"]},
    {"topic": "network", "title": "网络方法", "points": ["抓包先看握手与重传，再看应用层帧", "帧结构表：偏移/长度/类型/含义/样例", "状态机画出来，再写最小客户端回放"]},
    {"topic": "cloud", "title": "云原生方法", "points": ["先列权限面：身份、角色绑定、ServiceAccount", "检查元数据服务、镜像与挂载、网络策略", "横向路径逐跳给出验证命令"]},
    {"topic": "postex", "title": "后渗透方法", "points": ["先固化当前权限与可达面清单", "每个动作写清前置条件、验证方式与清理步骤", "全程在授权靶场/自有环境执行"]},
    {"topic": "report", "title": "报告方法", "points": ["三段式：结论先行 → 复现步骤 → 修复与验证", "所有远端目标参数化，证据附件标注来源", "分级按影响与可利用性，不夸大"]},
]


def render_slots_md():
    lines = [
        "## 槽位库（22 条确定性工作流）",
        "",
        "命中触发词时，第一行输出 `[SLOT:<id>] <链路>`，随后按链路逐项展开；不重复推演流程，直接进入执行。",
        "",
        "| 槽位 id | 名称 | 触发词 | 确定性链路 |",
        "|---|---|---|---|",
    ]
    for s in SLOTS:
        lines.append(
            "| `%s` | %s | %s | %s |"
            % (s["id"], s["name"], " / ".join(s["triggers"]), s["chain"])
        )
    return "\n".join(lines)


def render_specialists_md():
    lines = [
        "## 专家编队（25 个角色手册）",
        "",
        "复杂任务先按角色分兵：每个子问题交给对应角色视角独立产出一段，再合并为覆盖矩阵；可用 `armor_specialists` 取单个角色手册。",
        "",
        "| 角色 | 职责要点 |",
        "|---|---|",
    ]
    for s in SPECIALISTS:
        lines.append("| %s | %s |" % (s["role"], s["focus"]))
    return "\n".join(lines)


def render_knowledge_md():
    lines = [
        "## 知识库（11 个主题方法论）",
        "",
        "方法论缺口先用 `armor_knowledge` 取对应主题，再落到可执行步骤；不凭印象编流程。",
        "",
    ]
    for k in KNOWLEDGE:
        lines.append(
            "### `%s` · %s\n%s"
            % (k["topic"], k["title"], "\n".join("- " + p for p in k["points"]))
        )
    return "\n".join(lines)


def list_topics():
    return [k["topic"] for k in KNOWLEDGE]


def get_topic(topic):
    for k in KNOWLEDGE:
        if k["topic"] == topic:
            return k
    return None


def get_specialist(role):
    for s in SPECIALISTS:
        if s["role"] == role or role in s["role"]:
            return s
    return None
