"""Send and consume short-lived email ownership codes via a configured SMTP service."""
import asyncio
import hashlib
import hmac
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.request_limits import mail_limit
from app.models import EmailRegistrationCode


def configured():
    return bool(settings.SMTP_HOST and settings.SMTP_FROM and settings.SMTP_SECURITY in {'ssl', 'starttls'}
                and (not settings.SMTP_USERNAME or settings.SMTP_PASSWORD))


def digest(email, code):
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f'register:{email}:{code}'.encode(), hashlib.sha256).hexdigest()


def deliver(email, code):
    message = EmailMessage()
    message['From'] = settings.SMTP_FROM
    message['To'] = email
    message['Subject'] = '渔迹录注册验证码'
    message.set_content(f'你的渔迹录注册验证码为 {code}，10 分钟内有效。请勿向他人透露验证码。')
    context = ssl.create_default_context()
    if settings.SMTP_SECURITY == 'ssl':
        connection = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=8, context=context)
    else:
        connection = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=8)
    with connection as smtp:
        if settings.SMTP_SECURITY == 'starttls':
            smtp.starttls(context=context)
        if settings.SMTP_USERNAME:
            smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        smtp.send_message(message)


async def send_code(session, email):
    now = datetime.utcnow()
    recent = await session.scalar(select(func.count()).select_from(EmailRegistrationCode).where(EmailRegistrationCode.sent_at >= now - timedelta(minutes=1)))
    if recent >= 10:
        raise HTTPException(429, "验证码发送繁忙，请稍后再试")
    await session.execute(delete(EmailRegistrationCode).where(EmailRegistrationCode.expires_at < now - timedelta(days=1)))
    row = await session.get(EmailRegistrationCode, email, with_for_update=True)
    if row and now - row.sent_at < timedelta(seconds=60):
        raise HTTPException(429, '请至少间隔 60 秒再发送验证码')
    mail_limit(email)
    if row is None:
        row = EmailRegistrationCode(email=email)
        session.add(row)
    code = f'{secrets.randbelow(1_000_000):06d}'
    row.digest = digest(email, code)
    row.sent_at = now
    row.expires_at = now + timedelta(minutes=10)
    row.attempts = 0
    try:
        await session.flush()
        await asyncio.to_thread(deliver, email, code)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(429, '验证码发送过于频繁') from None
    except (OSError, smtplib.SMTPException, ValueError):
        await session.rollback()
        raise HTTPException(503, '邮箱验证码发送失败，请稍后重试或联系站点管理员。') from None


async def consume_code(session, email, code):
    row = await session.get(EmailRegistrationCode, email, with_for_update=True)
    if not row or row.expires_at <= datetime.utcnow() or row.attempts >= 5:
        raise HTTPException(422, '验证码不存在、已过期或尝试次数过多，请重新获取')
    if not hmac.compare_digest(row.digest, digest(email, code)):
        row.attempts += 1
        await session.commit()
        raise HTTPException(422, '邮箱验证码不正确')
    await session.delete(row)
