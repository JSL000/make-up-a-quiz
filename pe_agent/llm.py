from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from google import genai
from google.genai import types

from . import config

Backend = Callable[[str, str, int], str]
_backend: Backend | None = None


def set_backend(fn: Backend | None) -> None:
    global _backend
    _backend = fn


def complete(system: str, user: str, max_tokens: int = 8000) -> str:
    if _backend is not None:
        return _backend(system, user, max_tokens)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 未設定或為空值")

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=config.MODEL,
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
        ),
    )
    return resp.text or ""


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
#```[cite: 2, 4]

### 驗證步驟

#* 存檔並推上 GitHub 後，重新執行 `python -m pe_agent daily`（或先用 `python -m pe_agent daily --no-send` 測試）[cite: 9]。
#* 確認 `AttributeError: module 'pe_agent.llm' has no attribute 'complete_json'` 消失，且六個科目能正常產出題目與解答[cite: 2, 9]。

#<FollowUp label="Want me to check if digest.py or mistakes.py also hit any Gemini output quirks?" query="幫我檢查 digest.py 與 mistakes.py 搭配 Gemini 輸出時有沒有潛在問題"/>

#<ElicitationsGroup message="補上 complete_json 後，如果還想繼續調整：">
#  <Elicitation label="檢查 digest.py 與 mistakes.py" query="幫我檢查 digest.py 與 mistakes.py 搭配 Gemini 輸出時有沒有潛在問題"/>
#  <Elicitation label="強化 JSON 解析容錯" query="如果 Gemini 在 JSON 陣列外面多包一層物件或說明文字，怎麼讓 extract_json 更穩？"/>
#</ElicitationsGroup>
