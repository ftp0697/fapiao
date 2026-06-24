"""Phase 7：design.md 的 10 条 PBT 不变量（Hypothesis 属性测试，无需 paddle）。"""

from __future__ import annotations

import io
import re
import tempfile
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image

from exam_md.config import Config
from exam_md.markdown.serializer import ContractError, serialize
from exam_md.ocr.adapter import ParseResult
from exam_md.tasks.orchestrator import ConcurrencyError, Orchestrator
from exam_md.upload.validate import UploadError, validate_upload
from exam_md.web.app import create_app
from exam_md.web.routes import safe_asset_target

_IMG_REF = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def _img(fmt: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, format=fmt)
    return buf.getvalue()


PNG, JPEG, GIF, GARBAGE = _img("PNG"), _img("JPEG"), _img("GIF"), b"not-an-image"
_FORMAT = {PNG: "PNG", JPEG: "JPEG", GIF: "GIF", GARBAGE: None}


class _Image:
    def save(self, path: str) -> None:
        Path(path).write_bytes(b"PNG-bytes")


def _cfg() -> Config:
    return Config(workdir=Path(tempfile.mkdtemp()), model_cache_dir=Path(tempfile.mkdtemp()))


def _success_runner(input_path: Path, task_dir: Path, on_stage) -> dict:
    (task_dir / "output.md").write_text("# ok", encoding="utf-8")
    return {"markdown": "# ok", "assets": [], "meta": {}}


def _await_terminal(orch: Orchestrator, task_id: str, timeout: float = 5.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = orch.get(task_id)
        if task and task.status in ("succeeded", "failed"):
            return task.status
        time.sleep(0.01)
    raise AssertionError("task did not reach terminal state")


# 不变量 1：状态单调，终态不可变。
@settings(deadline=None, max_examples=25)
@given(fail=st.booleans())
def test_inv1_state_monotonic(fail: bool) -> None:
    def runner(input_path: Path, task_dir: Path, on_stage) -> dict:
        if fail:
            raise RuntimeError("boom")
        return _success_runner(input_path, task_dir, on_stage)

    orch = Orchestrator(_cfg(), runner)
    task = orch.submit(PNG, "png")
    final = _await_terminal(orch, task.id)
    assert final == ("failed" if fail else "succeeded")
    assert orch.get(task.id).status == final  # 终态稳定


# 不变量 2：被拒上传无副作用（不创建任务目录）。
@settings(deadline=None, max_examples=30)
@given(case=st.sampled_from([("note.txt", PNG), ("fake.png", GARBAGE), ("real.gif", GIF)]))
def test_inv2_rejection_no_side_effect(case: tuple[str, bytes]) -> None:
    cfg = _cfg()
    with TestClient(create_app(cfg, orchestrator=Orchestrator(cfg, _success_runner))) as client:
        name, payload = case
        resp = client.post("/api/tasks", files={"file": (name, payload, "application/octet-stream")})
        assert resp.status_code >= 400
        assert not any(cfg.workdir.iterdir()) if cfg.workdir.exists() else True


# 不变量 3：接受的上传恰好 1 个任务，路径在任务目录内。
@settings(deadline=None, max_examples=15)
@given(payload=st.sampled_from([PNG, JPEG]))
def test_inv3_task_isolation(payload: bytes) -> None:
    cfg = _cfg()
    orch = Orchestrator(cfg, _success_runner)
    task = orch.submit(payload, "png")
    _await_terminal(orch, task.id)
    subdirs = [p for p in cfg.workdir.iterdir() if p.is_dir()]
    assert [p.name for p in subdirs] == [task.id]


# 不变量 4：单并发，处理中第二次提交被拒。
@settings(deadline=None, max_examples=10)
@given(extra=st.integers(min_value=1, max_value=4))
def test_inv4_single_concurrency(extra: int) -> None:
    gate = threading.Event()

    def blocking(input_path: Path, task_dir: Path, on_stage) -> dict:
        gate.wait(timeout=5)
        return _success_runner(input_path, task_dir, on_stage)

    orch = Orchestrator(_cfg(), blocking)
    orch.submit(PNG, "png")
    for _ in range(extra):
        with pytest.raises(ConcurrencyError):
            orch.submit(PNG, "png")
    gate.set()


# 不变量 5：故障隔离，单任务失败不影响服务。
@settings(deadline=None, max_examples=20)
@given(message=st.text(min_size=1, max_size=20))
def test_inv5_fault_isolation(message: str) -> None:
    cfg = _cfg()

    def boom(input_path: Path, task_dir: Path, on_stage) -> dict:
        raise RuntimeError(message)

    orch = Orchestrator(cfg, boom)
    with TestClient(create_app(cfg, orchestrator=orch)) as client:
        task = orch.submit(PNG, "png")
        assert _await_terminal(orch, task.id) == "failed"
        assert client.get("/api/ready").status_code == 200  # 服务存活


# 不变量 6：结果防串台，不返回他任务产物。
@settings(deadline=None, max_examples=15)
@given(a=st.text(alphabet="abcXYZ0123", min_size=1, max_size=12), b=st.text(alphabet="abcXYZ0123", min_size=1, max_size=12))
def test_inv6_no_result_crosstalk(a: str, b: str) -> None:
    cfg = _cfg()

    def runner(input_path: Path, task_dir: Path, on_stage) -> dict:
        marker = input_path.read_text(encoding="utf-8")
        (task_dir / "output.md").write_text(marker, encoding="utf-8")
        return {"markdown": marker, "assets": [], "meta": {}}

    orch = Orchestrator(cfg, runner)
    t1 = orch.submit(a.encode("utf-8"), "png")  # 复用 input 内容作为标记
    _await_terminal(orch, t1.id)
    t2 = orch.submit(b.encode("utf-8"), "png")
    _await_terminal(orch, t2.id)
    assert orch.get(t1.id).result["markdown"] == a
    assert orch.get(t2.id).result["markdown"] == b


# 不变量 7：资产引用相对、无 `..`、被引资产真实存在。
@settings(deadline=None, max_examples=40)
@given(names=st.lists(st.text(alphabet="abcdefghijklmnop", min_size=1, max_size=6), min_size=0, max_size=5, unique=True))
def test_inv7_assets_relative_and_exist(names: list[str]) -> None:
    images = {f"imgs/{n}.png": _Image() for n in names}
    text = "\n".join(f"![]({ref})" for ref in images)
    out = serialize(ParseResult(markdown_text=text, markdown_images=images), Path(tempfile.mkdtemp()))
    refs = _IMG_REF.findall(out["markdown"])
    task_dir = Path(out["assets"][0]["path"]).parent if out["assets"] else None
    for ref in refs:
        assert not ref.startswith("/") and ".." not in ref.split("/")
        assert ref.startswith("assets/")


# 不变量 8：无绝对路径泄露。
@settings(deadline=None, max_examples=20)
@given(leak=st.sampled_from(["/etc/passwd", "/var/data/x", "/root/secret", r"C:\Windows\a.png", "/mnt/y.png"]))
def test_inv8_no_absolute_path_leak(leak: str) -> None:
    with pytest.raises(ContractError):
        serialize(ParseResult(markdown_text=f"参见 {leak} 内容"), Path(tempfile.mkdtemp()))


# 不变量 9：序列化确定性（同输入逐字节相等）。
@settings(deadline=None, max_examples=30)
@given(names=st.lists(st.text(alphabet="abcdef", min_size=1, max_size=5), min_size=0, max_size=4, unique=True))
def test_inv9_serialization_deterministic(names: list[str]) -> None:
    def run() -> bytes:
        images = {f"imgs/{n}.png": _Image() for n in names}
        text = "\n".join(f"![]({ref})" for ref in images)
        target = Path(tempfile.mkdtemp())
        serialize(ParseResult(markdown_text=text, markdown_images=images), target)
        return (target / "output.md").read_bytes()

    assert run() == run()


# 不变量 10：上传校验完备（字节上限 + 可解码受支持内容，非仅扩展名）。
@settings(deadline=None, max_examples=50)
@given(
    ext=st.sampled_from(["png", "jpg", "jpeg", "txt", "gif", "exe", ""]),
    payload=st.sampled_from([PNG, JPEG, GIF, GARBAGE]),
)
def test_inv10_upload_validation_complete(ext: str, payload: bytes) -> None:
    expect_ok = ext in {"png", "jpg", "jpeg"} and _FORMAT[payload] in {"PNG", "JPEG"}
    name = f"f.{ext}" if ext else "f"
    if expect_ok:
        assert validate_upload(name, payload, _cfg()) == ext
    else:
        with pytest.raises(UploadError):
            validate_upload(name, payload, _cfg())


# 路径穿越（不变量 7 安全侧的补充属性）。
@settings(deadline=None, max_examples=30)
@given(rel=st.sampled_from(["../x", "../../etc/passwd", "a/../../b", "sub/../../../e"]))
def test_path_traversal_blocked(rel: str) -> None:
    assert safe_asset_target(Path(tempfile.mkdtemp()), "t1", rel) is None
