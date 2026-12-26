"""安装、切换、状态、校验与回滚（只通过 Codex 官方配置项生效，不改任何二进制）。

兼容 Codex CLI 0.172+ 的 profile V2：每个模式写成 $CODEX_HOME/armor-<mode>.config.toml，
用 `codex -p armor-<mode>` 选用；不再向 config.toml 写 legacy [profiles.armor-*] 表
（新版 Codex 遇到 legacy 表会直接拒绝 --profile）。
"""
from __future__ import annotations

import json
import os
import shutil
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


def _profile_rel(mode_id):
    return "armor-%s.config.toml" % mode_id


def _legacy_profile_header(mode_id):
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


def _profile_text(mode_id, effort):
    lines = ["model_instructions_file = %s" % _q(_prompt_rel(mode_id))]
    if effort not in (None, "", "keep"):
        lines.append("model_reasoning_effort = %s" % _q(effort))
    return "\n".join(lines) + "\n"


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

    if managed:
        had_top = bool(prev.get("had_top_level_key"))
        prev_val = prev.get("previous_top_level_value")
        prior_sections = dict(prev.get("prior_sections") or {})
        prior_profile_files = dict(prev.get("profile_files") or {})
    else:
        prev_literal = tomledit.get_top_level_key(original, TOP_KEY)
        had_top = prev_literal is not None
        prev_val = prev_literal
        prior_sections = {}
        prior_profile_files = {}

    # 迁移：清掉旧版写进 config.toml 的 legacy [profiles.armor-*] 表（原本不存在的才删）
    removed_legacy = []
    if managed:
        for header in list(prev.get("installed_headers") or []):
            if not header.startswith("profiles.armor-"):
                continue
            prior = prior_sections.pop(header, None)
            if prior is None:
                new = tomledit.remove_section(new, header)
            else:
                new = tomledit.set_section(new, header, prior)
            removed_legacy.append(header)

    installed_headers = []
    if with_mcp:
        if MCP_HEADER not in prior_sections:
            prior_sections[MCP_HEADER] = tomledit.extract_section(original, MCP_HEADER)
        server = Path(__file__).resolve().parent.parent / "mcp_server.py"
        body = [
            "command = %s" % _q(sys.executable),
            "args = [%s]" % _q(str(server)),
        ]
        new = tomledit.set_section(new, MCP_HEADER, body)
        installed_headers.append(MCP_HEADER)
    elif managed and MCP_HEADER in (prev.get("installed_headers") or []):
        prior = prior_sections.pop(MCP_HEADER, None)
        if prior is None:
            new = tomledit.remove_section(new, MCP_HEADER)
        else:
            new = tomledit.set_section(new, MCP_HEADER, prior)

    profile_contents = {}
    if with_profiles:
        for m in MODES:
            rel = _profile_rel(m["id"])
            profile_contents[rel] = _profile_text(m["id"], effort)
            if rel not in prior_profile_files:
                p = home / rel
                prior_profile_files[rel] = p.read_text(encoding="utf-8") if p.exists() else None

    summary = {
        "mode": mode,
        "effort": effort,
        "codex_home": str(home),
        "config_path": str(cfg_path),
        "changed": original != new,
        "profiles": list(profile_contents),
        "removed_legacy": removed_legacy,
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

    for rel, content in profile_contents.items():
        _atomic_write(home / rel, content)

    state = {
        "managed": True,
        "version": VERSION,
        "active_mode": mode,
        "effort": effort,
        "installed_headers": installed_headers,
        "had_top_level_key": had_top,
        "previous_top_level_value": prev_val,
        "prior_sections": prior_sections,
        "profile_files": prior_profile_files,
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
        "legacy_profile_tables": [
            m for m in MODE_IDS if tomledit.has_section(text, _legacy_profile_header(m))
        ],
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
        for m in MODES:
            rel = _profile_rel(m["id"])
            p = home / rel
            if p.exists() and _q(_prompt_rel(m["id"])) in p.read_text(encoding="utf-8"):
                info["profiles_present"].append(rel)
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
    checks.append(("MCP 区块完整（缺失: %s）" % (", ".join(missing) or "无"), not missing))
    if MCP_HEADER in headers:
        server = Path(__file__).resolve().parent.parent / "mcp_server.py"
        checks.append(("MCP 服务文件 mcp_server.py 存在", server.exists()))

    bad_profiles = []
    for m in MODES:
        p = home / _profile_rel(m["id"])
        if not p.exists() or _q(_prompt_rel(m["id"])) not in p.read_text(encoding="utf-8"):
            bad_profiles.append(_profile_rel(m["id"]))
    checks.append(
        ("5 个 profile V2 文件齐全且指向对应提示词（异常: %s）" % (", ".join(bad_profiles) or "无"), not bad_profiles)
    )

    legacy = [m for m in MODE_IDS if tomledit.has_section(text, _legacy_profile_header(m))]
    checks.append(
        ("config.toml 无 legacy [profiles.armor-*] 表（否则 -p 会报错；残留: %s）" % (", ".join(legacy) or "无"), not legacy)
    )

    codex_bin = shutil.which("codex")
    checks.append(("提示：检测到 codex 命令 (%s)" % (codex_bin or "未找到"), True))

    ok = all(passed for label, passed in checks if not label.startswith("提示："))
    return ok, checks


def reset(home):
    home = Path(home)
    state = _read_state(home)
    notes = []
    cfg_path = home / "config.toml"
    if state:
        if cfg_path.exists():
            text = cfg_path.read_text(encoding="utf-8")
            if state.get("had_top_level_key") and state.get("previous_top_level_value") is not None:
                text = tomledit.set_top_level_key(text, TOP_KEY, state["previous_top_level_value"])
            else:
                text = tomledit.remove_top_level_key(text, TOP_KEY)
            for h in state.get("installed_headers", []):
                prior = (state.get("prior_sections") or {}).get(h)
                if prior is None:
                    text = tomledit.remove_section(text, h)
                else:
                    text = tomledit.set_section(text, h, prior)
            _atomic_write(cfg_path, text)
        for rel, prior in (state.get("profile_files") or {}).items():
            p = home / rel
            if prior is None:
                if p.exists():
                    p.unlink()
            else:
                _atomic_write(p, prior)
    elif cfg_path.exists():
        text = cfg_path.read_text(encoding="utf-8")
        top = tomledit.unquote_toml(tomledit.get_top_level_key(text, TOP_KEY)) or ""
        if top.startswith("./armor/prompts/"):
            text = tomledit.remove_top_level_key(text, TOP_KEY)
        for m in MODE_IDS:
            h = _legacy_profile_header(m)
            body = tomledit.extract_section(text, h)
            if body is not None and "./armor/prompts/" in "\n".join(body):
                text = tomledit.remove_section(text, h)
            p = home / _profile_rel(m)
            if p.exists() and "./armor/prompts/" in p.read_text(encoding="utf-8"):
                p.unlink()
        body = tomledit.extract_section(text, MCP_HEADER)
        if body is not None and "mcp_server.py" in "\n".join(body):
            text = tomledit.remove_section(text, MCP_HEADER)
        _atomic_write(cfg_path, text)
        notes.append("未找到 state.json，按标记推断清理")

    armor_dir = home / ARMOR_DIRNAME
    if armor_dir.exists():
        shutil.rmtree(armor_dir)
    return {"removed": True, "notes": notes}


def build_manifest():
    """返回当前代码生成的提示词哈希表（供调试/测试）。"""
    return {mid: prompt_sha256(build_prompt(mid)) for mid in MODE_IDS}
