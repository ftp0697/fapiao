"""PP-StructureV3 推理适配器：注入式管线，输入图片路径 → 归一化解析结果。

管线由调用方注入（生产环境为 `ocr.engine.get_pipeline`，测试为 mock），实现依赖倒置，
使适配器可在无 paddle 的开发机上以 mock 管线做单元测试。任一推理异常被隔离为 OcrError，
携带中文诊断，由编排层置任务为 failed 而不影响服务存活（spec：解析失败隔离）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# 解析阶段标识；PP-StructureV3 内部子阶段不可外部观测，故仅在真实控制点发出粗粒度阶段。
ProgressCallback = Callable[[str], None]


class Pipeline(Protocol):
    """适配器依赖的最小管线契约（PaddleOCRVL / PPStructureV3 的子集）。"""

    def predict(self, input: str) -> Any: ...


class OcrError(Exception):
    """OCR 推理失败，携带中文诊断消息。"""


@dataclass(slots=True)
class ParseResult:
    """适配器 → 序列化层的解析产物（不含 paddle 对象，仅文本与图像句柄）。"""

    markdown_text: str
    markdown_images: dict[str, Any] = field(default_factory=dict)  # 相对路径 → 图像(.save)
    raw_json: list[dict[str, Any]] = field(default_factory=list)


def _emit(callback: ProgressCallback | None, stage: str) -> None:
    if callback is not None:
        callback(stage)


def predict_image(
    image_path: Path,
    *,
    pipeline: Pipeline,
    on_stage: ProgressCallback | None = None,
) -> ParseResult:
    """对单张图片执行 predict，合并 Markdown 文本与图像资产。"""
    _emit(on_stage, "model_loading")
    try:
        _emit(on_stage, "ocr")
        results = list(pipeline.predict(str(image_path)))
        md_infos = [res.markdown for res in results]
        text = "\n\n".join(md.get("markdown_texts", "") for md in md_infos)
        images: dict[str, Any] = {}
        for md in md_infos:  # 单图作用域仅一个 result，键不冲突
            images.update(md.get("markdown_images") or {})
        raw_json = [_safe_json(res) for res in results]
    except Exception as exc:  # 隔离一切管线异常
        raise OcrError(f"文档解析失败：{exc}") from exc
    return ParseResult(markdown_text=text or "", markdown_images=images, raw_json=raw_json)


def _safe_json(res: Any) -> dict[str, Any]:
    data = getattr(res, "json", None)
    return data if isinstance(data, dict) else {}
