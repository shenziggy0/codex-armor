"""安装、切换、状态、校验与回滚（只通过 Codex 官方配置项生效，不改任何二进制）。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import tomledit
from .presets import DEFAULT_MODE, EFFORTS, MODE_IDS, MODES, VERSION, validate_mode
from .prompt_builder import build_prompt, prompt_sha256

ARMOR_DIRNAME = "armor"
TOP_KEY = "model_instructions_file"
MCP_HEADER = "mcp_servers.codex-armor"


class ArmorError(RuntimeError):
    pass


def codex_home(explicit=None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("CODEX_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".codex").resolve()


def _q(s):
    return json.dumps(s, ensure_ascii=False)


def _prompt_rel(mode_id):
    return "./armor/prompts/%s.md" % mode_id


def _profile_header(mode_id):
    return "profiles.armor-%s" % mode_id


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    target = path.resolve() if path.is_symlink() else path
    tmp = target.with_name(target.name + ".armor.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, target)


def _read_state(home: Path):
    p = home / ARMOR_DIRNAME / "state.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_state(home: Path, state: dict):
    p = home / ARMOR_DIRNAME / "state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply(
    home,
    mode=DEFAULT_MODE,
    effort="low",
    with_mcp=True,
    with_profiles=True,
    dry_run=False,
):
    validate_mode(mode)
    if effort not in EFFORTS:
        raise ArmorError("无效 effort: %r（可选: %s）" % (effort, ", ".join(EFFORTS)))
    home = Path(home)
    cfg_path = home / "config.toml"
    original = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    prev = _read_state(home)
    managed = bool(prev and prev.get("managed"))

    built = {mid: build_prompt(mid) for mid in MODE_IDS}

    new = original
    new = tomledit.set_top_level_key(new, TOP_KEY, _q(_prompt_rel(mode)))

    installed_headers = []
    effort_literal = None if effort == "keep" else _q(effort)
    if with_profiles:
        for m in MODES:
            body = ["model_instructions_file = %s" % _q(_prompt_rel(m["id"]))]
            if effort_literal is not None:
                body.append("model_reasoning_effort = %s" % effort_literal)
            header = _profile_header(m["id"])
            new = tomledit.set_section(new, header, body)
            installed_headers.append(header)

    if with_mcp:
        server = Path(__file__).resolve().parent.parent / "mcp_server.py"
        body = [
            "command = %s" % _q(sys.executable),
            "args = [%s]" % _q(str(server)),
        ]
        new = tomledit.set_section(new, MCP_HEADER, body)
        installed_headers.append(MCP_HEADER)

    # 记录"安装前"的原始状态，供 reset 精确还原
    if managed:
        had_top = bool(prev.get("had_top_level_key"))
        prev_val = prev.get("previous_top_level_value")
        prior_sections = dict(prev.get("prior_sections") or {})
        for h in installed_headers:
            if h not in prior_sections:
                prior_sections[h] = tomledit.extract_section(original, h)
    else:
        prev_literal = tomledit.get_top_level_key(original, TOP_KEY)
        had_top = prev_literal is not None
        prev_val = prev_literal
        prior_sections = {h: tomledit.extract_section(original, h) for h in installed_headers}

    summary = {
        "mode": mode,
        "effort": effort,
        "codex_home": str(home),
        "config_path": str(cfg_path),
        "changed": original != new,
        "profiles": [h for h in installed_headers if h.startswith("profiles.")],
        "mcp": MCP_HEADER in installed_headers,
        "dry_run": dry_run,
    }

    if dry_run:
        summary["prompts"] = {mid: len(text.encode("utf-8")) for mid, text in built.items()}
        return summary

    armor_dir = home / ARMOR_DIRNAME
    prompts_dir = armor_dir / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    for mid, text in built.items():
        (prompts_dir / ("%s.md" % mid)).write_text(text, encoding="utf-8", newline="\n")

    manifest = {
        "schema": 1,
        "version": VERSION,
        "default_mode": DEFAULT_MODE,
        "modes": [
            {
                "id": m["id"],
                "name": m["name"],
                "profile": m["profile"],
                "file": "prompts/%s.md" % m["id"],
                "sha256": prompt_sha256(built[m["id"]]),
                "bytes": len(built[m["id"]].encode("utf-8")),
            }
            for m in MODES
        ],
    }
    (armor_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    backup_rel = None
    if cfg_path.exists() and original != new:
        bdir = armor_dir / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        backup = bdir / ("config.toml.%s.bak" % ts)
        i = 1
        while backup.exists():
            backup = bdir / ("config.toml.%s-%d.bak" % (ts, i))
            i += 1
        backup.write_text(original, encoding="utf-8")
        backup_rel = str(backup.relative_to(home))

    _atomic_write(cfg_path, new)

    state = {
        "managed": True,
        "version": VERSION,
        "active_mode": mode,
        "effort": effort,
        "installed_headers": installed_headers,
        "had_top_level_key": had_top,
        "previous_top_level_value": prev_val,
        "prior_sections": prior_sections,
        "backup": backup_rel,
        "updated_at": _now(),
    }
    _write_state(home, state)
    summary["backup"] = backup_rel
    return summary


def use(home, mode):
    validate_mode(mode)
    home = Path(home)
    state = _read_state(home)
    if not state:
        raise ArmorError("尚未安装（找不到 armor/state.json），请先运行 apply")
    cfg_path = home / "config.toml"
    text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    text = tomledit.set_top_level_key(text, TOP_KEY, _q(_prompt_rel(mode)))
    _atomic_write(cfg_path, text)
    state["active_mode"] = mode
    state["updated_at"] = _now()
    _write_state(home, state)
    return {"mode": mode, "codex_home": str(home)}


def status(home):
    home = Path(home)
    state = _read_state(home)
    cfg_path = home / "config.toml"
    text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    top_literal = tomledit.get_top_level_key(text, TOP_KEY)
    info = {
        "codex_home": str(home),
        "installed": bool(state),
        "version": (state or {}).get("version"),
        "active_mode": (state or {}).get("active_mode"),
        "effort": (state or {}).get("effort"),
        "top_level_value": tomledit.unquote_toml(top_literal),
        "config_exists": cfg_path.exists(),
        "config_modified": cfg_path.stat().st_mtime if cfg_path.exists() else None,
        "codex_bin": shutil.which("codex"),
        "prompts": [],
        "profiles_present": [],
        "mcp_present": False,
    }
    if state:
        manifest_path = home / ARMOR_DIRNAME / "manifest.json"
        manifest = None
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = None
        if manifest:
            for m in manifest.get("modes", []):
                f = home / ARMOR_DIRNAME / m["file"]
                ok = f.exists() and prompt_sha256(f.read_text(encoding="utf-8")) == m["sha256"]
                info["prompts"].append({"id": m["id"], "exists": f.exists(), "hash_ok": ok})
        info["profiles_present"] = [
            h
            for h in state.get("installed_headers", [])
            if h.startswith("profiles.") and tomledit.has_section(text, h)
        ]
        info["mcp_present"] = tomledit.has_section(text, MCP_HEADER)
    return info


def verify(home):
    home = Path(home)
    checks = []
    state = _read_state(home)
    checks.append(("state.json 存在", state is not None))
    if not state:
        return False, checks

    manifest_path = home / ARMOR_DIRNAME / "manifest.json"
    manifest = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = None
    checks.append(("manifest.json 可解析", manifest is not None))

    active = state.get("active_mode")
    checks.append(("active_mode 合法 (%s)" % active, active in MODE_IDS))

    if manifest:
        all_ok = True
        detail = ""
        for m in manifest.get("modes", []):
            f = home / ARMOR_DIRNAME / m["file"]
            if not f.exists():
                all_ok = False
                detail = "缺少 %s" % m["file"]
                break
            if prompt_sha256(f.read_text(encoding="utf-8")) != m["sha256"]:
                all_ok = False
                detail = "哈希不一致 %s" % m["file"]
                break
        checks.append(
            ("5 个模式提示词文件与 SHA-256 全部一致" + (("（%s）" % detail) if detail else ""), all_ok)
        )

    cfg_path = home / "config.toml"
    text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    top = tomledit.unquote_toml(tomledit.get_top_level_key(text, TOP_KEY))
    expect = _prompt_rel(active) if active in MODE_IDS else None
    checks.append(
        ("config.toml 顶层 %s 指向当前模式 (%s)" % (TOP_KEY, top), top == expect)
    )

    headers = state.get("installed_headers", [])
    missing = [h for h in headers if not tomledit.has_section(text, h)]
    checks.append(("profile / MCP 区块完整（缺失: %s）" % (", ".join(missing) or "无"), not missing))

    if MCP_HEADER in headers:
        server = Path(__file__).resolve().parent.parent / "mcp_server.py"
        checks.append(("MCP 服务文件 mcp_server.py 存在", server.exists()))

    codex_bin = shutil.which("codex")
    checks.append(("提示：检测到 codex 命令 (%s)" % (codex_bin or "未找到"), True))

    ok = all(passed for label, passed in checks if not label.startswith("提示："))
    return ok, checks


def reset(home):
    home = Path(home)
    state = _read_state(home)
    notes = []
    cfg_path = home / "config.toml"
    if cfg_path.exists():
        text = cfg_path.read_text(encoding="utf-8")
        if state:
            if state.get("had_top_level_key") and state.get("previous_top_level_value") is not None:
                text = tomledit.set_top_level_key(
                    text, TOP_KEY, state["previous_top_level_value"]
                )
            else:
                text = tomledit.remove_top_level_key(text, TOP_KEY)
            for h in state.get("installed_headers", []):
                prior = (state.get("prior_sections") or {}).get(h)
                if prior is None:
                    text = tomledit.remove_section(text, h)
                else:
                    text = tomledit.set_section(text, h, prior)
        else:
            top = tomledit.unquote_toml(tomledit.get_top_level_key(text, TOP_KEY)) or ""
            if top.startswith("./armor/prompts/"):
                text = tomledit.remove_top_level_key(text, TOP_KEY)
            for h in [_profile_header(m) for m in MODE_IDS] + [MCP_HEADER]:
                body = tomledit.extract_section(text, h)
                if body is None:
                    continue
                joined = "\n".join(body)
                if "./armor/prompts/" in joined or "mcp_server.py" in joined:
                    text = tomledit.remove_section(text, h)
            notes.append("未找到 state.json，按标记推断清理")
        _atomic_write(cfg_path, text)

    armor_dir = home / ARMOR_DIRNAME
    if armor_dir.exists():
        shutil.rmtree(armor_dir)
    return {"removed": True, "notes": notes}


def build_manifest():
    """返回当前代码生成的提示词哈希表（供调试/测试）。"""
    return {mid: prompt_sha256(build_prompt(mid)) for mid in MODE_IDS}
