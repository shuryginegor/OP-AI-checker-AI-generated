#!/usr/bin/env python3
"""
Почтовый сервис отправки одноразовых OTP-кодов по SMTP с безопасным dev-fallback в консоль.
"""

from __future__ import annotations

import asyncio
from email.message import EmailMessage
from email.utils import parseaddr
import html
import os
import smtplib
from typing import Any, Dict, Optional


def _send_smtp_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    secure: bool,
    from_addr: str,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(text_body, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    envelope_from = parseaddr(from_addr)[1] or user

    if secure:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(user, password)
            server.send_message(msg, from_addr=envelope_from, to_addrs=[to_email])
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            try:
                server.starttls()
                server.ehlo()
            except Exception:
                pass
            server.login(user, password)
            server.send_message(msg, from_addr=envelope_from, to_addrs=[to_email])


async def send_otp_email(
    to_email: str,
    code: str,
    purpose: str = "login",
    action_details: Optional[str] = None,
) -> Dict[str, Any]:
    host = (os.getenv("SMTP_HOST") or "").strip()
    port = int(os.getenv("SMTP_PORT") or "465")
    user = (os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("SMTP_PASS") or "").strip()
    secure = (os.getenv("SMTP_SECURE") or "true").strip().lower() != "false"
    from_addr = (os.getenv("SMTP_FROM") or "").strip() or user or '"Олимпиадные Практики" <auth@olympiadpractices.ru>'

    is_login = purpose == "login"
    is_criteria = purpose == "criteria_save"

    if is_login:
        subject = "Код авторизации в личный кабинет «Олимпиадные Практики»"
        title = "Вход в личный кабинет куратора"
        subtitle = "Вы запросили одноразовый код для входа в единый портал контроля качества занятий."
    elif is_criteria:
        subject = "Код подтверждения изменения критериев оценки «Олимпиадные Практики»"
        title = "2FA-подтверждение изменения критериев оценки"
        subtitle = f"Вы запросили подтверждение операции: {action_details or 'Обновление критериев методической оценки занятий'}."
    else:
        subject = "Код подтверждения изменения промпта ИИ «Олимпиадные Практики»"
        title = "2FA-подтверждение изменения правил проверки"
        subtitle = f"Вы запросили подтверждение операции: {action_details or 'Сохранение инструкции проверки нейросети GigaChat'}."

    safe_subtitle = html.escape(subtitle)
    safe_code = html.escape(code)
    html_body = f"""<!DOCTYPE html>
<html lang="ru">
<head><meta charset="UTF-8"></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#0F172A;margin:0;padding:24px;color:#F8FAFC;">
  <div style="max-width:540px;margin:0 auto;background:#1E293B;border:1px solid #334155;border-radius:16px;overflow:hidden;">
    <div style="padding:24px;border-bottom:1px solid #334155;text-align:center;">
      <div style="font-size:15px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;">Олимпиадные<span style="color:#FF5252;">Практики</span></div>
    </div>
    <div style="padding:28px 24px;text-align:center;">
      <div style="font-size:20px;font-weight:700;margin-bottom:10px;">{html.escape(title)}</div>
      <div style="font-size:13px;color:#CBD5E1;line-height:1.6;margin-bottom:22px;">{safe_subtitle}</div>
      <div style="display:inline-block;background:#0F172A;border:1px solid #FF5252;border-radius:12px;padding:14px 24px;letter-spacing:8px;font-family:monospace;font-size:30px;font-weight:800;color:#FFFFFF;">{safe_code}</div>
      <div style="font-size:12px;color:#F59E0B;margin-top:16px;font-weight:600;">Код действителен в течение 5 минут</div>
    </div>
  </div>
</body>
</html>"""

    text_body = (
        f"{title}\n\n"
        f"{subtitle}\n\n"
        f"Ваш одноразовый код: {code}\n"
        f"Срок действия: 5 минут.\n"
    )

    if host and user and password:
        try:
            await asyncio.to_thread(
                _send_smtp_sync,
                host,
                port,
                user,
                password,
                secure,
                from_addr,
                to_email,
                subject,
                text_body,
                html_body,
            )
            print(f"[EMAIL SMTP] ✅ Письмо доставлено на {to_email} от {from_addr}", flush=True)
            return {
                "sent": True,
                "message": f"Письмо с кодом отправлено на адрес {to_email}. Проверьте входящие или папку Спам.",
                "devMode": False,
                "from": from_addr,
            }
        except Exception as exc:
            print(f"[EMAIL SMTP] ❌ Ошибка SMTP ({exc}). Выполнен fallback в консоль.", flush=True)

    print(
        f"\n[EMAIL OTP] Получатель: {to_email} | Отправитель: {from_addr} | Код: >>> {code} <<< (5 мин)\n",
        flush=True,
    )
    return {
        "sent": False,
        "message": f"Код подтверждения сгенерирован для {to_email}.",
        "devMode": True,
        "from": from_addr,
    }
