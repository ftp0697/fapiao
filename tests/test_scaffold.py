"""Phase 1 脚手架完整性测试：包可导入、版本单一来源、配置加载。"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

import exam_md
from exam_md.config import SUPPORTED_EXTENSIONS, Config

SUBMODULES = [
    "cli",
    "config",
    "models.init",
    "ocr.engine",
    "ocr.adapter",
    "markdown.serializer",
    "tasks.orchestrator",
    "upload.validate",
    "web.app",
]


def test_version_is_single_source() -> None:
    assert isinstance(exam_md.__version__, str)
    assert exam_md.__version__


@pytest.mark.parametrize("module", SUBMODULES)
def test_submodules_import_without_paddle(module: str) -> None:
    importlib.import_module(f"exam_md.{module}")


def test_config_defaults() -> None:
    cfg = Config()
    assert cfg.host == "0.0.0.0"
    assert cfg.port == 8000
    assert cfg.max_upload_bytes == 20 * 1024 * 1024
    assert SUPPORTED_EXTENSIONS == ("jpg", "jpeg", "png")


def test_config_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EXAM_MD_PORT", "9123")
    monkeypatch.setenv("EXAM_MD_MAX_UPLOAD_MB", "5")
    monkeypatch.setenv("EXAM_MD_WORKDIR", str(tmp_path))
    cfg = Config.from_env()
    assert cfg.port == 9123
    assert cfg.max_upload_mb == 5
    assert cfg.max_upload_bytes == 5 * 1024 * 1024
    assert cfg.workdir == tmp_path


def test_config_from_env_ignores_invalid_int(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAM_MD_PORT", "not-a-number")
    assert Config.from_env().port == 8000
