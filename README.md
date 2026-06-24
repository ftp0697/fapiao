# 试卷图片转 Markdown（exam-md）

单用户本地工具：上传试卷图片，经 PaddleOCR 3.x 的 **PP-StructureV3**（内嵌 PP-OCRv5）在
**CPU + OpenVINO（HPI 安全自动配置）** 下解析，输出含版面阅读顺序、Markdown 表格与 LaTeX 公式的
`.md` 文件，供下游大模型批改。前端为原生 HTML/CSS/JS 的 iOS 18 毛玻璃单页界面。

> **范围**：本工具**只产出 Markdown**，不含大模型批改、用户体系、多并发队列、批量目录或 PDF 输入。

## 运行环境

OpenVINO HPI 需 **Linux x86-64**，故运行于 Docker 容器；端口仅发布到宿主回环 `127.0.0.1`，离线处理、无需鉴权。
宿主为 Windows 11，浏览器访问容器发布端口。

## 构建与运行

```bash
# 1) 构建镜像
docker compose build

# 2) 预热模型：下载子模型并构建 HPI 引擎（首次数分钟，缓存于命名卷 paddlex-cache）
docker compose run --rm exam-md init

# 3) 启动服务
docker compose up
```

启动后在宿主浏览器访问 **http://127.0.0.1:8000/**，上传 `.jpg/.jpeg/.png` 试卷图片，
查看进度并预览/下载结果 `.md`。

可用 `EXAM_MD_PORT` / `EXAM_MD_MAX_UPLOAD_MB` 环境变量覆盖端口与上传上限。

## 验证 OpenVINO 后端

`exam-md init` 完成后会打印各子模型实际后端：可转换子模型经 OpenVINO，不可转换者安全回退
Paddle CPU；后端报告同时写入解析结果 `meta.backend`，可在容器内运行期核对（design.md / VERSIONS.md）。

## 本地开发与测试（无需 paddle）

应用层与 OCR 运行时解耦，重型 paddle 导入均延迟到推理时，故可在无 paddle 的开发机运行全部单元/属性测试：

```bash
pip install -e ".[dev]"
pytest                 # 脚手架 / 适配器 / 序列化 / API / 10 条 PBT 不变量
bash scripts/vendor.sh # 重新本地化前端依赖（markdown-it / KaTeX / DOMPurify，无 CDN）
```

依赖版本矩阵见 [VERSIONS.md](VERSIONS.md)。

## API 概览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/ready` | 就绪自检 |
| POST | `/api/tasks` | 上传图片创建任务（处理中再传返回 409） |
| GET | `/api/tasks/{id}` | 任务状态与进度 |
| GET | `/api/tasks/{id}/result` | 结果 JSON（markdown + assets + meta） |
| GET | `/api/tasks/{id}/download` | 下载 `.md`（附件） |
| GET | `/api/tasks/{id}/assets/{relpath}` | 结果引用的图像资产（路径净化） |
