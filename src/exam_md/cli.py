"""命令行入口：`exam-md init` 预热模型；`exam-md serve` 启动本地 Web 服务。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from exam_md.config import Config


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="exam-md", description="试卷图片转 Markdown 本地工具")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="下载并缓存模型、预热 HPI/OpenVINO 引擎")

    serve = sub.add_parser("serve", help="启动本地 Web 服务")
    serve.add_argument("--host", default=None, help="覆盖监听地址")
    serve.add_argument("--port", type=int, default=None, help="覆盖监听端口")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    cfg = Config.from_env()

    if args.command == "init":
        from exam_md.models.init import run_init

        return run_init(cfg)

    if args.command == "serve":
        from exam_md.web.app import run_server

        return run_server(cfg, host=args.host, port=args.port)

    return 1
