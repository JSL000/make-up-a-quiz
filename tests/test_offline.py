import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pe_agent import config, daily, digest, llm, mistakes, notify  # noqa: E402
from pe_agent.safe_eval import safe_eval  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MISTAKE_DIR", tmp_path / "mistakes")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "out")
    yield
    llm.set_backend(None)


def fake_q(n=5, wrong_at=None):
    qs = []
    for i in range(n):
        # 三相 380V 線電壓、負載每相 10Ω（Y接）→ 線電流 = 380/√3/10
        val = 380 / 3**0.5 / 10
        qs.append({"topic": f"考點{i}", "difficulty": 3, "origin": "new", "question": f"題目{i}",
                   "steps": ["s1", "s2"], "answer": "21.9 A",
                   "answer_value": 99 if i == wrong_at else round(val, 1),
                   "check_expr": "380/sqrt(3)/10", "meaning": "m", "pitfalls": ["p"], "shortcut": "k"})
    return qs


# ---- safe_eval ----
def test_safe_eval_ok():
    assert safe_eval("380/sqrt(3)/10") == pytest.approx(21.939, rel=1e-3)
    assert safe_eval("sin(radians(30))") == pytest.approx(0.5)


@pytest.mark.parametrize("bad", ["__import__('os').system('id')", "().__class__", "open('x')",
                                 "[x for x in range(3)]", "9**9999", "a+1"])
def test_safe_eval_rejects(bad):
    with pytest.raises(Exception):
        safe_eval(bad)


# ---- daily ----
def test_daily_generates_30_and_verifies():
    llm.set_backend(lambda s, u, m: json.dumps(fake_q()))
    today, by, errors, md = daily.run_daily(today=date(2026, 12, 14))
    assert not errors and sum(len(v) for v in by.values()) == 30
    assert all(q["verify"] == "ok" for v in by.values() for q in v)
    assert (config.OUT_DIR / "2026-12-14.md").exists()
    assert "電力系統 Q5" in md


def test_daily_repairs_wrong_answer():
    calls = {"n": 0}

    def backend(s, u, m):
        calls["n"] += 1
        if "不一致" in u:  # 修正呼叫 → 回傳正確的單題
            return json.dumps(fake_q(1)[0])
        return json.dumps(fake_q(wrong_at=2))

    llm.set_backend(backend)
    qs = daily.generate_subject("電路學", date(2026, 12, 14))
    assert [q["verify"] for q in qs] == ["ok"] * 5


def test_one_subject_failure_does_not_break_run():
    def backend(s, u, m):
        if "科目：電機機械" in u:
            return "not json at all"
        return json.dumps(fake_q())

    llm.set_backend(backend)
    _, by, errors, md = daily.run_daily(today=date(2026, 12, 14))
    assert "電機機械" in errors and len(by) == 5 and "今日生成失敗" in md


def test_variants_use_mistake_seeds():
    mistakes.add(subject="電力系統", topic="標么值", tags=["基準轉換"], error_type="公式",
                 trap="換基準忘了平方", question="某變壓器 10MVA 8%…", today=date(2026, 12, 1))
    seen = {}

    def backend(s, u, m):
        seen[u.split("\n")[0]] = u
        return json.dumps(fake_q())

    llm.set_backend(backend)
    daily.generate_subject("電力系統", date(2026, 12, 14))
    assert "換基準忘了平方" in seen["科目：電力系統"] and "變形題" in seen["科目：電力系統"]


# ---- mistakes ----
def _seed():
    mistakes.add(subject="電力系統", topic="標么值基準轉換", tags=["標么值", "基準轉換"], error_type="公式",
                 trap="換基準時阻抗要乘 (舊電壓/新電壓)² × (新MVA/舊MVA)", question="發電機 20MVA 10% 換成 100MVA 基準",
                 solution="Z=10%×5=50%", shortcut="MVA 比往上乘、kV 比平方往下除", today=date(2026, 12, 1))
    mistakes.add(subject="電機機械", topic="感應電動機轉差", tags=["轉差", "同步轉速"], error_type="計算",
                 trap="用錯極數導致同步轉速算錯", question="4極 60Hz 感應電動機轉速 1750rpm", today=date(2026, 12, 2))


def test_add_parse_search_index():
    _seed()
    assert len(mistakes.load_all()) == 2
    assert mistakes.search("基準轉換")[0]["subject"] == "電力系統"
    assert mistakes.search("轉差", subject="電機機械")[0]["topic"] == "感應電動機轉差"
    assert mistakes.search("", error_type="計算")[0]["subject"] == "電機機械"
    assert mistakes.search("完全不存在的詞xyz") == []
    idx = (config.MISTAKE_DIR / "INDEX.md").read_text(encoding="utf-8")
    assert "共 2 題" in idx and "標么值" in idx


def test_analyze_validates_subject():
    llm.set_backend(lambda s, u, m: json.dumps({"subject": "烹飪", "topic": "x", "tags": [], "error_type": "觀念",
                                                 "trap": "t", "shortcut": "s"}))
    with pytest.raises(ValueError):
        mistakes.analyze("q")
    llm.set_backend(lambda s, u, m: "```json\n" + json.dumps({"subject": "電路學", "topic": "戴維寧", "tags": ["a"],
                                                              "error_type": "亂寫", "trap": "t", "shortcut": "s"}) + "\n```")
    info = mistakes.analyze("q")
    assert info["subject"] == "電路學" and info["error_type"] == "觀念"


def test_add_rejects_bad_subject():
    with pytest.raises(ValueError):
        mistakes.add(subject="烹飪", topic="", tags=[], error_type="觀念", trap="", question="q")


# ---- digest ----
def test_digest_local_and_llm():
    assert "空的" in digest.build_digest(use_llm=False)
    _seed()
    txt = digest.build_digest(date(2026, 12, 13), use_llm=False)
    assert "總題數：2" in txt and "標么值" in txt
    llm.set_backend(lambda s, u, m: "### 電力系統\n- 陷阱A")
    path, text = digest.write_digest(date(2026, 12, 13))
    assert "AI 歸納" in text and (config.MISTAKE_DIR / "TRAPS.md").exists() and path.exists()


# ---- notify ----
def test_chunk_text_limits():
    text = ("一行文字" * 50 + "\n") * 100
    chunks = notify.chunk_text(text, 4500)
    assert all(len(c) <= 4500 for c in chunks) and "".join(chunks) == text
    assert all(len(c) <= 4500 for c in notify.chunk_text("x" * 12000, 4500))


def test_push_skips_unconfigured(monkeypatch):
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "MAIL_TO", "LINE_CHANNEL_TOKEN", "LINE_TO"):
        monkeypatch.delenv(k, raising=False)
    assert all("略過" in l for l in notify.push("s", "body"))
