"""FastAPI 应用装配与 serve 入口。

create_app 支持注入 orchestrator/prewarm 以便测试（无需 paddle）；生产环境经 lifespan 在
启动时构建一次 PP-StructureV3 单例（失败给中文提示，不阻断启动，由 /api/ready 反映状态）。
静态前端在 API 路由注册后挂载于根路径，避免拦截 /api。
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from exam_md.config import Config
from exam_md.tasks.orchestrator import Orchestrator
from exam_md.web import routes

_STATIC_DIR = Path(__file__).parent / "static"


class _RevalidatingStatic(StaticFiles):
    """前端资源始终携带 no-cache：保留 etag 协商（命中即 304），杜绝浏览器用旧 app.js。"""

    def file_response(self, full_path, stat_result, scope: Scope, status_code: int = 200) -> Response:
        resp = super().file_response(full_path, stat_result, scope, status_code)
        resp.headers["cache-control"] = "no-cache"
        return resp


def create_app(
    cfg: Config,
    *,
    orchestrator: Orchestrator | None = None,
    prewarm: Callable[[], None] | None = None,
) -> FastAPI:
    app = FastAPI(title="exam-md", lifespan=_make_lifespan(cfg, prewarm))
    app.state.cfg = cfg
    app.state.orch = orchestrator or _build_production_orchestrator(cfg)
    routes.register(app)
    if _STATIC_DIR.is_dir():
        app.mount("/", _RevalidatingStatic(directory=str(_STATIC_DIR), html=True), name="static")
    return app


def run_server(cfg: Config, host: str | None = None, port: int | None = None) -> int:
    import uvicorn

    cfg.workdir.mkdir(parents=True, exist_ok=True)
    app = create_app(cfg, prewarm=_production_prewarm(cfg))
    uvicorn.run(app, host=host or cfg.host, port=port or cfg.port)
    return 0


def _make_lifespan(cfg: Config, prewarm: Callable[[], None] | None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if prewarm is not None:
            prewarm()
        print(f"服务已就绪：请在宿主浏览器访问 http://127.0.0.1:{cfg.port}/")
        try:
            yield
        finally:
            app.state.orch.shutdown()

    return lifespan


def _build_production_orchestrator(cfg: Config) -> Orchestrator:
    def runner(input_path: Path, task_dir: Path, on_stage: Callable[[str], None]) -> dict:
        from exam_md.markdown import serializer
        from exam_md.ocr import adapter, engine

        pipeline = engine.get_pipeline(cfg)
        parse = adapter.predict_image(input_path, pipeline=pipeline, on_stage=on_stage)
        report = engine.get_backend_report()
        meta = {"engine": "PaddleOCR-VL", "backend": report.as_meta() if report else {}}
        return serializer.serialize(parse, task_dir, meta=meta)

    return Orchestrator(cfg, runner)


def _production_prewarm(cfg: Config) -> Callable[[], None]:
    def warm() -> None:
        try:
            from exam_md.ocr import engine

            engine.get_pipeline(cfg)
            print("模型已加载，HPI 引擎就绪。")
        except Exception as exc:  # 模型未就绪不阻断启动
            print(f"警告：模型未就绪（{exc}）。请在容器内运行 `exam-md init` 后重启服务。")

    return warm
