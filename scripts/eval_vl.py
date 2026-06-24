"""PaddleOCR-VL CPU 单页评估：测量构建/推理耗时并导出 Markdown。仅用于评估，不入生产。"""

import time
from pathlib import Path

from paddleocr import PaddleOCRVL

t0 = time.time()
pipeline = PaddleOCRVL()  # 默认 paddle 引擎（CPU）
print(f"[construct] {time.time() - t0:.1f}s", flush=True)

out_dir = Path("/work/vl_out")
out_dir.mkdir(parents=True, exist_ok=True)

t1 = time.time()
output = pipeline.predict("/work/1.jpg")
results = list(output)
print(f"[predict] {time.time() - t1:.1f}s", flush=True)

for res in results:
    res.save_to_markdown(save_path=str(out_dir))
print(f"[saved] {out_dir}", flush=True)
