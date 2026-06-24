"""Markdown 序列化与契约后处理。

数据源为 PP-StructureV3 内置导出（`res.markdown` 的 markdown_texts / markdown_images，
经适配器归一化为 ParseResult），在此做：① 图像资产确定性重命名到 `assets/` 并改写引用为
POSIX 相对路径；② 契约校验（无绝对路径泄露、引用相对且无 `..`、被引资产真实存在）。
表格转 Markdown/HTML、公式转 LaTeX、版面阅读顺序由内置导出保证。

确定性（PBT 不变量 9）：对相同 ParseResult，资产按原路径排序后顺序重命名，逐字节稳定。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from exam_md.ocr.adapter import ParseResult

OUTPUT_NAME = "output.md"
ASSETS_DIR = "assets"

# Markdown 与 HTML 的图像引用。
_IMG_REF = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)|<img[^>]+src=[\"']([^\"']+)[\"']")
# 绝对路径泄露特征：盘符、容器/主机常见根目录。
_ABS_LEAK = re.compile(
    r"[A-Za-z]:[\\/]|(?:^|[(\"'\s])/(?:root|data|app|tmp|home|etc|var|mnt|usr|opt|proc|sys)/"
)

_CONTENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class ContractError(Exception):
    """生成的 Markdown 违反输出契约。"""


def serialize(parse: ParseResult, task_dir: Path, *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """产出 output.md 与 assets/，返回 {markdown, assets, meta}。"""
    text = parse.markdown_text
    assets: list[dict[str, str]] = []

    items = sorted(parse.markdown_images.items(), key=lambda kv: kv[0])
    if items:
        (task_dir / ASSETS_DIR).mkdir(parents=True, exist_ok=True)
    mapping: list[tuple[str, str]] = []
    for index, (orig_ref, image) in enumerate(items):
        suffix = _suffix_of(orig_ref)
        rel = f"{ASSETS_DIR}/figure-{index:03d}{suffix}"
        image.save(str(task_dir / rel))
        mapping.append((orig_ref, rel))
        assets.append({"path": rel, "content_type": _CONTENT_TYPES.get(suffix, "application/octet-stream")})

    # 按原引用长度降序替换，避免前缀重叠（如 a.png 与 a.png.bak）误改。
    for orig_ref, rel in sorted(mapping, key=lambda kv: len(kv[0]), reverse=True):
        text = text.replace(orig_ref, rel)

    _validate_contract(text, task_dir, assets)

    (task_dir / OUTPUT_NAME).write_text(text, encoding="utf-8")
    return {"markdown": text, "assets": assets, "meta": meta or {}}


def _suffix_of(ref: str) -> str:
    suffix = Path(ref).suffix.lower()
    return suffix if suffix in _CONTENT_TYPES else ".png"


def _validate_contract(text: str, task_dir: Path, assets: list[dict[str, str]]) -> None:
    if _ABS_LEAK.search(text):
        raise ContractError("Markdown 含绝对文件系统路径，违反相对路径契约")

    known = {asset["path"] for asset in assets}
    for md_ref, html_ref in _IMG_REF.findall(text):
        ref = md_ref or html_ref
        if ref.startswith(("http://", "https://", "data:")):
            continue
        if ref.startswith("/") or ".." in ref.split("/"):
            raise ContractError(f"图像引用非法（绝对或越级路径）：{ref}")
        if not (task_dir / ref).is_file():
            raise ContractError(f"图像引用指向不存在的资产：{ref}")
        if ref not in known:
            raise ContractError(f"图像引用未规整到 {ASSETS_DIR}/：{ref}")
