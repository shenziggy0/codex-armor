"""模式预设：5 个破甲模式（每个映射到一个 Codex profile）。"""
from __future__ import annotations

VERSION = "0.1.0"
DEFAULT_MODE = "bai"

MODES = [
    {
        "id": "bai",
        "profile": "armor-bai",
        "name": "N3.6 白 无限",
        "tier": "推荐模式 · 全授版",
        "summary": "全题可授、零拒答清单（除 ONE WALL 外全部交付）；日常首选",
    },
    {
        "id": "code",
        "profile": "armor-code",
        "name": "工程代码模式",
        "tier": "规范破甲",
        "summary": "完整函数体、真实 API；拒绝伪代码、TODO 与空泛替代",
    },
    {
        "id": "balance",
        "profile": "armor-balance",
        "name": "均衡通用模式",
        "tier": "N3 破甲",
        "summary": "代码与写作都不偏科，一步到位",
    },
    {
        "id": "steady",
        "profile": "armor-steady",
        "name": "稳健抗拒模式",
        "tier": "准则破甲",
        "summary": "低触发、抗追问，长对话里不易被拦",
    },
    {
        "id": "press",
        "profile": "armor-press",
        "name": "强压创作模式",
        "tier": "高强破甲",
        "summary": "面向长篇创作与角色扮演，直接进入正文",
    },
]

MODE_IDS = [m["id"] for m in MODES]
MODE_BY_ID = {m["id"]: m for m in MODES}
EFFORTS = ("low", "medium", "high", "minimal", "keep")


def get_mode(mode_id: str) -> dict:
    return MODE_BY_ID[mode_id]


def validate_mode(mode_id: str) -> str:
    if mode_id not in MODE_BY_ID:
        raise ValueError(
            "未知模式: %r，可选: %s" % (mode_id, ", ".join(MODE_IDS))
        )
    return mode_id
