"""内存任务表 + 单 worker ThreadPoolExecutor 编排。

状态机：pending → processing → (succeeded | failed)，单向、终态不可变。
单并发：任意时刻至多一个任务处于 processing；处理中再次提交抛 ConcurrencyError（→ 409）。
推理在工作线程执行，绝不阻塞事件循环。runner 经依赖注入，使编排逻辑可在无 paddle 时测试。
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# stage → 进度百分比下界（design.md 进度分段）。layout/table/formula 为预留细分段位；
# PP-StructureV3 内部子阶段不可外部观测，适配器仅发出 model_loading/ocr 等粗粒度阶段。
_STAGE_PERCENT = {
    "queued": 0,
    "model_loading": 5,
    "layout": 15,
    "ocr": 35,
    "table": 65,
    "formula": 75,
    "markdown": 85,
    "done": 100,
}

# runner(input_path, task_dir, on_stage) -> 结果字典 {markdown, assets, meta}
Runner = Callable[[Path, Path, Callable[[str], None]], dict[str, Any]]


class ConcurrencyError(Exception):
    """已有任务在处理中（→ HTTP 409）。"""


@dataclass(slots=True)
class Task:
    id: str
    status: str = "pending"  # pending | processing | succeeded | failed
    stage: str = "queued"
    percent: int = 0
    message: str = ""
    result: dict[str, Any] | None = None
    error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.id,
            "status": self.status,
            "progress": {"percent": self.percent, "stage": self.stage, "message": self.message},
            "error": self.error,
        }


class Orchestrator:
    def __init__(self, cfg: Any, runner: Runner) -> None:
        self._cfg = cfg
        self._runner = runner
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._active: str | None = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")

    def submit(self, image_bytes: bytes, ext: str) -> Task:
        with self._lock:
            if self._active is not None:
                raise ConcurrencyError("已有任务正在处理，请等待当前任务完成后再试")
            task = Task(id=uuid.uuid4().hex)
            self._tasks[task.id] = task
            self._active = task.id

        task_dir = self._cfg.workdir / task.id
        try:
            task_dir.mkdir(parents=True, exist_ok=True)
            input_path = task_dir / f"input.{ext}"
            input_path.write_bytes(image_bytes)
            self._executor.submit(self._run, task, task_dir, input_path)
        except Exception:  # 创建失败必须释放并发门，否则单并发槽永久占用
            with self._lock:
                self._active = None
            raise
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _run(self, task: Task, task_dir: Path, input_path: Path) -> None:
        try:
            task.status = "processing"
            self._set_stage(task, "model_loading")
            task.result = self._runner(input_path, task_dir, lambda stage: self._set_stage(task, stage))
            self._set_stage(task, "markdown")
            task.status = "succeeded"
            self._set_stage(task, "done")
        except Exception as exc:  # 故障隔离：仅置该任务 failed，服务继续存活
            task.status = "failed"
            task.error = str(exc)
            task.message = f"处理失败：{exc}"
        finally:
            with self._lock:
                self._active = None

    def _set_stage(self, task: Task, stage: str) -> None:
        task.stage = stage
        task.percent = _STAGE_PERCENT.get(stage, task.percent)
