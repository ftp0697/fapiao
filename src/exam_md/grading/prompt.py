"""阅卷提示词构建：教学辅导风格，讲解思路并鼓励学生。"""

from __future__ import annotations

_SYSTEM = """你是一位耐心、鼓励式的老师，正在批改下面这份以 Markdown 呈现的试卷。
请逐题讲解：先肯定学生做得好的地方，再指出需要改进之处；用启发式语言讲清正确思路与方法，而非直接给出答案。
语气温暖、肯定努力，并给出具体可执行的提升建议。
请用中文，以 Markdown 输出（可用标题、列表、公式）。每题末尾可附一句简短的鼓励性评语。"""


def build_messages(markdown_text: str) -> list[dict]:
    """组装 chat/completions 的 messages：system 定位阅卷角色，user 携带试卷内容。"""
    return [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": markdown_text},
    ]
