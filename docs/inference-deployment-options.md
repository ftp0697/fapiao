# PaddleOCR-VL 推理部署方案对比

> 面向 exam-md 试卷转 Markdown 服务，评估「不局限于 CPU」的可行推理方案。
> 依据：PaddleOCR 官方文档、PaddleOCR-VL 论文（2025-10）、vLLM/SGLang 官方 recipe（来源见文末）。
> 日期：2026-06-24

---

## 1. 现状与痛点

| 项 | 现状 |
|---|---|
| 硬件 | x64 CPU（Docker `--platform=linux/amd64`）|
| 部署形态 | 进程内 `PaddleOCRVL()`，layout + VLM 同进程 |
| 模型 | PaddleOCR-VL-0.9B + PP-DocLayoutV2（锁 paddleocr 3.3.3）|
| 推理后端 | 原生 PaddlePaddle CPU |
| 数据位置 | 全本地（服务绑定 127.0.0.1）|
| 单页速度（实测） | 约数十秒 ~ 1–2 分钟（含 emulated amd64 开销）|

**痛点**：CPU 推理慢、单页延迟高，不适合批量/并发。
**诉求**：在**保留 0.9B 模型手写识别能力**的前提下提速（承接上次手写答案修复）。

---

## 2. 架构关键认知（决定方案空间）

PaddleOCR-VL 推理可分解为 `<版面检测后端> + <VLM 后端>`，其中 VLM（0.9B = NaViT 视觉编码器 + ERNIE-4.5-0.3B）是计算瓶颈。由此衍生两种部署形态：

- **进程内**（现状）：pipeline 在本进程直接跑 layout + VLM。最简单。
- **VLM 服务化**（官方生产推荐）：用 `paddleocr genai_server` 把 VLM 独立成服务，pipeline 经 `vl_rec_backend` + `vl_rec_server_url` 调用。吞吐最高。

> ⚠️ **官方强调**：VLM 服务化 ≠ 完整 pipeline。版面分析(PP-DocLayoutV2)、子图裁剪、阅读顺序合并**始终在 pipeline 端本地执行**；vLLM/SGLang 只承担 VLM 那一段。直接调 vLLM 不等于跑完整 PaddleOCR-VL。

VLM 后端 × 硬件（官方矩阵节选）：

| 推理方式 | NVIDIA GPU | x64 CPU | Apple Silicon | 国产卡 |
|---|:--:|:--:|:--:|:--:|
| PaddlePaddle（layout+VLM 本地）| ✅ | ✅ | ✅ | ✅(多数) |
| PaddlePaddle + vLLM（VLM 服务化）| ✅ | ❌ | ❌ | 部分 |
| PaddlePaddle + SGLang | ✅ | ❌ | ❌ | 🚧 |
| PaddlePaddle + FastDeploy | ✅ | ❌ | ❌ | ✅(MetaX/Iluvatar/昆仑) |

> 关键：vLLM/SGLang/FastDeploy 服务化**仅 GPU/加速卡可用，CPU 不支持**。`genai_server` 支持 `--model_name PaddleOCR-VL-0.9B`，即**我们手写友好的原版模型可直接上 GPU 加速**。

---

## 3. 方案对比

| 维度 | A. CPU 原生（现状） | B. 本地 GPU 进程内 | C. 本地 GPU 服务化 | D. 云 GPU 自管 | E. 云 API / MaaS |
|---|---|---|---|---|---|
| 硬件 | 现有 CPU | 1× NVIDIA GPU（CC≥7.0，含 T4/V100）| GPU CC≥8.0（RTX30/40/50、A10/A100）| 租用 GPU 实例（L4/A10/A100…）| 无（厂商托管）|
| 部署 | 进程内 | 进程内（paddlepaddle-gpu）| genai_server(vLLM/SGLang) + pipeline 双服务 | 同 C，置于云 VM | HTTP 调用 |
| 数据位置 | 全本地 ✅ | 全本地 ✅ | 全本地 ✅ | 出本机→自有云 VM ⚠️ | 出本机→第三方 ❌ |
| 速度 | 慢（数十秒~分钟/页）| 快（秒级/页）| 最快（批处理、高吞吐）| 同 C | 取决于厂商 |
| 成本 | 现有硬件（沉没）| GPU 一次性采购 | 同 B + 略高运维 | 按时计费（持续）| 按调用计费（持续）|
| 运维复杂度 | 最低 | 低 | 中（双服务 + CUDA）| 中高（云 + CUDA）| 最低 |
| 保持 0.9B 手写 | ✅ 已锁 | ✅ 指定 0.9B | ✅ `--model_name PaddleOCR-VL-0.9B` | ✅ 同 C | ⚠️ 取决于厂商模型版本 |
| 隐私（试卷含 PII）| 最优 | 最优 | 最优 | 需自评云合规 | 风险最高 |

> 附：Apple Silicon（MPS / MLX-VLM）为本地附加选项，适合 Mac 开发机，吞吐中等，不在主推之列。

---

## 4. 关键维度解读

**隐私 / 本地性（本项目硬约束）**
项目定位「本地工具」，试卷含学生姓名等 PII（调试中实见「张立锦」）。A/B/C 全程数据不出本机，最契合设计；D 数据进入自有云 VM（需评估合规）；E 把试卷图发给第三方，隐私风险最高——除非明确接受。

**速度 / 吞吐**
CPU（A）是当前瓶颈。GPU（B）单页降到秒级。服务化（C）叠加 vLLM/SGLang 的批处理与异步流水线，吞吐最高——论文称 OmniDocBench 上页吞吐较 MinerU2.5 高 15.8%、显存较 dots.ocr 省约 40%，适合高并发。

**成本**
A 用现有硬件（沉没成本）。B/C 一次性买卡——0.9B 显存需求低，**无需 A100/48GB，入门级 GPU 即可**。D/E 为持续运营成本，量大时累积可观。

**手写能力（承接上次修复）**
锁 0.9B 正是为手写答案识别；论文亦显示 0.9B 手写 SOTA（手写中文编辑距离 0.089/0.034）。迁移到 GPU/服务化务必沿用 0.9B：`genai_server --model_name PaddleOCR-VL-0.9B`，避免 1.5/1.6 的手写退化。

**运维**
A/B 进程内最省心。C 引入「VLM 服务 + pipeline」双容器与 CUDA/驱动依赖。D 再叠加云资源管理。E 最省基础设施但受厂商与网络制约。

---

## 5. 推荐

**主推：方案 C（本地 GPU + VLM 服务化，沿用 0.9B）**——前提是有一张 CC≥8.0 的 NVIDIA GPU。
理由：不破「本地/隐私」硬约束、保留 0.9B 手写能力的同时，吞吐与延迟提升最大，且是 PaddleOCR **官方生产推荐**形态。

**次选 / 渐进：方案 B（本地 GPU 进程内）**——最小改动验证 GPU 收益。代码几乎不动（仍 `PaddleOCRVL()`），先拿到秒级单页，再按并发需要升级到 C。门槛更低（CC≥7.0，连 T4/V100 都行）。

**仅当**无本地 GPU 且能接受持续成本与合规评估：方案 D（云 GPU 自管）。
**不推荐**方案 E（云 API）用于真实试卷——除非明确放弃本地隐私约束。
**维持 A（CPU）** 仅适合低频、单页、无 GPU 的现状场景。

决策路径：
```
有本地 NVIDIA GPU？
  ├─ 有(CC≥7.0) → 先 B 验证收益 → 需并发/批量且 CC≥8.0 → C
  └─ 无 → 频率低？        → 维持 A
           频率高且可上云？→ D（先评估隐私合规）
```

---

## 6. 迁移通用注意事项

- **沿用 0.9B 模型**：GPU/服务化路径用 `--model_name PaddleOCR-VL-0.9B`，保住手写；上线前用 `1.jpg` 回归选择题手写（q1/q3）。
- **numpy 1.26.4 锁**仅对「自管依赖 + paddleocr 3.3.3」路径必要（VL worker 不兼容 numpy 2.x）；用官方镜像则其依赖已自洽，勿照搬该锁。
- **代码适配**：服务化需给 `PaddleOCRVL()` 传 `vl_rec_backend` + `vl_rec_server_url`（`engine.py` 现为无参构造），小改并经 `config` 注入。
- **已知坑**：vLLM 启动 PaddleOCR-VL 有 plugin 加载报错先例（GitHub #16738），严格按官方镜像与版本配置。

---

## 7. 具体实现技术方案

### 7.1 NVIDIA 硬件门槛（官方，权威）

| 后端 | 最低 Compute Capability | 最低 CUDA | 典型显卡 |
|---|:--:|:--:|---|
| 原生 PaddlePaddle（**方案 B**）| **CC ≥ 7.0** | 11.8 | T4/V100 起，RTX20+ |
| vLLM（**方案 C**）| CC ≥ 8.0 | 12.6 | RTX30/40/50、A10、A100 |
| SGLang / FastDeploy | 8.0 ≤ CC < 12.0 | 12.6 | 同上（不含 Blackwell）|

> 方案 B（进程内 GPU）门槛低，连 T4/V100（CC 7.x）都能跑原生 Paddle GPU；只有服务化（C）才要 CC≥8.0。T4/V100 能启 vLLM 但易 timeout/OOM，官方不推荐。

### 7.2 方案 B：本地 GPU 进程内（最小改动，推荐起步）

**目标**：代码几乎不动，把 CPU 镜像换成 GPU，单页降到秒级。

**路径 B1（推荐）：基于官方 GPU 镜像**（依赖已调好，免我们踩的 numpy 坑）
```dockerfile
# Dockerfile.gpu —— 官方 3.3 GPU 镜像已含 paddlepaddle-gpu + paddleocr 3.3(v1/0.9B)
FROM ccr-2vdh3abv-pub.cnc.bj.baidubce.com/paddlepaddle/paddleocr-vl:paddleocr3.3-nvidia-gpu
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install .          # 仅叠加我们的 FastAPI 应用层
ENTRYPOINT ["exam-md"]
CMD ["serve"]
```
（镜像约 8GB；需 NVIDIA 驱动支持 CUDA 12.6+，Docker ≥19.03）

**路径 B2：改造现有 Dockerfile（自管依赖）**
```dockerfile
# 基础镜像换含 CUDA 运行时者（如 nvidia/cuda:12.6.x-runtime-ubuntu22.04 + python）
RUN python -m pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
RUN python -m pip install "paddleocr[doc-parser]==3.3.3"
RUN python -m pip install "numpy==1.26.4"   # 同 CPU 路径：3.3.3 VL worker 不兼容 numpy 2.x
```

**docker-compose.yml：挂 GPU**
```yaml
services:
  exam-md:
    # ... 现有配置不变
    deploy:
      resources:
        reservations:
          devices:
            - { driver: nvidia, count: 1, capabilities: [gpu] }
```
（宿主需装 nvidia-container-toolkit）

**代码（engine.py）**：`PaddleOCRVL()` 在 paddlepaddle-gpu 环境下默认用 GPU；如需显式，传 `device="gpu"`（经 `config` 注入，保持现有依赖倒置）。

**验证**：`1.jpg` 回归 q1/q3 手写 + 测单页耗时（应从分钟级→秒级）。

### 7.3 方案 C：本地 GPU + VLM 服务化（高吞吐，生产）

**架构**：两个服务（官方推荐形态）
```
[exam-md pipeline 服务]  --HTTP-->  [VLM 推理服务 (vLLM)]
  PP-DocLayoutV2(本地) + 裁剪          仅跑 PaddleOCR-VL-0.9B
  + 阅读顺序合并 + 序列化
```

**官方参考实现**：仓库 `deploy/paddleocr_vl_docker/`
- `build_vlm.sh` / `build_pipeline.sh`：构建 VLM 服务镜像 / pipeline 镜像
- `pipeline_config_vllm.yaml`：pipeline 端指向 vLLM 服务的配置（含 `vl_rec_backend` + `vl_rec_server_url` 精确取值，**照搬即可**）
- 更高并发见 `deploy/paddleocr_vl_docker/hps/`（HPS 高性能方案）

**Step 1 · 起 VLM 服务**（坚持 0.9B → 保手写）
```bash
paddleocr genai_server --model_name PaddleOCR-VL-0.9B --backend vllm --host 0.0.0.0 --port 8118
# 镜像：paddlepaddle/paddleocr-genai-vllm-server
```

**Step 2 · pipeline 端指向服务**（改 `engine.py` 的无参构造）
```python
# 参数名为官方确认；具体取值以 pipeline_config_vllm.yaml 为准
pipeline = PaddleOCRVL(
    vl_rec_backend=cfg.vl_rec_backend,       # 如 "vllm-server"
    vl_rec_server_url=cfg.vl_rec_server_url,  # 如 "http://vlm:8118/v1"
)
# layout / 序列化 / 契约逻辑全部不变
```

**Step 3 · docker-compose 双服务**
```yaml
services:
  vlm:
    image: ccr-2vdh3abv-pub.cnc.bj.baidubce.com/paddlepaddle/paddleocr-genai-vllm-server:paddleocr3.3-nvidia-gpu
    command: paddleocr genai_server --model_name PaddleOCR-VL-0.9B --backend vllm --host 0.0.0.0 --port 8118
    deploy: { resources: { reservations: { devices: [{ driver: nvidia, count: 1, capabilities: [gpu] }] } } }
  exam-md:
    build: .                       # 我们的 pipeline 服务（仍跑 layout）
    environment:
      EXAM_MD_VL_BACKEND: "vllm-server"
      EXAM_MD_VL_SERVER_URL: "http://vlm:8118/v1"
    depends_on: [vlm]
    ports: ["127.0.0.1:8000:8000"]
```
> 注意：pipeline 服务自身仍需 paddle + PP-DocLayoutV2（版面在本地跑），不能只留 vLLM。

### 7.4 落地顺序建议
1. 先 **B1**（官方 GPU 镜像 + 装我们的 app）→ 最快拿到 GPU 提速、验证手写不退化。
2. 量/并发上来 → 升 **C**（拆 VLM 服务，照搬官方 `pipeline_config_vllm.yaml`）。
3. 全程用 `1.jpg` 做手写回归门禁（q1/q3 选择题答案）。

---

## 8. 来源

- PaddleOCR 官方文档 · PaddleOCR-VL Usage Tutorial（硬件矩阵、GPU 安装、官方镜像）
  https://paddlepaddle.github.io/PaddleOCR/main/en/version3.x/pipeline_usage/PaddleOCR-VL.html
- PaddleOCR-VL Inference Backends and Acceleration（CC/CUDA 门槛、后端矩阵、deploy 参考）
  https://deepwiki.com/PaddlePaddle/PaddleOCR/2.2.2-paddleocr-vl-inference-backends-and-acceleration
- 官方部署参考目录 `deploy/paddleocr_vl_docker/`（build_vlm.sh / pipeline_config_vllm.yaml / hps）
- vLLM Recipes · PaddleOCR-VL Usage Guide
  https://docs.vllm.ai/projects/recipes/en/latest/PaddlePaddle/PaddleOCR-VL.html
- 论文：*PaddleOCR-VL: Boosting Multilingual Document Parsing via a 0.9B Ultra-Compact VLM* (Cui et al., 2025-10)

> 完整调研记录与 URL 见 `.ccg/tasks/inference-deployment-options/research/grok-findings.md`
