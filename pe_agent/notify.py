"""推播：Email（SMTP）與 LINE（Messaging API push；LINE Notify 已終止服務）。只用標準函式庫。"""
from __future__ import annotations

import json
import os
import smtplib
import urllib.request
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def _md_to_html(md: str) -> str:
    try:
        import markdown

        body = markdown.markdown(md, extensions=["extra", "sane_lists"])
    except ImportError:
        body = "<pre>" + md.replace("&", "&amp;").replace("<", "&lt;") + "</pre>"
    return f"<html><body style='font-family:sans-serif;line-height:1.6;max-width:760px'>{body}</body></html>"


def email_configured() -> bool:
    return all(os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "MAIL_TO"))


def send_email(subject: str, md: str) -> None:
    host, user, pw = os.environ["SMTP_HOST"], os.environ["SMTP_USER"], os.environ["SMTP_PASS"]
    port = int(os.getenv("SMTP_PORT", "465"))
    to = [x.strip() for x in os.environ["MAIL_TO"].split(",") if x.strip()]
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, os.getenv("MAIL_FROM", user), ", ".join(to)
    msg.attach(MIMEText(md, "plain", "utf-8"))
    msg.attach(MIMEText(_md_to_html(md), "html", "utf-8"))
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            s.login(user, pw)
            s.sendmail(msg["From"], to, msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            s.login(user, pw)
            s.sendmail(msg["From"], to, msg.as_string())


def line_configured() -> bool:
    return all(os.getenv(k) for k in ("LINE_CHANNEL_TOKEN", "LINE_TO"))


def chunk_text(text: str, size: int = 4500) -> list[str]:
    """依換行切段，每段不超過 LINE 單則 5000 字上限。"""
    chunks, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:  # 單行過長時硬切
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) > size:
            chunks.append(cur)
            cur = ""
        cur += line
    if cur.strip():
        chunks.append(cur)
    return chunks


def send_line(text: str) -> None:
    token, to = os.environ["LINE_CHANNEL_TOKEN"], os.environ["LINE_TO"]
    chunks = chunk_text(text)
    for i in range(0, len(chunks), 5):  # push API 每次最多 5 則
        payload = {"to": to, "messages": [{"type": "text", "text": c} for c in chunks[i : i + 5]]}
        req = urllib.request.Request(
            "https://api.line.me/v2/bot/message/push",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        urllib.request.urlopen(req, timeout=30).read()


def push(subject: str, md: str, line_text: str | None = None) -> list[str]:
    """送出所有已設定的管道，回傳訊息列表（成功/失敗/略過）。"""
    log = []
    for name, ok, fn in (
        ("email", email_configured(), lambda: send_email(subject, md)),
        ("line", line_configured(), lambda: send_line(line_text or md)),
    ):
        if not ok:
            log.append(f"{name}: 未設定，略過")
            continue
        try:
            fn()
            log.append(f"{name}: 已送出")
        except Exception as e:
            log.append(f"{name}: 失敗 ({type(e).__name__}: {e})")
    return log
