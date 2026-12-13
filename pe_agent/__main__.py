"""命令列入口：python -m pe_agent {daily,mistake,digest}"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import config, daily, digest, mistakes, notify


def _read(arg_text: str | None, arg_file: str | None) -> str:
    if arg_file:
        return Path(arg_file).read_text(encoding="utf-8")
    return arg_text or ""


def cmd_daily(a) -> int:
    today, by_subject, errors, md = daily.run_daily(a.subjects or None)
    print(f"已輸出 {config.OUT_DIR / (today.isoformat() + '.md')}")
    for s, e in errors.items():
        print(f"[警告] {s} 生成失敗：{e}", file=sys.stderr)
    if not by_subject:
        return 1
    if not a.no_send:
        for line in notify.push(f"電機技師每日變形題 {today.isoformat()}", md,
                                daily.render_line_questions(today, by_subject)):
            print(line)
    return 0


def cmd_add(a) -> int:
    q = _read(a.question, a.question_file)
    if not q.strip():
        print("需要題目：--question 或 --question-file", file=sys.stderr)
        return 2
    attempt, solution = _read(a.attempt, a.attempt_file), _read(a.solution, a.solution_file)
    if a.auto:
        info = mistakes.analyze(q, attempt, solution)
        solution = solution or info.get("solution", "")
    else:
        missing = [k for k in ("subject", "topic", "trap") if not getattr(a, k)]
        if missing:
            print(f"手動模式需要 {'、'.join('--' + m for m in missing)}（或改用 --auto）", file=sys.stderr)
            return 2
        info = {"subject": a.subject, "topic": a.topic, "tags": [t for t in (a.tags or "").split(",") if t],
                "error_type": a.error_type or "觀念", "trap": a.trap, "shortcut": a.shortcut or ""}
    p = mistakes.add(subject=info["subject"], topic=info.get("topic", ""), tags=info.get("tags", []),
                     error_type=info.get("error_type", "觀念"), trap=info.get("trap", ""),
                     question=q, attempt=attempt, solution=solution, shortcut=info.get("shortcut", ""))
    print(f"已存入 {p}\n科目：{info['subject']}｜考點：{info.get('topic')}｜標籤：{info.get('tags')}"
          f"｜類型：{info.get('error_type')}\n陷阱：{info.get('trap')}\n口訣：{info.get('shortcut')}")
    return 0


def cmd_search(a) -> int:
    hits = mistakes.search(a.query or "", subject=a.subject, tag=a.tag, error_type=a.error_type, limit=a.limit)
    if not hits:
        print("沒有符合的錯題。")
        return 0
    for h in hits:
        print(f"- [{h.get('date')}] {h.get('subject')}／{h.get('topic')}  標籤：{'、'.join(h['tags'])}"
              f"  ({h.get('error_type')})\n    陷阱：{h.get('trap')}\n    檔案：{h['path']}")
    return 0


def cmd_digest(a) -> int:
    path, text = digest.write_digest(use_llm=not a.no_llm)
    print(f"已輸出 {path}（並更新 mistakes/TRAPS.md）")
    if a.send:
        for line in notify.push("電機技師錯題彙整：高頻陷阱與速算口訣", text):
            print(line)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pe_agent", description="電機技師錯題與計算拆解 Agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("daily", help="生成今日 6 科變形題並推播")
    d.add_argument("--subjects", nargs="*", choices=list(config.SUBJECTS), help="只出指定科目")
    d.add_argument("--no-send", action="store_true", help="只存檔，不推播")
    d.set_defaults(fn=cmd_daily)

    m = sub.add_parser("mistake", help="錯題庫").add_subparsers(dest="mcmd", required=True)
    ad = m.add_parser("add", help="新增錯題（--auto 由 AI 分類）")
    ad.add_argument("--auto", action="store_true")
    for k in ("question", "attempt", "solution"):
        ad.add_argument(f"--{k}")
        ad.add_argument(f"--{k}-file")
    ad.add_argument("--subject", choices=list(config.SUBJECTS))
    ad.add_argument("--topic"); ad.add_argument("--tags", help="逗號分隔")
    ad.add_argument("--error-type", choices=config.ERROR_TYPES)
    ad.add_argument("--trap"); ad.add_argument("--shortcut")
    ad.set_defaults(fn=cmd_add)
    se = m.add_parser("search", help="檢索錯題")
    se.add_argument("query", nargs="?")
    se.add_argument("--subject", choices=list(config.SUBJECTS)); se.add_argument("--tag")
    se.add_argument("--error-type", choices=config.ERROR_TYPES); se.add_argument("--limit", type=int, default=10)
    se.set_defaults(fn=cmd_search)
    ix = m.add_parser("index", help="重建 mistakes/INDEX.md")
    ix.set_defaults(fn=lambda a: print(f"已更新 {mistakes.rebuild_index()}") or 0)

    g = sub.add_parser("digest", help="彙整高頻出題陷阱與速算口訣")
    g.add_argument("--no-llm", action="store_true", help="只做本地統計")
    g.add_argument("--send", action="store_true", help="彙整後推播")
    g.set_defaults(fn=cmd_digest)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
