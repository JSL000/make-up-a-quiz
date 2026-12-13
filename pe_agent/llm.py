"""Claude API 薄封裝。測試可用 set_backend() 注入假模型。"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from . import config

Backend = Callable[[str, str, int], str]
_backend: Backend | None = None


def set_backend(fn: Backend | None) -> None:
    global _backend
    _backend = fn


def complete(system: str, user: str, max_tokens: int = 8000) -> str:
    if _backend is not None:
        return _backend(system, user, max_tokens)
    import anthropic  # 延後匯入，離線測試不需要安裝

    client = anthropic.Anthropic()  # 讀 ANTHROPIC_API_KEY
    msg = client.messages.create(
        model=config.MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in msg.content if b.type == "text")


def extract_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    spans = []
    for o, c in (("[", "]"), ("{", "}")):
        i, j = t.find(o), t.rfind(c)
        if i != -1 and j > i:
            spans.append((i, j))
    for i, j in sorted(spans):
        try:
            return json.loads(t[i : j + 1])
        except json.JSONDecodeError:
            continue
    raise ValueError("模型回覆不是有效 JSON")


def complete_json(system: str, user: str, max_tokens: int = 8000, retries: int = 1) -> Any:
    last: Exception | None = None
    for _ in range(retries + 1):
        try:
            return extract_json(complete(system, user, max_tokens))
        except ValueError as e:
            last = e
    raise last  # type: ignore[misc]
