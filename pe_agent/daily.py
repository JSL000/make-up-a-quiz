"""每日變形題生成器：6 科 × 5 題，附逐步推導與物理意義，並用獨立算式驗算答案。"""
from __future__ import annotations

import json
import math
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import config, llm, mistakes
from .safe_eval import safe_eval

SYSTEM = (
    "你是台灣電機技師高考／專技考試的資深命題老師。題目採台灣慣例（60 Hz、三相 220/380 V、"
    "標示單位 SI）。所有公式一律用純文字或 Unicode（例如 √3、Δ、φ、Ω），不要使用 LaTeX。"
    "只輸出 JSON，不要任何額外說明。"
)

SCHEMA = """輸出一個 JSON 陣列，每題是一個物件，欄位如下：
- topic: 考點（字串）
- difficulty: 1-5 整數
- origin: "variant"（由指定錯題變形）或 "new"（依考點新出）
- question: 題目全文，含完整數值與單位
- steps: 字串陣列，逐步推導，每步寫「公式 → 代入 → 結果」
- answer: 最終答案文字（含單位）
- answer_value: 最終數值（純數字；概念題填 null）
- check_expr: 一行 Python 數學運算式，**獨立重算** answer_value（概念題填 null）。
  只能用四則運算與 sqrt, sin, cos, tan, atan2, radians, degrees, pi, log10, exp, abs 等；
  三角函數的角度要用 radians(...) 轉換；不可用變數、迴圈或其他函式。
- meaning: 物理意義解析（2-4 句，說明這個結果代表什麼、為何合理）
- pitfalls: 常見陷阱（字串陣列，1-3 條）
- shortcut: 速算口訣或心算檢查法（一句話）"""


def taipei_today() -> date:
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def pick_topics(subject: str, n: int, today: date) -> list[str]:
    pool = config.SUBJECTS[subject]
    start = (today.toordinal() * n) % len(pool)
    return [pool[(start + i) % len(pool)] for i in range(min(n, len(pool)))]


def build_prompt(subject: str, topics: list[str], seeds: list[dict], n: int) -> str:
    seed_txt = ""
    if seeds:
        blocks = []
        for i, s in enumerate(seeds, 1):
            blocks.append(
                f"[錯題 {i}] 考點：{s.get('topic','')}｜陷阱：{s.get('trap','')}\n"
                f"原題：{s.get('question','')[:800]}"
            )
        seed_txt = (
            f"\n其中必須有 {len(seeds)} 題是下列錯題的「變形題」：換掉數值、情境或問法，"
            "但保留同一個陷阱與考點，origin 填 \"variant\"。\n" + "\n\n".join(blocks) + "\n"
        )
    new_cnt = n - len(seeds)
    return (
        f"科目：{subject}\n請出 {n} 題計算題（難度 3-5，貼近電機技師考試）。{seed_txt}"
        f"其餘 {new_cnt} 題 origin 填 \"new\"，各自對應不同考點：{'、'.join(topics[:new_cnt]) or '自由選擇'}。\n\n{SCHEMA}"
    )


# ---------- 驗算 ----------
def verify(q: dict) -> str:
    expr, val = q.get("check_expr"), q.get("answer_value")
    if expr is None or val is None:
        return "unchecked"
    try:
        got = safe_eval(str(expr))
        if isinstance(got, complex):
            if abs(got.imag) > 1e-9:
                return "error"
            got = got.real
        got, val = float(got), float(val)
    except Exception:
        return "error"
    return "ok" if math.isclose(got, val, rel_tol=0.01, abs_tol=1e-6) else "mismatch"


def _repair(q: dict) -> dict | None:
    user = (
        "下列題目的 answer_value 與 check_expr 驗算不一致（或運算式無法執行）。"
        "請重新獨立推導，修正錯誤，輸出修正後的『單一題目 JSON 物件』（欄位相同）。\n\n"
        + json.dumps(q, ensure_ascii=False)
    )
    try:
        fixed = llm.complete_json(SYSTEM, user, max_tokens=3000)
        return fixed if isinstance(fixed, dict) else None
    except Exception:
        return None


def generate_subject(subject: str, today: date) -> list[dict]:
    n = config.QUESTIONS_PER_SUBJECT
    seeds = mistakes.pick_seeds(subject, min(config.MISTAKE_VARIANTS, n), today)
    topics = pick_topics(subject, n - len(seeds), today)
    print(f"  呼叫模型生成 {n} 題（錯題變形 {len(seeds)} 題）...", flush=True)
    data = llm.complete_json(
        SYSTEM,
        build_prompt(subject, topics, seeds, n),
        max_tokens=12000,
        retries=2,
        expect_list=True,
    )
    qs = [q for q in data if isinstance(q, dict) and q.get("question")][:n]
    if not qs:
        raise ValueError("模型回傳的陣列中沒有有效題目")
    for idx, q in enumerate(qs, 1):
        q["subject"] = subject
        q["verify"] = verify(q)
        if q["verify"] in ("mismatch", "error"):
            print(f"  第 {idx} 題驗算 {q['verify']}，嘗試修復...", flush=True)
            fixed = _repair(q)
            if fixed and fixed.get("question"):
                fixed.update(subject=subject, verify=verify(fixed))
                q.clear()
                q.update(fixed)
    return qs


# ---------- 輸出 ----------
_VERIFY_LABEL = {
    "ok": "✅ 已用獨立算式驗算",
    "unchecked": "ℹ️ 概念題，未做數值驗算",
    "mismatch": "⚠️ 驗算不一致，答案請自行複核",
    "error": "⚠️ 驗算算式無法執行，答案請自行複核",
}


def render_markdown(day: date, by_subject: dict[str, list[dict]], errors: dict[str, str]) -> str:
    L = [f"# 電機技師每日變形題｜{day.isoformat()}", ""]
    n = 0
    for subj in config.SUBJECTS:
        if subj in errors:
            L += [f"## {subj}", "", f"> 今日生成失敗：{errors[subj]}", ""]
            continue
        if subj not in by_subject:
            continue
        L += [f"## {subj}", ""]
        for i, q in enumerate(by_subject[subj], 1):
            n += 1
            tag = "（錯題變形）" if q.get("origin") == "variant" else ""
            L += [f"### {subj} Q{i}｜{q.get('topic','')} 難度 {q.get('difficulty','?')}/5 {tag}", "",
                  q["question"], "", "**解題步驟**", ""]
            L += [f"{k}. {s}" for k, s in enumerate(q.get("steps", []), 1)]
            L += ["", f"**答案：** {q.get('answer','')}", "",
                  f"**物理意義：** {q.get('meaning','')}", ""]
            if q.get("pitfalls"):
                L += ["**常見陷阱：**"] + [f"- {p}" for p in q["pitfalls"]] + [""]
            if q.get("shortcut"):
                L += [f"**速算口訣：** {q['shortcut']}", ""]
            L += [f"*{_VERIFY_LABEL.get(q.get('verify'), '')}*", "", "---", ""]
    L.insert(2, f"共 {n} 題。答錯的題目請用 `python -m pe_agent mistake add --auto` 存進錯題庫。\n")
    return "\n".join(L)


def render_line_questions(day: date, by_subject: dict[str, list[dict]]) -> str:
    """LINE 只推題目（不含解答），避免訊息過長；完整解答看 Email 或 out/ 檔案。"""
    L = [f"📘 電機技師每日變形題 {day.isoformat()}"]
    for subj, qs in by_subject.items():
        L.append(f"\n【{subj}】")
        for i, q in enumerate(qs, 1):
            L.append(f"Q{i}（{q.get('topic','')}）{q['question']}")
    L.append("\n完整解答已寄到信箱／存於 out/ 資料夾。")
    return "\n".join(L)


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
#```[cite: 2]

#貼上後一樣跑一下 `python -m py_compile pe_agent/daily.py` 確認無誤即可推上 GitHub 執行。
