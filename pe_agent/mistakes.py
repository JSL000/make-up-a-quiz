"""錯題庫：Markdown 檔案 + 前置欄位。新增（可 AI 自動分類）、檢索、索引、挑選變形題種子。"""
from __future__ import annotations

import hashlib
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path

from . import config, llm

SECTION_KEYS = {"題目": "question", "我的作法": "attempt", "正解": "solution"}


# ---------- 讀寫 ----------
def _parse_list(v: str) -> list[str]:
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    return [x.strip() for x in re.split(r"[,，、]", v) if x.strip()]


def parse(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.S)
    if not m:
        raise ValueError(f"{path} 缺少前置欄位")
    meta: dict = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    meta["tags"] = _parse_list(meta.get("tags", ""))
    body = m.group(2)
    parts = re.split(r"^## (.+)$", body, flags=re.M)
    for i in range(1, len(parts) - 1, 2):
        key = SECTION_KEYS.get(parts[i].strip())
        if key:
            meta[key] = parts[i + 1].strip()
    meta["path"] = path
    return meta


def _one_line(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def add(*, subject: str, topic: str, tags: list[str], error_type: str, trap: str,
        question: str, attempt: str = "", solution: str = "", shortcut: str = "",
        today: date | None = None) -> Path:
    if subject not in config.SUBJECTS:
        raise ValueError(f"科目必須是：{'、'.join(config.SUBJECTS)}")
    today = today or date.today()
    uid = today.strftime("%Y%m%d") + "-" + hashlib.sha1(question.encode()).hexdigest()[:4]
    d = config.MISTAKE_DIR / subject
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{uid}.md"
    path.write_text(
        "---\n"
        f"id: {uid}\ndate: {today.isoformat()}\nsubject: {subject}\ntopic: {_one_line(topic)}\n"
        f"tags: [{', '.join(_one_line(t) for t in tags)}]\nerror_type: {error_type}\n"
        f"trap: {_one_line(trap)}\nshortcut: {_one_line(shortcut)}\n---\n\n"
        f"## 題目\n{question.strip()}\n\n## 我的作法\n{attempt.strip() or '（未填）'}\n\n"
        f"## 正解\n{solution.strip() or '（未填）'}\n",
        encoding="utf-8",
    )
    rebuild_index()
    return path


def load_all() -> list[dict]:
    if not config.MISTAKE_DIR.exists():
        return []
    items = []
    for p in sorted(config.MISTAKE_DIR.glob("*/*.md")):
        try:
            items.append(parse(p))
        except ValueError:
            continue
    return items


# ---------- AI 自動分類 ----------
_ANALYZE_SYS = (
    "你是台灣電機技師考試的資深教師，負責把學生的錯題分類並指出陷阱。"
    "只輸出 JSON，不要多餘文字。"
)


def analyze(question: str, attempt: str = "", solution: str = "") -> dict:
    user = f"""請分析下列錯題。科目必須從這份清單選一個：{'、'.join(config.SUBJECTS)}。
error_type 必須是：{'、'.join(config.ERROR_TYPES)} 其中之一。

輸出 JSON 物件，欄位：
subject, topic（具體考點）, tags（2-5 個短標籤，如「標么值」「基準轉換」「√3」）,
error_type, trap（這題的出題陷阱，一句話）, shortcut（速算口訣或檢查法，一句話）,
solution（若下方未提供正解，請寫出完整逐步正解；公式用純文字，不用 LaTeX）

【題目】
{question}

【我的作法】
{attempt or '（未提供）'}

【正解】
{solution or '（未提供，請你補上）'}"""
    data = llm.complete_json(_ANALYZE_SYS, user, max_tokens=3000)
    if data.get("subject") not in config.SUBJECTS:
        raise ValueError(f"模型回傳了未知科目：{data.get('subject')}")
    if data.get("error_type") not in config.ERROR_TYPES:
        data["error_type"] = "觀念"
    data["tags"] = [str(t) for t in data.get("tags", [])][:5]
    return data


# ---------- 檢索 ----------
def _terms(q: str) -> list[str]:
    out: list[str] = []
    for w in q.lower().split():
        out.append(w)
        if re.search(r"[一-鿿]", w) and len(w) > 2:
            out += [w[i : i + 2] for i in range(len(w) - 1)]
    return list(dict.fromkeys(out))


def search(query: str = "", *, subject: str | None = None, tag: str | None = None,
           error_type: str | None = None, limit: int = 10) -> list[dict]:
    terms = _terms(query)
    hits = []
    for it in load_all():
        if subject and it.get("subject") != subject:
            continue
        if tag and tag not in it["tags"]:
            continue
        if error_type and it.get("error_type") != error_type:
            continue
        if not terms:
            hits.append((0, it))
            continue
        strong = " ".join([it.get("topic", ""), " ".join(it["tags"]), it.get("trap", ""), it.get("shortcut", "")]).lower()
        weak = " ".join(it.get(k, "") for k in ("question", "attempt", "solution")).lower()
        score = sum(3 for t in terms if t in strong) + sum(1 for t in terms if t in weak)
        if score:
            hits.append((score, it))
    hits.sort(key=lambda x: (-x[0], x[1].get("date", "")), reverse=False)
    return [it for _, it in hits[:limit]]


# ---------- 索引 ----------
def rebuild_index() -> Path:
    items = load_all()
    lines = ["# 錯題庫索引", "", f"共 {len(items)} 題。由程式自動產生，請勿手改。", ""]
    for subj in config.SUBJECTS:
        sub = [i for i in items if i.get("subject") == subj]
        if not sub:
            continue
        lines += [f"## {subj}（{len(sub)}）", "", "| 日期 | 考點 | 標籤 | 錯誤類型 | 陷阱 |", "|---|---|---|---|---|"]
        for i in sorted(sub, key=lambda x: x.get("date", ""), reverse=True):
            rel = i["path"].relative_to(config.MISTAKE_DIR).as_posix()
            lines.append(
                f"| [{i.get('date','')}]({rel}) | {i.get('topic','')} | {'、'.join(i['tags'])} | "
                f"{i.get('error_type','')} | {i.get('trap','').replace('|','/')} |"
            )
        lines.append("")
    config.MISTAKE_DIR.mkdir(parents=True, exist_ok=True)
    p = config.MISTAKE_DIR / "INDEX.md"
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


# ---------- 給每日出題用：挑錯題當變形種子 ----------
def pick_seeds(subject: str, k: int, today: date) -> list[dict]:
    """優先挑「標籤重複出現」的錯題（弱點），同分以日期亂數打散，同一天結果固定。"""
    items = [i for i in load_all() if i.get("subject") == subject]
    if not items or k <= 0:
        return []
    tag_freq = Counter(t for i in items for t in i["tags"])
    scored = [(sum(tag_freq[t] for t in i["tags"]), i) for i in items]
    scored.sort(key=lambda x: -x[0])
    pool = [i for _, i in scored[: max(k * 2, k)]]
    rng = random.Random(f"{subject}-{today.isoformat()}")
    rng.shuffle(pool)
    return pool[:k]
