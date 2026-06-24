# syntax=docker/dockerfile:1
# PP-StructureV3 运行时（CPU + OpenVINO HPI）。
# OpenVINO HPI 需 Linux x86-64；在非 amd64 宿主上构建/运行须指定 --platform=linux/amd64。
FROM --platform=linux/amd64 python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    EXAM_MD_HOST=0.0.0.0 \
    EXAM_MD_PORT=8000 \
    EXAM_MD_WORKDIR=/data/tasks \
    EXAM_MD_MODEL_CACHE=/root/.paddlex

# paddle / opencv 运行所需系统库。apt 走清华镜像源加速（Debian trixie deb822 格式）。
RUN sed -i 's@deb.debian.org@mirrors.tuna.tsinghua.edu.cn@g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1) Paddle CPU 推理引擎（PaddleOCR-VL 需 paddlepaddle 3.2.0+）。
RUN python -m pip install paddlepaddle==3.2.0 \
        -i https://www.paddlepaddle.org.cn/packages/stable/cpu/

# 2) PaddleOCR 锁定 3.3.3（PaddleOCR-VL-0.9B + PP-DocLayoutV2）+ 文档解析扩展。
#    3.4+ 起 VL 升级至 1.5/1.6 并改用 PP-DocLayoutV3，手写答案识别退化，故锁定 3.3.x 末版。
RUN python -m pip install "paddleocr[doc-parser]==3.3.3"

# 3) numpy 锁定 1.26.4：paddleocr 3.3.3 的 VL worker 不兼容 numpy 2.x 的标量转换收紧，
#    否则推理报 "only 0-dimensional arrays can be converted to Python scalars"。
RUN python -m pip install "numpy==1.26.4"

# 4) 应用本体（纯 PyPI 依赖，与 paddle 解耦）。
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install .

# 模型缓存与任务工作区挂载点。
VOLUME ["/root/.paddlex", "/data/tasks"]
EXPOSE 8000

ENTRYPOINT ["exam-md"]
CMD ["serve"]
