"""Phase 5 测试：API 生命周期、上传校验、409 并发、结果/下载/资产、路径穿越。

经注入 fake runner 驱动编排器，全程不依赖 paddle。
"""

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
from exam_md.web.routes import safe_asset_target


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="PNG")
    return buf.getvalue()


def _fake_runner(input_path: Path, task_dir: Path, on_stage) -> dict:
    on_stage("ocr")
    (task_dir / "assets").mkdir(parents=True, exist_ok=True)
    (task_dir / "assets" / "figure-000.png").write_bytes(b"PNG")
    (task_dir / "output.md").write_text("# 结果\n![](assets/figure-000.png)", encoding="utf-8")
    return {
        "markdown": "# 结果\n![](assets/figure-000.png)",
        "assets": [{"path": "assets/figure-000.png", "content_type": "image/png"}],
        "meta": {"engine": "PP-StructureV3", "backend": {}},
    }


def _client(cfg: Config, runner=_fake_runner) -> TestClient:
    app = create_app(cfg, orchestrator=Orchestrator(cfg, runner))
    return TestClient(app)


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return Config(workdir=tmp_path / "tasks", model_cache_dir=tmp_path / "models")


def test_ready_endpoint(cfg: Config) -> None:
    with _client(cfg) as client:
        body = client.get("/api/ready").json()
    assert body["supported"] == ["jpg", "jpeg", "png"]
    assert body["max_upload_mb"] == cfg.max_upload_mb


def test_upload_lifecycle_result_download_asset(cfg: Config) -> None:
    with _client(cfg) as client:
        resp = client.post("/api/tasks", files={"file": ("exam.png", _png_bytes(), "image/png")})
        assert resp.status_code == 202
        task_id = resp.json()["task_id"]

        for _ in range(50):
            status = client.get(f"/api/tasks/{task_id}").json()
            if status["status"] in ("succeeded", "failed"):
                break
        assert status["status"] == "succeeded"
        assert status["progress"]["percent"] == 100

        result = client.get(f"/api/tasks/{task_id}/result").json()
        assert result["markdown"].startswith("# 结果")
        assert result["assets"][0]["url"] == f"/api/tasks/{task_id}/assets/figure-000.png"

        download = client.get(f"/api/tasks/{task_id}/download")
        assert download.status_code == 200
        assert download.headers["content-type"].startswith("text/markdown")
        assert "attachment" in download.headers["content-disposition"]

        asset = client.get(f"/api/tasks/{task_id}/assets/figure-000.png")
        assert asset.status_code == 200
        assert asset.content == b"PNG"


def test_reject_unsupported_type(cfg: Config) -> None:
    with _client(cfg) as client:
        resp = client.post("/api/tasks", files={"file": ("note.txt", b"hello", "text/plain")})
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "unsupported_media_type"


def test_reject_oversized(tmp_path: Path) -> None:
    cfg = Config(workdir=tmp_path / "t", model_cache_dir=tmp_path / "m", max_upload_mb=0)
    with _client(cfg) as client:
        resp = client.post("/api/tasks", files={"file": ("exam.png", _png_bytes(), "image/png")})
    assert resp.status_code == 413


def test_reject_undecodable(cfg: Config) -> None:
    with _client(cfg) as client:
        resp = client.post("/api/tasks", files={"file": ("fake.png", b"not an image", "image/png")})
    assert resp.status_code == 400


def test_reject_format_mismatch(cfg: Config) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format="GIF")  # 真实 GIF 伪装成 .png
    with _client(cfg) as client:
        resp = client.post("/api/tasks", files={"file": ("fake.png", buf.getvalue(), "image/png")})
    assert resp.status_code == 415


def test_second_submission_rejected_with_409(cfg: Config) -> None:
    gate = threading.Event()

    def blocking_runner(input_path: Path, task_dir: Path, on_stage) -> dict:
        gate.wait(timeout=5)
        (task_dir / "output.md").write_text("ok", encoding="utf-8")
        return {"markdown": "ok", "assets": [], "meta": {}}

    with _client(cfg, runner=blocking_runner) as client:
        first = client.post("/api/tasks", files={"file": ("a.png", _png_bytes(), "image/png")})
        assert first.status_code == 202
        second = client.post("/api/tasks", files={"file": ("b.png", _png_bytes(), "image/png")})
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "conflict"
        gate.set()


def test_result_blocked_before_success(cfg: Config) -> None:
    with _client(cfg) as client:
        missing = client.get("/api/tasks/unknown/result")
    assert missing.status_code == 404


def test_safe_asset_target_blocks_traversal(tmp_path: Path) -> None:
    assert safe_asset_target(tmp_path, "t1", "figure-000.png") is not None
    assert safe_asset_target(tmp_path, "t1", "../../secret.md") is None
    assert safe_asset_target(tmp_path, "t1", "../t2/assets/x.png") is None
