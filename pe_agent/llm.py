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
