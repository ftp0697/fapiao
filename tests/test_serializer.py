"""Phase 4 测试：Markdown 序列化器（确定性、契约校验）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from exam_md.markdown.serializer import ContractError, serialize
from exam_md.ocr.adapter import ParseResult


class _Image:
    """最小图像替身：将确定性字节写入目标路径。"""

    def __init__(self, payload: bytes = b"PNG") -> None:
        self._payload = payload

    def save(self, path: str) -> None:
        Path(path).write_bytes(self._payload)


def test_assets_renamed_deterministically_and_refs_rewritten(tmp_path: Path) -> None:
    parse = ParseResult(
        markdown_text="![](imgs/z.png)\n![](imgs/a.png)",
        markdown_images={"imgs/z.png": _Image(), "imgs/a.png": _Image()},
    )
    out = serialize(parse, tmp_path)

    # 按原路径排序：a.png → figure-000，z.png → figure-001
    assert "assets/figure-000.png" in out["markdown"]
    assert "assets/figure-001.png" in out["markdown"]
    assert "imgs/" not in out["markdown"]
    assert (tmp_path / "assets/figure-000.png").is_file()
    assert (tmp_path / "output.md").read_text(encoding="utf-8") == out["markdown"]
    assert {a["path"] for a in out["assets"]} == {"assets/figure-000.png", "assets/figure-001.png"}


def test_serialization_is_byte_deterministic(tmp_path: Path) -> None:
    def run(target: Path) -> bytes:
        parse = ParseResult(
            markdown_text="![](imgs/a.png)",
            markdown_images={"imgs/a.png": _Image()},
        )
        serialize(parse, target)
        return (target / "output.md").read_bytes()

    a = run(tmp_path / "r1")
    b = run(tmp_path / "r2")
    assert a == b


def test_no_image_passthrough(tmp_path: Path) -> None:
    out = serialize(ParseResult(markdown_text="# 纯文本\n$x^2$"), tmp_path)
    assert out["assets"] == []
    assert (tmp_path / "output.md").read_text(encoding="utf-8") == "# 纯文本\n$x^2$"


def test_absolute_path_leak_rejected(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        serialize(ParseResult(markdown_text="见 /root/secret/output.md"), tmp_path)


def test_traversal_ref_rejected(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        serialize(ParseResult(markdown_text="![](../evil.png)"), tmp_path)


def test_dangling_ref_rejected(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        serialize(ParseResult(markdown_text="![](assets/ghost.png)"), tmp_path)
