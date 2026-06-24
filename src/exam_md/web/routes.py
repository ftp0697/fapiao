"""FastAPI 路由：就绪、任务创建/查询、结果/下载/资产，统一中文错误信封。

错误信封统一 `{"error": {"code", "message"}}`。资产端点做路径净化，杜绝目录穿越。
结果/下载仅对 succeeded 开放，绝不返回他任务产物。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from exam_md.config import SUPPORTED_EXTENSIONS
from exam_md.grading import GradingError, list_models, stream_grade
from exam_md.models.init import check_ready
from exam_md.tasks.orchestrator import ConcurrencyError
from exam_md.upload.validate import UploadError, validate_upload

_STATUS_CODE = {
    400: "bad_request",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    502: "bad_gateway",
    503: "service_unavailable",
}


def safe_asset_target(workdir: Path, task_id: str, relpath: str) -> Path | None:
    """解析任务资产的真实路径；越出 assets 目录（含 `..` 穿越）返回 None。"""
    base = (workdir / task_id / "assets").resolve()
    target = (base / relpath).resolve()
    if base != target and not target.is_relative_to(base):
        return None
    return target


def _error(status: int, message: str) -> JSONResponse:
    code = _STATUS_CODE.get(status, "error")
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


async def _read_capped(file: UploadFile, limit: int) -> bytes | None:
    """分块读取上传内容，超过 limit 字节立即中止并返回 None（避免超大请求耗尽内存）。"""
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(65536):
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def register(app) -> None:
    @app.get("/api/ready")
    async def ready(request: Request):
        cfg = request.app.state.cfg
        ok, message = check_ready(cfg)
        return {
            "ready": ok,
            "message": message,
            "max_upload_mb": cfg.max_upload_mb,
            "supported": list(SUPPORTED_EXTENSIONS),
        }

    @app.post("/api/tasks")
    async def create_task(request: Request, file: UploadFile):
        cfg = request.app.state.cfg
        data = await _read_capped(file, cfg.max_upload_bytes)
        if data is None:
            return _error(413, f"文件过大，超过上限 {cfg.max_upload_mb}MB")
        try:
            ext = validate_upload(file.filename or "", data, cfg)
        except UploadError as exc:
            return _error(exc.status_code, exc.message)
        try:
            task = request.app.state.orch.submit(data, ext)
        except ConcurrencyError as exc:
            return _error(409, str(exc))
        return JSONResponse(
            status_code=202,
            content={
                "task_id": task.id,
                "status": task.status,
                "links": {
                    "self": f"/api/tasks/{task.id}",
                    "result": f"/api/tasks/{task.id}/result",
                    "download": f"/api/tasks/{task.id}/download",
                },
            },
        )

    @app.get("/api/tasks/{task_id}")
    async def task_status(request: Request, task_id: str):
        task = request.app.state.orch.get(task_id)
        if task is None:
            return _error(404, "任务不存在")
        body = task.snapshot()
        if task.status == "succeeded":
            body["result"] = _result_with_urls(task_id, task.result)
        return body

    @app.get("/api/tasks/{task_id}/result")
    async def task_result(request: Request, task_id: str):
        task = request.app.state.orch.get(task_id)
        if task is None:
            return _error(404, "任务不存在")
        if task.status != "succeeded":
            return _error(409, "任务尚未成功完成，暂无结果")
        return {"task_id": task_id, **_result_with_urls(task_id, task.result)}

    @app.get("/api/tasks/{task_id}/download")
    async def task_download(request: Request, task_id: str):
        cfg = request.app.state.cfg
        task = request.app.state.orch.get(task_id)
        if task is None:
            return _error(404, "任务不存在")
        if task.status != "succeeded":
            return _error(409, "任务尚未成功完成，无法下载")
        path = cfg.workdir / task_id / "output.md"
        if not path.is_file():
            return _error(404, "结果文件不存在")
        return FileResponse(path, media_type="text/markdown; charset=utf-8", filename="result.md")

    @app.post("/api/tasks/{task_id}/grade")
    async def task_grade(request: Request, task_id: str):
        cfg = request.app.state.cfg
        task = request.app.state.orch.get(task_id)
        if task is None:
            return _error(404, "任务不存在")
        if task.status != "succeeded":
            return _error(409, "任务尚未成功完成，无法批改")
        try:
            body = await request.json()
        except Exception:  # 空体或非 JSON：全部回退环境变量
            body = {}
        base_url = (body.get("base_url") or cfg.llm_base_url).strip()
        api_key = (body.get("api_key") or cfg.llm_api_key).strip()
        model = (body.get("model") or cfg.llm_model).strip()
        if not (base_url and model):
            return _error(503, "未配置批改大模型，请在设置中填写 API 地址与模型名")
        path = cfg.workdir / task_id / "output.md"
        if not path.is_file():
            return _error(404, "结果文件不存在")
        markdown_text = path.read_text(encoding="utf-8")

        async def event_stream():
            try:
                async for delta in stream_grade(
                    markdown_text, base_url=base_url, api_key=api_key, model=model, timeout=cfg.llm_timeout
                ):
                    yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
            except GradingError as exc:
                yield f"data: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    @app.post("/api/llm/models")
    async def llm_models(request: Request):
        cfg = request.app.state.cfg
        try:
            body = await request.json()
        except Exception:  # 空体或非 JSON：回退环境变量
            body = {}
        base_url = (body.get("base_url") or cfg.llm_base_url).strip()
        api_key = (body.get("api_key") or cfg.llm_api_key).strip()
        if not base_url:
            return _error(503, "请先填写 API 地址")
        try:
            models = await list_models(base_url=base_url, api_key=api_key, timeout=cfg.llm_timeout)
        except GradingError as exc:
            return _error(502, str(exc))
        return {"models": models}

    @app.get("/api/tasks/{task_id}/assets/{relpath:path}")
    async def task_asset(request: Request, task_id: str, relpath: str):
        cfg = request.app.state.cfg
        task = request.app.state.orch.get(task_id)
        if task is None or task.status != "succeeded":
            return _error(404, "资产不可用")
        target = safe_asset_target(cfg.workdir, task_id, relpath)
        if target is None:
            return _error(400, "非法的资产路径")
        listed = {a["path"] for a in (task.result or {}).get("assets", [])}
        if f"assets/{relpath}" not in listed or not target.is_file():
            return _error(404, "资产不存在")
        return FileResponse(target)


def _result_with_urls(task_id: str, result: dict | None) -> dict:
    if not result:
        return {}
    assets = [
        {**asset, "url": f"/api/tasks/{task_id}/{asset['path']}"}
        for asset in result.get("assets", [])
    ]
    return {**result, "assets": assets}
