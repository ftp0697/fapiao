"""Phase 3 测试：OCR 适配器（注入 mock 管线，无需 paddle）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from exam_md.ocr.adapter import OcrError, predict_image


class _Res:
    def __init__(self, markdown: dict[str, Any], json: dict[str, Any] | None = None) -> None:
        self.markdown = markdown
        self.json = json or {}


class _Pipeline:
    def __init__(self, results: list[_Res]) -> None:
        self._results = results

    def predict(self, input: str) -> list[_Res]:
        return self._results


def test_predict_merges_text_and_images() -> None:
    pipeline = _Pipeline(
        [_Res({"markdown_texts": "# 标题", "markdown_images": {"imgs/a.png": object()}})]
    )
    stages: list[str] = []
    result = predict_image(Path("x.png"), pipeline=pipeline, on_stage=stages.append)

    assert result.markdown_text == "# 标题"
    assert "imgs/a.png" in result.markdown_images
    assert stages == ["model_loading", "ocr"]


def test_predict_handles_empty_output() -> None:
    result = predict_image(Path("x.png"), pipeline=_Pipeline([]))
    assert result.markdown_text == ""
    assert result.markdown_images == {}


def test_predict_isolates_pipeline_exception() -> None:
    class _Boom:
        def predict(self, input: str) -> Any:
            raise RuntimeError("管线崩溃")

    with pytest.raises(OcrError) as exc:
        predict_image(Path("x.png"), pipeline=_Boom())
    assert "文档解析失败" in str(exc.value)
