"""上传校验：扩展名 + 字节上限 + 可解码图像内容。

不仅校验扩展名：强制「可解码的受支持图像内容」（PIL 验证），抵御扩展名/MIME 伪造
（PBT 不变量 10）。失败抛出携带 HTTP 状态码与中文消息的 UploadError。
"""

from __future__ import annotations

import io

from exam_md.config import Config, SUPPORTED_EXTENSIONS


class UploadError(Exception):
    """携带 HTTP 状态码与中文消息的上传校验错误。"""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def extension_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def validate_upload(filename: str, data: bytes, cfg: Config) -> str:
    """校验通过返回归一化扩展名；失败抛出 UploadError(400/413/415)。"""
    ext = extension_of(filename)
    if ext not in SUPPORTED_EXTENSIONS:
        raise UploadError(415, f"不支持的文件类型，仅支持 {'/'.join(SUPPORTED_EXTENSIONS)}")
    if len(data) > cfg.max_upload_bytes:
        raise UploadError(413, f"文件过大，超过上限 {cfg.max_upload_mb}MB")
    if not data:
        raise UploadError(400, "文件为空，请重新上传")
    _ensure_decodable(data)
    return ext


def _ensure_decodable(data: bytes) -> None:
    from PIL import Image  # 重型依赖，延迟导入

    try:
        with Image.open(io.BytesIO(data)) as image:
            fmt = image.format
            image.verify()
    except Exception as exc:  # 损坏或伪造的图像内容
        raise UploadError(400, "图像无法解码，请上传有效的 jpg/jpeg/png 文件") from exc
    if fmt not in ("PNG", "JPEG"):  # 真实内容格式校验，抵御扩展名伪造
        raise UploadError(415, "文件实际内容并非 jpg/jpeg/png，请上传真实的受支持图像")
