"""Phase 6 测试：静态前端服务与本地化资产（无 CDN）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from exam_md.config import Config
from exam_md.web.app import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Config(workdir=tmp_path)))


def test_index_served(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "试卷图片转 Markdown" in resp.text


def test_index_has_no_cdn_reference(client: TestClient) -> None:
    text = client.get("/").text
    assert "/vendor/" in text
    assert "http://" not in text and "https://" not in text  # 无 CDN 运行时依赖


def test_local_assets_served(client: TestClient) -> None:
    for path in ("/app.js", "/styles.css", "/vendor/markdown-it.min.js", "/vendor/katex/katex.min.css"):
        assert client.get(path).status_code == 200, path


def test_api_routes_take_precedence_over_static_mount(client: TestClient) -> None:
    body = client.get("/api/ready").json()
    assert "supported" in body
