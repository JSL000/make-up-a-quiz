from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable

from google import genai
from google.genai import types

from . import config

Backend = Callable[[str, str, int], str]
_backend: Backend | None = None


def set_backend(fn: Backend | None) -> None:
    global _backend
    _backend = fn


def _is_retryable_error(err: Exception) -> bool:
    msg = str(err)
    return any(tok in msg for tok in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500", "INTERNAL"))


def complete(system: str, user: str, max_tokens: int = 8000, retries: int = 3) -> str:
    if _backend is not None:
        return _backend(system, user, max_tokens)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 未設定或為空值")

    client = genai.Client(api_key=api_key)
    models = [config.MODEL]
    fallback = getattr(config, "FALLBACK_MODEL", "").strip()
    if fallback and fallback not in models:
        models.append(fallback)

    last_err: Exception | None = None
    for model_name in models:
        for attempt in range(retries + 1):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=user,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        max_output_tokens=max_tokens,
                    ),
                )
                return resp.text or ""
            except Exception as e:
                last_err = e
                if _is_retryable_error(e) and attempt < retries:
                    time.sleep(2 * (2 ** attempt))
                    continue
                break
    raise last_err  # type: ignore[misc]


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
#```[cite: 1, 2, 4]

### 2. `pe_agent/daily.py` 的 `run_daily()`（加入科目間節流停頓）

#在 `daily.py` 最上方加上 `import time`，並把原本的 `run_daily` 改為如下：

#```python
def run_daily(
    subjects: list[str] | None = None,
    today: date | None = None,
    delay_sec: float = 1.5,
) -> tuple[date, dict, dict, str]:
    today = today or taipei_today()
    by_subject: dict[str, list[dict]] = {}
    errors: dict[str, str] = {}
    target_subjects = subjects or list(config.SUBJECTS)
    for idx, subj in enumerate(target_subjects):
        try:
            by_subject[subj] = generate_subject(subj, today)
        except Exception as e:  # 單科失敗不影響其他科
            errors[subj] = f"{type(e).__name__}: {e}"
        if delay_sec > 0 and idx < len(target_subjects) - 1:
            time.sleep(delay_sec)
    md = render_markdown(today, by_subject, errors)
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    (config.OUT_DIR / f"{today.isoformat()}.md").write_text(md, encoding="utf-8")
    (config.OUT_DIR / f"{today.isoformat()}.json").write_text(
        json.dumps(by_subject, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return today, by_subject, errors, md
#```[cite: 1, 2]

### 3. `pe_agent/config.py`（可選：加一個 `FALLBACK_MODEL`）

#如果你想在主模型連試幾次仍遇到 `503` 時自動改打備用模型，可以在 `MODEL` 下面加一行：

#```python
#FALLBACK_MODEL = os.getenv("PE_FALLBACK_MODEL", "")
#```[cite: 1]

#---

### 驗證方式

#1. 存檔並跑 `python -m py_compile pe_agent/llm.py pe_agent/daily.py pe_agent/config.py` 確認語法無誤[cite: 1, 2, 4]。
#2. 推送到 GitHub 或在本機執行 `python -m pe_agent daily --no-send`，觀察遇到暫時性 503 時是否會自動退避重試並順利產出六科題目[cite: 2, 9]。
