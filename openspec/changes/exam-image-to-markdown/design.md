## Context

单用户本地工具，将试卷图片解析为供大模型批改的 Markdown。所有歧义已在 plan 阶段消除，技术决策已固定（依据：PaddleOCR 3.x 官方文档 / context7 / 多模型分析）。

硬约束：Python 后端、PP-StructureV3 全管线（内嵌 PP-OCRv5）、CPU + OpenVINO（HPI 安全自动配置）、仅产出 Markdown、单用户本地、iOS 18 毛玻璃原生前端。

## Goals / Non-Goals

**Goals**
- 单图上传 → 解析 → 下载/预览 Markdown 的端到端闭环。
- OpenVINO CPU 后端可验证启用（HPI backend 报告可观测），无 GPU 依赖。
- 异步处理 + 进度反馈，界面不阻塞；处理中第二个任务拒绝（409）。

**Non-Goals**
- 不做大模型批改、用户体系/鉴权、多用户并发队列、批量目录处理、PDF 输入。

## Resolved Decisions

| # | 决策 | 定论 | 依据 |
|---|------|------|------|
| 1 | ASGI 框架 | FastAPI + uvicorn | typed `UploadFile`/JSON 错误/lifespan/Starlette 静态文件；单用户场景 Starlette 无收益 |
| 2 | 管线封装 | `from paddleocr import PPStructureV3` → `predict()` + `save_to_markdown()`/`save_to_json()` | PaddleOCR 3.x 官方 API；`paddlex_config` 仅作逃生口 |
| 3 | OpenVINO 启用 | `enable_hpi=True` 安全自动配置（CPU 自动择 Paddle/OpenVINO/TRT），运行于 Docker/Linux 保证 OpenVINO | 官方：PP-StructureV3「pre-selected optimal backend such as Paddle, OpenVINO, or TRT」 |
| 4 | Markdown 导出 | 复用内置 `save_to_markdown()` + 薄后处理层（相对路径规整/契约校验）；不达标才自定义 | 内置导出最贴合 pipeline 结果 schema |
| 5 | 异步 | 内存任务表 + 单 worker `ThreadPoolExecutor`；阻塞 OCR 离开事件循环；第二任务 409 | 单 worker 避免模型并发竞争与 CPU 超额订阅 |
| 6 | 依赖固定 | 精确锁版本 + constraints/lock，封进 Docker 镜像（Python minor / paddleocr / paddlepaddle-cpu / Paddle2ONNX / HPI 插件 / OpenVINO runtime） | 模型格式·插件·后端兼容性强耦合 |
| 7 | 运行载体 | Docker 容器（Linux x86-64），端口发布到宿主 `127.0.0.1:<port>` | 保证 OpenVINO HPI 完整支持；官方 HPI「Docker 高度推荐」 |

## Architecture

```
[Windows 宿主浏览器]  ──HTTP──▶  127.0.0.1:<port>  ──published──▶  [Docker 容器 (Linux x86-64)]
                                                                     │
                                                          [FastAPI + uvicorn @0.0.0.0]
                                                          ├─ 静态前端 (HTML/CSS/JS + 本地 vendored md-it/KaTeX/DOMPurify)
                                                          ├─ Upload & Validate  (类型/大小/可解码校验)
                                                          ├─ Task Orchestrator  (内存任务表 + 单 worker ThreadPoolExecutor, 409 并发拒绝)
                                                          ├─ OCR Adapter        (PPStructureV3(enable_hpi=True).predict)
                                                          │     └─ HPI 自动 OpenVINO / Paddle CPU 回退
                                                          ├─ Markdown Serializer (save_to_markdown + 相对路径后处理 + 契约校验)
                                                          └─ Model Init/Readiness (首次下载缓存 + /api/ready 自检)
```

## API Contract

| Method | Path | 说明 |
|--------|------|------|
| GET | `/api/ready` | `{ready, message, max_upload_mb, supported:["jpg","jpeg","png"]}` |
| POST | `/api/tasks` | multipart `file`；成功 `202 {task_id,status:"pending",links}`；错误 `400/413/415 {error:{code,message(中文)}}`；处理中再传 `409` |
| GET | `/api/tasks/{id}` | `{task_id,status:pending|processing|succeeded|failed,progress:{percent,stage,message},result?,error?}` |
| GET | `/api/tasks/{id}/result` | `{task_id,markdown,assets:[{path,url,content_type}],meta:{engine,backend}}` |
| GET | `/api/tasks/{id}/download` | `text/markdown; charset=utf-8` + `Content-Disposition: attachment` |
| GET | `/api/tasks/{id}/assets/{relpath}` | Markdown 相对路径引用的图像资产 |

进度分段（stage→percent 带）：`queued 0-5 → model_loading 5-15 → layout 15-35 → ocr 35-65 → table/formula 65-85 → markdown 85-98 → done 100`。
轮询间隔：常态 800ms / 30s 后 1500ms / 隐藏标签页 3000ms。错误信封统一 `{error:{code,message}}`。

## Data Shapes

- `Task`: `{ id, status, stage, percent, message, created_at, result_ref, error }`
- 状态机：`pending → processing → (succeeded | failed)`，单向，终态不可变。
- 任务工作区：`<workdir>/<task_id>/`（输入图、`output.md`、`assets/figure-*.png`）；所有路径不得越出该目录。

## PBT Properties (invariant → falsification)

1. **状态单调**：`pending→processing→succeeded|failed`，终态不再变化 → 随机事件序列断言无逆向跃迁。
2. **拒绝即无副作用**：被拒上传不创建 task、不留任务目录 → 注入超限/错类型/损坏图，断言无新目录。
3. **任务隔离**：接受的上传恰好 1 个 task id，所有生成路径在该任务目录内 → 路径前缀断言。
4. **单并发**：worker=1 时任意时刻 ≤1 个 PPStructureV3 预测在跑 → 并发提交断言第 2 个得 409。
5. **故障隔离**：任一 OCR 异常只置该 task 为 failed，服务仍可接收/查询其他请求 → 故障注入后健康探测。
6. **结果防串台**：仅 succeeded 可下载，绝不返回他任务的陈旧产物 → 跨任务取结果断言隔离。
7. **资产相对且存在**：Markdown 图片引用为规范化相对路径、无 `..`、每个被引资产真实存在 → 解析 md 校验。
8. **无绝对路径泄露**：生成 Markdown 不含宿主/容器绝对文件系统路径 → 正则扫描断言。
9. **序列化确定性**：对固定的规范化解析结果，Markdown 序列化确定且保持阅读顺序 → 同输入多次序列化逐字节相等。
10. **上传校验完备**：同时强制字节上限与「可解码的受支持图像内容」，非仅扩展名 → 扩展名伪造/MIME 伪造样本断言拒绝。

## Risks / Trade-offs

- **OpenVINO 子模型覆盖不完整**：HPI 自动模式逐子模型择优，部分子模型回退 Paddle CPU → 可用性优先；backend 报告记录实际后端用于验收。
- **首次模型下载 / HPI 引擎构建慢或受代理影响**：`init` 预热 + 缓存挂载卷；失败给可操作中文提示。
- **大尺寸手机照片**：解码失败/高内存/编译尖峰 → 上传前尺寸与字节双校验，必要时降采样。
- **内置 Markdown 与契约偏差**（公式定界符/表格/相对路径）→ 后处理层规整 + 契约校验，必要时局部自定义序列化。
- **内存任务态**：进程重启丢进度 → 单用户本地可接受，文档说明。

## Migration / Rollout

- 全新能力，无迁移。交付：`Dockerfile` + `docker-compose.yml`（挂载模型缓存卷、发布 `127.0.0.1:<port>`）+ 容器内 `init`(预热) / `serve`(启动) 入口。
- 与既有 `merge-invoice-order-images-pdf` 变更解耦，互不影响。
