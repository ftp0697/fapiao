"""模型下载/缓存预热与就绪自检。

`run_init` 构建一次 PPStructureV3(enable_hpi=True) 并预热推理，触发子模型下载与 HPI 引擎
构建（缓存到模型目录），并打印各子模型实际后端报告（OpenVINO / Paddle CPU）。
`check_ready` 为 GET /api/ready 提供轻量就绪探测。
"""

from __future__ import annotations

from exam_md.config import Config
from exam_md.ocr.engine import BackendReport


def run_init(cfg: Config) -> int:
    from exam_md.ocr import engine

    print("正在初始化 PP-StructureV3 模型：首次运行将下载子模型并构建 HPI 引擎，可能耗时数分钟……")
    try:
        _, report = engine.build_pipeline(cfg)
    except ModuleNotFoundError as exc:
        print(f"初始化失败：缺少依赖 `{exc.name}`。请在 Linux x86-64 容器内构建镜像后再运行 `exam-md init`。")
        return 1
    except Exception as exc:  # 隔离一切初始化异常，给出可操作中文提示
        print(f"初始化失败：{exc}")
        print(f"请检查网络连通性与模型缓存目录 {cfg.model_cache_dir} 的读写权限后重试。")
        return 1

    _print_backend_report(report)
    print("模型初始化完成。现在可执行 `exam-md serve` 启动本地服务。")
    return 0


def check_ready(cfg: Config) -> tuple[bool, str]:
    """返回 (是否就绪, 中文可操作消息)。

    就绪判据：进程内管线已构建，或模型缓存目录非空（构建可用性最终由 serve 启动时验证）。
    """
    from exam_md.ocr import engine

    if engine.is_built():
        return True, "模型已就绪"

    cache = cfg.model_cache_dir
    if cache.is_dir() and any(cache.iterdir()):
        return True, "模型缓存已就绪"

    return False, f"模型未就绪：请先在容器内运行 `exam-md init` 下载并预热模型（缓存目录 {cache}）"


def _print_backend_report(report: BackendReport) -> None:
    if report.used_openvino:
        print("OpenVINO 后端已启用：可转换子模型经 OpenVINO 推理。")
    else:
        print("警告：未检测到 OpenVINO 后端，可转换子模型可能已回退至 Paddle CPU；请核对 HPI 依赖是否完整。")
    if report.paddle_cpu_fallback:
        print("部分子模型使用 Paddle CPU 后端（不可转换子模型的安全回退）。")
    for line in report.lines:
        print(f"  · {line}")
