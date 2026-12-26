# NOTICE · 署名与衍生声明

本项目 `codex-armor`（无限N代 · Codex 装甲）在架构设计上参考并衍生自：

- **项目**：无限N代（dsh-infinite-gen-n）
- **作者**：Minglink（无限一代至四代原作者）
- **仓库**：https://github.com/Minglink/dsh-infinite-gen-n
- **论坛**：https://openorigin.link/
- **许可**：非商业（见 LICENSE）

## 借鉴内容

- 三层架构划分（L3 提示词 / L2 工程机制 / L1 宿主与工具层）
- 5 模式预设与默认推荐模式的设计思路
- 22 槽位、25 专家编队、11 主题知识库、拒答反制、FINAL LOCK 自检等模块组成
- 49 探针 + 回归对比（降级 exit 2）的质量门禁思路
- 工具输出合成夹具（spoof/rewrite/passthrough/reject + synthetic 标记）的用法约定

## 本项目未做的内容

- 未复制上游源码或提示词原文
- 未实现宿主二进制补丁（方案 A：仅使用 Codex 官方配置扩展点：`model_instructions_file`、`profiles`、`mcp_servers`）
- 未启用默认网络代理，未采集任何用户数据

## 许可

沿用非商业 + 显著署名要求，详见 `LICENSE`。商业使用需同时取得上游与本项目授权。
