"""錯題彙整：本地統計（精確）+ AI 歸納「高頻出題陷阱」與「速算口訣」。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date

from . import config, llm, mistakes

SYSTEM = "你是台灣電機技師考試的資深教師，擅長從學生錯題歸納出題陷阱。只根據提供的資料，不要編造。"


def stats_markdown(items: list[dict]) -> str:
    by_subj = Counter(i.get("subject") for i in items)
    by_err = Counter(i.get("error_type") for i in items)
    tags = Counter(t for i in items for t in i["tags"])
    topics = Counter((i.get("subject"), i.get("topic")) for i in items)
    L = ["## 統計（程式計算）", "", f"- 總題數：{len(items)}",
         "- 各科：" + "、".join(f"{k} {v}" for k, v in by_subj.most_common()),
         "- 錯誤類型：" + "、".join(f"{k} {v}" for k, v in by_err.most_common()), "",
         "**最常出錯的標籤**", ""]
    L += [f"- {t}：{c} 次" for t, c in tags.most_common(10)]
    L += ["", "**最常出錯的考點**", ""]
    L += [f"- {s}／{t}：{c} 次" for (s, t), c in topics.most_common(8)]
    return "\n".join(L)


def build_digest(today: date | None = None, use_llm: bool = True) -> str:
    today = today or date.today()
    items = mistakes.load_all()
    if not items:
        return "# 錯題彙整\n\n錯題庫還是空的。先用 `python -m pe_agent mistake add --auto` 新增幾題。\n"
    head = f"# 高頻出題陷阱與速算口訣｜{today.isoformat()}\n\n"
    out = head + stats_markdown(items) + "\n\n"
    if use_llm:
        compact = [
            {"subject": i.get("subject"), "topic": i.get("topic"), "tags": i["tags"],
             "error_type": i.get("error_type"), "trap": i.get("trap"), "shortcut": i.get("shortcut")}
            for i in items
        ][-200:]
        user = (
            "以下是學生的錯題摘要（JSON）。請用繁體中文、Markdown 輸出：\n"
            "1. 依科目分段；每科歸納 1-4 個「高頻出題陷阱」，每個含：陷阱名稱、判別訊號（題目出現什麼字眼/條件要警覺）、"
            "正確做法、對應的速算口訣或檢查法、出現次數（依資料計）。\n"
            "2. 最後給「本週複習順序」3-5 點。\n"
            "公式用純文字，不要 LaTeX；只根據資料歸納，資料不足就說資料不足。\n\n"
            + json.dumps(compact, ensure_ascii=False)
        )
        out += "## AI 歸納\n\n" + llm.complete(SYSTEM, user, max_tokens=5000).strip() + "\n"
    return out


def write_digest(today: date | None = None, use_llm: bool = True):
    today = today or date.today()
    text = build_digest(today, use_llm)
    d = config.MISTAKE_DIR / "_digest"
    d.mkdir(parents=True, exist_ok=True)
    dated = d / f"{today.isoformat()}.md"
    dated.write_text(text, encoding="utf-8")
    (config.MISTAKE_DIR / "TRAPS.md").write_text(text, encoding="utf-8")  # 永遠指向最新版
    return dated, text
