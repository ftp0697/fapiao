"""OpenAI 兼容大模型的流式批改客户端。

经 httpx 异步流式调用 `/chat/completions`，解析 SSE 增量（choices[].delta.content）
并逐块 yield 纯文本。任何网络或上游错误归一为携带中文诊断的 GradingError，
由路由层封装为 SSE error 事件下发，绝不令服务崩溃。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from exam_md.grading.prompt import build_messages

# 大模型 API 请求统一标识。
_USER_AGENT = "claude-cli/2.1.185 (external, cli)"


class GradingError(Exception):
    """批改失败，携带中文诊断消息。"""


def _explain_upstream_error(body: str) -> str:
    """从上游响应体提取可读错误消息（OpenAI 兼容 {"error":{"message"}}）；非 JSON 回退原文。"""
    try:
        err = json.loads(body).get("error")
    except (json.JSONDecodeError, AttributeError):
        return body.strip()[:200]
    if isinstance(err, dict) and err.get("message"):
        return str(err["message"])[:200]
    if isinstance(err, str):
        return err[:200]
    return body.strip()[:200]


async def stream_grade(
    markdown_text: str, *, base_url: str, api_key: str, model: str, timeout: int = 60
) -> AsyncIterator[str]:
    """流式请求大模型批改，逐块产出文本增量。配置经显式参数传入（网页填写或环境变量回退）。"""
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": _USER_AGENT}
    payload = {"model": model, "messages": build_messages(markdown_text), "stream": True}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "ignore")
                    raise GradingError(f"批改服务暂不可用（{resp.status_code}）：{_explain_upstream_error(body)}")
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    delta = (obj.get("choices") or [{}])[0].get("delta", {}).get("content")
                    if delta:
                        yield delta
    except httpx.HTTPError as exc:  # 连接/超时等传输层故障
        raise GradingError(f"批改服务连接失败：{exc}") from exc


async def list_models(*, base_url: str, api_key: str, timeout: int = 60) -> list[str]:
    """拉取 OpenAI 兼容服务的可用模型 id 列表（GET /models）。"""
    url = base_url.rstrip("/") + "/models"
    headers = {"Authorization": f"Bearer {api_key}", "User-Agent": _USER_AGENT}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code >= 400:
                raise GradingError(f"获取模型列表失败（{resp.status_code}）：{_explain_upstream_error(resp.text)}")
            data = resp.json()
    except httpx.HTTPError as exc:
        raise GradingError(f"获取模型列表连接失败：{exc}") from exc
    items = data.get("data") if isinstance(data, dict) else None
    return [m["id"] for m in (items or []) if isinstance(m, dict) and m.get("id")]
