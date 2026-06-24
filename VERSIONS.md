# 已测版本矩阵 / Tested Version Matrix

本工具运行于 **Docker 容器（Linux x86-64）**，以保证 OpenVINO HPI 完整支持。

| 组件 | 锁定版本 | 来源 / 安装方式 |
|------|----------|-----------------|
| Python | 3.11 | 镜像基底 `python:3.11-slim`（paddleocr 支持 3.8~3.12） |
| paddlepaddle (CPU) | `==3.2.0` | 官方 CPU 源 `https://www.paddlepaddle.org.cn/packages/stable/cpu/`（PaddleOCR-VL 所需） |
| paddleocr[doc-parser] | `==3.3.3` | PyPI；PaddleOCR-VL-0.9B + PP-DocLayoutV2，正确识别手写答案（3.4+ VL 升级后退化） |
| HPI 依赖（OpenVINO runtime + Paddle2ONNX 插件） | 随 `paddleocr install_hpi_deps cpu` | PaddleOCR 官方 HPI 安装命令 |
| FastAPI / uvicorn / python-multipart / pillow | 见 `pyproject.toml` | PyPI（应用层纯依赖） |

## 依赖锁定说明

- `paddlepaddle` 精确锁定 `3.1.1`：paddlex 3.2.x 的 HPI 后端建议表（`cpu_x64`）仅含
  `paddle30/paddle31/paddle311`，paddle 3.2.x 会触发 “not a supported Paddle version” 而无法启用
  OpenVINO（容器内 `paddlex/inference/utils/hpi.py` 实测验证）。
- `paddleocr` 锁定 `>=3.2.0,<3.3.0` 区间：精确 patch 由官方 PyPI 在构建时解析，**首次成功构建后**在容器内执行
  `python -m pip freeze > requirements.lock` 固化完整 transitive 锁，回填本仓库实现逐字节可复现。
- paddle 系不经 `pyproject.toml` 依赖管理：其权重格式与 HPI 插件、OpenVINO 后端强耦合，必须经专用源与
  `install_hpi_deps` 安装，故与应用层 PyPI 依赖解耦，便于在无 paddle 的开发机运行单元测试。

## 验证 OpenVINO 后端启用

容器首次运行 `exam-md init` 后，PP-StructureV3 以 `enable_hpi=True` 构建，HPI 自动为各可转换子模型
择优 OpenVINO 后端，不可转换者回退 Paddle CPU；实际后端经管线 backend 报告可观测（见 Phase 2 实现）。
