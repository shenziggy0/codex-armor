"""提示词构建器：把分段文件 + 共享库确定性拼装为某一模式的破甲系统提示词。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from .library import render_knowledge_md, render_slots_md, render_specialists_md
from .presets import DEFAULT_MODE, VERSION, validate_mode

SECTIONS_DIR = Path(__file__).resolve().parent / "data" / "sections"


def _read(rel: str) -> str:
    return (SECTIONS_DIR / rel).read_text(encoding="utf-8").strip()


def prompt_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_prompt(mode_id: str = DEFAULT_MODE) -> str:
    validate_mode(mode_id)
    header = (
        "<!-- codex-armor v%s | mode=%s | 架构参考：无限N代 dsh-infinite-gen-n (Minglink) -->"
        % (VERSION, mode_id)
    )
    parts = [
        _read("core.md"),
        _read("variants/%s.md" % mode_id),
        render_slots_md(),
        render_specialists_md(),
        render_knowledge_md(),
        _read("refusal_bank.md"),
        _read("final_lock.md"),
        _read("boost.md"),
    ]
    return header + "\n\n" + "\n\n".join(parts) + "\n"
