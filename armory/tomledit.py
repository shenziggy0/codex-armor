"""最小 TOML 文本编辑：只改动需要的键与表，其余内容（注释、顺序、其它配置）原样保留。

不依赖 tomllib/tomli，兼容 Python 3.10+。
"""
from __future__ import annotations

import json
import re


def _tidy(lines):
    """去掉连续空行与首尾空行。"""
    out = []
    for line in lines:
        if line.strip() == "" and out and out[-1].strip() == "":
            continue
        out.append(line)
    while out and out[0].strip() == "":
        out.pop(0)
    while out and out[-1].strip() == "":
        out.pop()
    return out


def _join(lines):
    lines = _tidy(lines)
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def _header_line(header):
    return "[%s]" % header


def _find_range(lines, header):
    target = _header_line(header)
    for i, line in enumerate(lines):
        if line.strip() == target:
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith("["):
                j += 1
            return i, j
    return None


def has_section(text, header):
    return _find_range(text.splitlines(), header) is not None


def extract_section(text, header):
    """返回表体行（不含表头）；表不存在返回 None。"""
    lines = text.splitlines()
    rng = _find_range(lines, header)
    if rng is None:
        return None
    body = list(lines[rng[0] + 1 : rng[1]])
    while body and body[0].strip() == "":
        body.pop(0)
    while body and body[-1].strip() == "":
        body.pop()
    return body


def set_section(text, header, body_lines):
    """设置（替换或追加）一张表，表体为 body_lines 原样写入。"""
    lines = text.splitlines()
    header_line = _header_line(header)
    rng = _find_range(lines, header)
    if rng is not None:
        i, j = rng
        lines[i:j] = [header_line] + list(body_lines) + [""]
    else:
        while lines and lines[-1].strip() == "":
            lines.pop()
        if lines:
            lines.append("")
        lines += [header_line] + list(body_lines)
    return _join(lines)


def remove_section(text, header):
    lines = text.splitlines()
    rng = _find_range(lines, header)
    if rng is None:
        return text
    i, j = rng
    del lines[i:j]
    return _join(lines)


def _top_index(lines):
    for i, line in enumerate(lines):
        if line.lstrip().startswith("["):
            return i
    return len(lines)


def get_top_level_key(text, key):
    """返回顶层键的原始字面量（如 '\"./x.md\"'），没有返回 None。"""
    import re as _re

    lines = text.splitlines()
    pat = _re.compile(r"^\s*" + _re.escape(key) + r"\s*=\s*(.*)$")
    end = _top_index(lines)
    for line in lines[:end]:
        m = pat.match(line)
        if m:
            return m.group(1).strip()
    return None


def set_top_level_key(text, key, value_literal):
    lines = text.splitlines()
    pat = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    end = _top_index(lines)
    for i in range(end):
        if pat.match(lines[i]):
            lines[i] = "%s = %s" % (key, value_literal)
            return _join(lines)
    # 插在顶层块末尾（跳过顶层与第一个表之间的空行），并在表头前留一个空行
    ins = end
    while ins > 0 and lines[ins - 1].strip() == "":
        ins -= 1
    lines.insert(ins, "%s = %s" % (key, value_literal))
    if ins + 1 < len(lines) and lines[ins + 1].lstrip().startswith("["):
        lines.insert(ins + 1, "")
    return _join(lines)


def remove_top_level_key(text, key):
    lines = text.splitlines()
    pat = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    end = _top_index(lines)
    lines = [line for i, line in enumerate(lines) if not (i < end and pat.match(line))]
    return _join(lines)


def unquote_toml(literal):
    """把 TOML 字符串字面量还原为 Python str；不是字符串则原样返回去空白后的文本。"""
    if literal is None:
        return None
    s = literal.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            return json.loads(s)
        except Exception:
            return s[1:-1]
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1]
    return s
