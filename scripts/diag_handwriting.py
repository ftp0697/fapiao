"""诊断：PaddleOCR-VL 当前版本对手写内容的处理。

输出 ① markdown_texts 全文；② 版面检测所有区块的类别标签计数；
③ 若 JSON 暴露每区块识别文本，列出各类别样例，判定手写是「未检测」还是「检测后丢弃」。
"""
from __future__ import annotations

import collections
import json
import sys

from paddleocr import PaddleOCRVL


def main(img: str) -> None:
    pipe = PaddleOCRVL()
    results = list(pipe.predict(img))
    for i, res in enumerate(results):
        md = res.markdown
        print(f"===== result[{i}] markdown_texts =====")
        print(md.get("markdown_texts", ""))
        print(f"===== result[{i}] markdown_texts length = {len(md.get('markdown_texts', ''))} =====")

        data = getattr(res, "json", None)
        if not isinstance(data, dict):
            print("[no res.json dict]")
            continue
        # 递归找出 layout 区块标签
        labels = collections.Counter()

        def walk(obj):
            if isinstance(obj, dict):
                lab = obj.get("label") or obj.get("cls_label") or obj.get("category")
                if isinstance(lab, str):
                    labels[lab] += 1
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)

        walk(data)
        print(f"===== result[{i}] layout label counts =====")
        for lab, n in labels.most_common():
            print(f"  {lab}: {n}")
        # 顶层键，便于定位结构
        print(f"===== result[{i}] top-level json keys =====")
        print(list(data.keys()))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/1.jpg")
