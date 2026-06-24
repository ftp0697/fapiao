"""集中配置：从环境变量加载，提供不可变默认值。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# 受支持的图片扩展名（小写）。实际内容格式由上传校验经 PIL 复核。
SUPPORTED_EXTENSIONS: tuple[str, ...] = ("jpg", "jpeg", "png")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    return Path(raw).expanduser() if raw else default


@dataclass(frozen=True, slots=True)
class Config:
    """运行期配置；容器默认值面向 Linux 容器，测试经 from_env / 直接构造覆盖。"""

    host: str = "0.0.0.0"
    port: int = 8000
    max_upload_mb: int = 20
    workdir: Path = Path("/data/tasks")
    model_cache_dir: Path = Path("/root/.paddlex")
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = 60

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            host=os.getenv("EXAM_MD_HOST", "0.0.0.0"),
            port=_env_int("EXAM_MD_PORT", 8000),
            max_upload_mb=_env_int("EXAM_MD_MAX_UPLOAD_MB", 20),
            workdir=_env_path("EXAM_MD_WORKDIR", Path("/data/tasks")),
            model_cache_dir=_env_path("EXAM_MD_MODEL_CACHE", Path("/root/.paddlex")),
            llm_base_url=os.getenv("EXAM_MD_LLM_BASE_URL", ""),
            llm_api_key=os.getenv("EXAM_MD_LLM_API_KEY", ""),
            llm_model=os.getenv("EXAM_MD_LLM_MODEL", ""),
            llm_timeout=_env_int("EXAM_MD_LLM_TIMEOUT", 60),
        )
