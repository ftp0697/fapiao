"""PP-StructureV3 管线单例构建与 HPI 后端可观测报告。

paddleocr / PIL 为重型依赖，仅在构建管线或生成预热图时延迟导入，保证无 paddle 的
开发机可导入本模块并对纯逻辑（后端日志解析）做单元测试。

HPI 依赖 PaddleX，并在「首次推理构建推理引擎」时通过日志输出所选后端
（Paddle Inference / OpenVINO / ONNX Runtime / TensorRT）。本模块在构建管线并执行一次
预热推理的全过程捕获该日志，解析为可验证的后端报告（task 2.3 / 2.4）。依据：PaddleOCR
官方 High-Performance Inference 文档（首次推理构建引擎、自动择优后端）。
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from exam_md.config import Config

if TYPE_CHECKING:
    from exam_md.ocr.adapter import Pipeline

# HPI 可能选用的后端关键词（小写子串匹配）→ 归一化后端名。openvino 优先于 paddle，
# 以便单行同时提及时按更具体者归类。
_BACKEND_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("openvino", "openvino"),
    ("tensorrt", "tensorrt"),
    ("onnx", "onnxruntime"),
    ("paddle inference", "paddle"),
    ("paddle_inference", "paddle"),
)

# 捕获 HPI 后端日志的来源 logger。
_HPI_LOGGERS: tuple[str, ...] = ("paddlex", "paddleocr", "ppstructure")

_lock = threading.Lock()
_pipeline: Any = None
_report: "BackendReport | None" = None


@dataclass(slots=True)
class BackendReport:
    """HPI 后端选择的可观测快照。"""

    lines: list[str] = field(default_factory=list)       # 提及后端的原始日志行（供验证）
    backends: dict[str, str] = field(default_factory=dict)  # 归一化后端名 → 首个命中日志行
    used_openvino: bool = False
    paddle_cpu_fallback: bool = False

    def as_meta(self) -> dict[str, Any]:
        return {
            "used_openvino": self.used_openvino,
            "paddle_cpu_fallback": self.paddle_cpu_fallback,
            "backends": sorted(self.backends),
            "log_lines": self.lines,
        }


def parse_backend_report(log_lines: list[str]) -> BackendReport:
    """从捕获的日志行解析后端使用情况（纯函数，可离线测试）。"""
    report = BackendReport()
    for raw in log_lines:
        low = raw.lower()
        for keyword, backend in _BACKEND_KEYWORDS:
            if keyword in low:
                report.lines.append(raw.strip())
                report.backends.setdefault(backend, raw.strip())
                break
    report.used_openvino = "openvino" in report.backends
    report.paddle_cpu_fallback = "paddle" in report.backends
    return report


class _ListHandler(logging.Handler):
    """将格式化日志收集到列表的轻量 handler。"""

    def __init__(self, sink: list[str]) -> None:
        super().__init__(level=logging.DEBUG)
        self.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        self._sink.append(self.format(record))


@contextmanager
def _capture_hpi_logs():
    """临时捕获 HPI 相关 logger 的输出，退出时完整复原。"""
    records: list[str] = []
    handler = _ListHandler(records)

    restore: list[tuple[logging.Logger, int]] = []
    for name in _HPI_LOGGERS:
        logger = logging.getLogger(name)
        restore.append((logger, logger.level))
        logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)
    try:
        yield records
    finally:
        for logger, level in restore:
            logger.removeHandler(handler)
            logger.setLevel(level)


def _make_warmup_image() -> Path:
    """生成一张极小的白底图用于触发 HPI 引擎构建（首次推理）。"""
    from PIL import Image

    tmp = Path(tempfile.mkdtemp(prefix="exam-md-warmup-"))
    path = tmp / "warmup.png"
    Image.new("RGB", (64, 64), color="white").save(path)
    return path


def build_pipeline(cfg: Config) -> tuple["Pipeline", BackendReport]:
    """构建 PaddleOCRVL 并执行一次预热推理，返回 (管线, 后端报告)。

    首次调用触发 0.9B 视觉语言模型下载与加载，可能耗时数分钟（之后由模型目录缓存复用）。
    """
    from paddleocr import PaddleOCRVL  # 重型依赖，延迟导入

    warmup = _make_warmup_image()
    with _capture_hpi_logs() as records:
        pipeline = PaddleOCRVL()
        try:
            for _ in pipeline.predict(str(warmup)):
                pass
        finally:
            shutil.rmtree(warmup.parent, ignore_errors=True)
    return pipeline, parse_backend_report(records)


def get_pipeline(cfg: Config) -> "Pipeline":
    """进程内单例（线程安全）；serve 启动时构建一次，全程复用。"""
    global _pipeline, _report
    if _pipeline is None:
        with _lock:
            if _pipeline is None:
                _pipeline, _report = build_pipeline(cfg)
    return _pipeline


def get_backend_report() -> BackendReport | None:
    return _report


def is_built() -> bool:
    return _pipeline is not None
