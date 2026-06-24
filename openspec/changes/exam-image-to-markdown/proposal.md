## Why

教师批改试卷前，需要把纸质/拍照试卷转成可被大模型处理的结构化文本。手工转录耗时且易错，尤其是表格、数学公式与手写作答难以保留结构。

本变更引入一个**单用户本地 Web 工具**：上传试卷图片，经 PaddleOCR 3.x 的 **PP-StructureV3**（内嵌 PP-OCRv5）在 **CPU + OpenVINO** 下解析，输出含版面阅读顺序、表格与 LaTeX 公式的 **Markdown 文件**，供下游大模型批改。前端采用 **原生 HTML/CSS/JS** 实现 iOS 18 毛玻璃视觉风格。

## What Changes

- 新增本地 Web 服务（Python ASGI），提供单页上传界面与解析接口，仅监听本机、无需鉴权。
- 新增图片上传能力：接收 `.jpg` / `.jpeg` / `.png` 试卷图片，校验类型与大小，落地到临时工作区。
- 新增 OCR 解析流程：调用 PP-StructureV3 文档解析管线（内嵌 PP-OCRv5 文本识别），输出版面元素、表格、公式与阅读顺序。
- 新增 OpenVINO CPU 推理：通过 PaddleOCR 3.x 高性能推理（HPI）插件将可转换子模型切换到 OpenVINO 后端，不可转换者安全回退到 Paddle CPU。
- 新增 Markdown 生成：将解析结果序列化为单个 `.md` 文件，表格转 Markdown/HTML、公式转 LaTeX、图像区域单独保存并以相对路径引用。
- 新增异步任务与进度反馈：单图 CPU 解析耗时数秒，前端轮询/流式获取进度，避免界面阻塞。
- 新增模型初始化：首次运行下载并缓存 PP-StructureV3 子模型，提供就绪自检。
- 新增 iOS 18 风格前端：毛玻璃（`backdrop-filter` 高斯模糊）、动态渐变背景、细腻阴影的上传与结果预览界面。
- 无破坏性变更；当前仓库无既有应用代码或公开 API。本变更与既有 `merge-invoice-order-images-pdf` 变更互不依赖。

## Capabilities

### New Capabilities
- `exam-image-markdown`: 在本机上传试卷图片，经 PP-StructureV3（PP-OCRv5 + OpenVINO CPU）解析为含表格、LaTeX 公式与版面阅读顺序的 Markdown 文件，并通过 iOS 18 毛玻璃风格 Web 界面交互。

### Modified Capabilities
- 无；当前 `openspec/specs/` 下无既有能力规格。

## Impact

- 代码：新增 Python ASGI Web 后端（路由、上传校验、任务编排、进度查询）、OCR 适配层（PaddleOCR 3.x 管线封装、HPI/OpenVINO 后端配置）、Markdown 序列化模块、静态前端（HTML/CSS/JS，iOS 18 视觉）。
- 依赖：`paddleocr` 3.x、`paddlepaddle` CPU、Paddle2ONNX 插件、HPI CPU 插件（OpenVINO 运行时）、ASGI 框架与服务器；具体版本在设计阶段以官方文档为准固定，保持最小化。
- 部署：运行于 **Docker 容器（Linux x86-64）** 以保证 OpenVINO HPI 完整支持；容器内服务发布到 Windows 宿主 `127.0.0.1:<port>`，仅本机可访问，不上传图片到外部服务；所有处理离线完成。
- 性能：v3 + OpenVINO 单区域推理较 v2 慢约 2×，整页解析可能数秒至十数秒；需异步处理与进度反馈，设计阶段约束峰值内存并提供模型预热。
- 平台：宿主 Windows 11；运行载体 **Docker(Linux x86-64)**。浏览器在宿主访问容器发布端口。
- 范围边界：本项目**只产出 Markdown**，不包含调用大模型批改；批改为下游独立环节。

## Research Summary for OPSX

**Discovered Constraints**（来源已交叉验证）:
- PaddleOCR 为 Python 库，后端必须为 Python，因此 Web 服务采用 Python ASGI 框架。
- 试卷→Markdown 必须使用 **PP-StructureV3** 文档解析管线（内嵌 PP-OCRv5）；纯 PP-OCRv5 仅输出文本行+坐标，无法产出表格/公式/版面结构。来源：PaddlePaddle 官方说明 PP-StructureV3 支持「试卷」转 Markdown/JSON。
- OpenVINO CPU 集成走 PaddleOCR 3.x **高性能推理（HPI）插件**：先装 Paddle2ONNX 插件，再装 CPU 版 HPI 插件，配置强制 OpenVINO 后端。来源：PaddleOCR/PaddleX HPI 官方文档。
- PP-OCRv5 为 PaddleOCR 3.0 新模型，权重格式由 `.pdmodel` 改为 `inference.json`；走 OpenVINO 需经 Paddle2ONNX 转换。来源：PaddleOCR Discussion #16100。
- PP-OCRv5 支持手写体与简体中文等 5 类文本，契合试卷作答场景。来源：PaddleOCR 3.0 技术报告。
- 用户确认：OCR 管线 = PP-StructureV3 全管线。
- 用户确认：范围 = 仅产出 Markdown，不含大模型批改。
- 用户确认：前端 = 原生 HTML/CSS/JS，iOS 18 毛玻璃风格。
- 用户确认：部署 = 单用户本地工具，无需排队/鉴权。
- 用户确认（plan 阶段）：运行载体 = **Docker 容器（Linux x86-64）**，以保证 OpenVINO HPI 完整支持；从 Windows 宿主浏览器访问发布端口。
- 用户确认（plan 阶段）：OpenVINO 启用方式 = `enable_hpi=True` 安全自动配置（官方文档背书），非严格逐子模型手动配置。

**Dependencies**:
- Web 路由依赖上传校验、任务创建、进度查询与结果下载。
- OCR 适配层依赖 PaddleOCR 3.x 管线、HPI/OpenVINO 后端配置与子模型转换可用性。
- Markdown 序列化依赖 PP-StructureV3 的版面元素、表格结构、公式 LaTeX 与图像区域输出。
- 前端依赖后端的上传、进度、结果三个接口契约。
- 模型初始化依赖首次下载缓存与就绪自检。

**Risks & Mitigations**:
- 性能：v3+OpenVINO 较 v2 慢约 2×（单图 300ms→691ms，整页累积更高）。来源：PaddleOCR Issue #16568。缓解：异步任务 + 进度反馈 + 模型预热 + 轻量子模型（mobile）可选。
- 子模型兼容：PP-StructureV3 含多个子模型（版面/表格/公式），部分新模型 Paddle2ONNX 转换曾失败（如 PP-DocLayoutV2）。来源：Discussion #16100。缓解：采用 HPI 安全自动配置模式，逐子模型择优后端，不可转换者回退 Paddle CPU。
- 首次模型下载体积较大、可能受网络影响。缓解：提供 `init` 预下载与就绪自检，失败给出可操作中文提示。
- 手写/公式识别精度受图片质量影响。缓解：上传前基本质量校验，结果页提供原图对照预览。

**Success Criteria**:
- 通过本机 Web 界面上传一张试卷图片，能得到可预览/下载的 `.md` 文件，内含识别文本、Markdown 表格、LaTeX 公式，且按版面阅读顺序排列。
- OCR 在 CPU 上运行，可转换子模型经 OpenVINO 后端推理（配置可验证，无需 GPU）。
- 解析期间前端显示进度，不阻塞界面。
- 前端界面呈现 iOS 18 毛玻璃特征：高斯模糊、动态渐变、细腻阴影。

**User Confirmations**:
- PP-StructureV3 全管线 / 仅产出 Markdown / 原生 HTML/CSS/JS / 单用户本地工具。
