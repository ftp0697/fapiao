"""批改端点测试：404/409/503 校验与 SSE 流式转发，经 monkeypatch 隔离真实网络。"""

from __future__ import annotations

import io
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from exam_md.config import Config
from exam_md.tasks.orchestrator import Orchestrator
from exam_md.web.app import create_app


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
    return buf.getvalue()


def _fake_runner(input_path: Path, task_dir: Path, on_stage) -> dict:
    (task_dir / "output.md").write_text("# 试卷\n1+1=?", encoding="utf-8")
    return {"markdown": "# 试卷\n1+1=?", "assets": [], "meta": {}}


def _client(cfg: Config, runner=_fake_runner) -> TestClient:
    return TestClient(create_app(cfg, orchestrator=Orchestrator(cfg, runner)))


def _run_to_success(client: TestClient) -> str:
    resp = client.post("/api/tasks", files={"file": ("exam.png", _png_bytes(), "image/png")})
    assert resp.status_code == 202
    task_id = resp.json()["task_id"]
    for _ in range(50):
        if client.get(f"/api/tasks/{task_id}").json()["status"] in ("succeeded", "failed"):
            break
    assert client.get(f"/api/tasks/{task_id}").json()["status"] == "succeeded"
    return task_id


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return Config(workdir=tmp_path / "tasks", model_cache_dir=tmp_path / "models")


@pytest.fixture
def llm_cfg(tmp_path: Path) -> Config:
    return Config(
        workdir=tmp_path / "tasks",
        model_cache_dir=tmp_path / "models",
        llm_base_url="http://llm.local/v1",
        llm_model="grader-x",
    )


def test_grade_task_not_found(llm_cfg: Config) -> None:
    with _client(llm_cfg) as client:
        resp = client.post("/api/tasks/unknown/grade")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "error"


def test_grade_not_succeeded(llm_cfg: Config) -> None:
    gate = threading.Event()

    def blocking_runner(input_path: Path, task_dir: Path, on_stage) -> dict:
        gate.wait(timeout=5)
        (task_dir / "output.md").write_text("ok", encoding="utf-8")
        return {"markdown": "ok", "assets": [], "meta": {}}

    with _client(llm_cfg, runner=blocking_runner) as client:
        task_id = client.post("/api/tasks", files={"file": ("a.png", _png_bytes(), "image/png")}).json()["task_id"]
        resp = client.post(f"/api/tasks/{task_id}/grade")
        gate.set()
    assert resp.status_code == 409


def test_grade_llm_disabled(cfg: Config) -> None:
    with _client(cfg) as client:
        task_id = _run_to_success(client)
        resp = client.post(f"/api/tasks/{task_id}/grade")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "service_unavailable"


def test_grade_stream_ok(llm_cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    async def fake_stream(markdown_text, *, base_url, api_key, model, timeout):
        captured["model"] = model
        assert "试卷" in markdown_text
        yield "讲解："
        yield "做得不错"

    monkeypatch.setattr("exam_md.web.routes.stream_grade", fake_stream)
    with _client(llm_cfg) as client:
        task_id = _run_to_success(client)
        resp = client.post(f"/api/tasks/{task_id}/grade")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert captured["model"] == "grader-x"  # 未传 body，回退环境变量配置
    assert "讲解：" in resp.text
    assert "做得不错" in resp.text
    assert "[DONE]" in resp.text


def test_grade_body_config_overrides(cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    async def fake_stream(markdown_text, *, base_url, api_key, model, timeout):
        captured.update(base_url=base_url, api_key=api_key, model=model)
        yield "ok"

    monkeypatch.setattr("exam_md.web.routes.stream_grade", fake_stream)
    with _client(cfg) as client:  # cfg 无环境变量回退，仅靠 body
        task_id = _run_to_success(client)
        resp = client.post(
            f"/api/tasks/{task_id}/grade",
            json={"base_url": "http://web/v1", "api_key": "sk-web", "model": "web-model"},
        )
    assert resp.status_code == 200
    assert captured == {"base_url": "http://web/v1", "api_key": "sk-web", "model": "web-model"}
    assert "ok" in resp.text


def test_llm_models_ok(cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_list(*, base_url, api_key, timeout):
        assert base_url == "http://web/v1"
        return ["m-a", "m-b"]

    monkeypatch.setattr("exam_md.web.routes.list_models", fake_list)
    with _client(cfg) as client:
        resp = client.post("/api/llm/models", json={"base_url": "http://web/v1", "api_key": "sk-web"})
    assert resp.status_code == 200
    assert resp.json()["models"] == ["m-a", "m-b"]


def test_llm_models_missing_base_url(cfg: Config) -> None:
    with _client(cfg) as client:
        resp = client.post("/api/llm/models", json={})
    assert resp.status_code == 503


def test_llm_models_upstream_error(cfg: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    from exam_md.grading import GradingError

    async def fake_list(*, base_url, api_key, timeout):
        raise GradingError("上游 401")

    monkeypatch.setattr("exam_md.web.routes.list_models", fake_list)
    with _client(cfg) as client:
        resp = client.post("/api/llm/models", json={"base_url": "http://web/v1"})
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "bad_gateway"


def test_models_send_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    import httpx

    from exam_md.grading import client as grading_client

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("user-agent")
        return httpx.Response(200, json={"data": [{"id": "gpt-x"}]})

    real_async_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        return real_async_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(grading_client.httpx, "AsyncClient", fake_client)
    models = asyncio.run(grading_client.list_models(base_url="http://x/v1", api_key="k"))
    assert models == ["gpt-x"]
    assert seen["ua"] == "claude-cli/2.1.185 (external, cli)"


def test_grade_upstream_error_friendly(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    import httpx

    from exam_md.grading import GradingError
    from exam_md.grading import client as grading_client

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "No available accounts", "type": "api_error"}})

    real_async_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        return real_async_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(grading_client.httpx, "AsyncClient", fake_client)

    async def drain():
        async for _ in grading_client.stream_grade("md", base_url="http://x/v1", api_key="k", model="m"):
            pass

    with pytest.raises(GradingError) as exc_info:
        asyncio.run(drain())
    msg = str(exc_info.value)
    assert "503" in msg
    assert "No available accounts" in msg
    assert "{" not in msg  # 不再透传原始 JSON
