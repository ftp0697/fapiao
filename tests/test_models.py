"""Phase 2 测试：HPI 后端报告解析与就绪自检（无需 paddle 运行时）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from exam_md.config import Config
from exam_md.models.init import check_ready
from exam_md.ocr.engine import parse_backend_report


def test_parse_detects_openvino_and_paddle_fallback() -> None:
    report = parse_backend_report(
        [
            "paddlex INFO Using OpenVINO inference backend for layout model",
            "paddlex INFO Falling back to Paddle Inference for formula model",
            "noise line without backend keyword",
        ]
    )
    assert report.used_openvino is True
    assert report.paddle_cpu_fallback is True
    assert set(report.backends) == {"openvino", "paddle"}
    assert len(report.lines) == 2  # 噪声行被过滤


def test_parse_empty_when_no_backend_mentions() -> None:
    report = parse_backend_report(["loading model", "done"])
    assert report.used_openvino is False
    assert report.paddle_cpu_fallback is False
    assert report.backends == {}
    assert report.lines == []


def test_as_meta_shape() -> None:
    meta = parse_backend_report(["x OpenVINO backend"]).as_meta()
    assert meta["used_openvino"] is True
    assert meta["backends"] == ["openvino"]
    assert isinstance(meta["log_lines"], list)


def test_check_ready_false_when_cache_missing(tmp_path: Path) -> None:
    cfg = Config(model_cache_dir=tmp_path / "absent")
    ready, message = check_ready(cfg)
    assert ready is False
    assert "exam-md init" in message


def test_check_ready_false_when_cache_empty(tmp_path: Path) -> None:
    cfg = Config(model_cache_dir=tmp_path)  # 存在但为空
    ready, _ = check_ready(cfg)
    assert ready is False


def test_check_ready_true_when_cache_populated(tmp_path: Path) -> None:
    (tmp_path / "official_models").mkdir()
    cfg = Config(model_cache_dir=tmp_path)
    ready, message = check_ready(cfg)
    assert ready is True
    assert "就绪" in message
