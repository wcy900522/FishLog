"""Acceptance checks against the isolated old-server review instance.

Creates and removes only uniquely named temporary accounts and posts. SMTP is
not contacted: a short-lived code is seeded to exercise the registration path.
"""
import asyncio
import os
from datetime import datetime, timedelta
from uuid import uuid4
from pathlib import Path
from PIL import Image

import httpx
from sqlalchemy import delete, select

from app.core.config import async_session
from app.core.security import SecurityService
from app.models import EmailRegistrationCode, Post, PostReport, User
from app.services.email_codes import digest


async def main():
    base = os.environ.get('VERIFY_BASE', 'http://fishlog-review-api:8000')
    suffix = uuid4().hex[:12]
    emails = [f'review-{role}-{suffix}@example.invalid' for role in ('author', 'reporter', 'admin')]
    author_email, reporter_email, admin_email = emails
    password = "Aa9" + uuid4().hex
    code = f"{uuid4().int % 1000000:06d}"
    post_id = None
    image_file = None
    now = datetime.utcnow()
    try:
        async with async_session() as db:
            author = User(nickname='验收作者', email=author_email, password_hash=SecurityService.get_password_hash(password))
            admin = User(nickname='验收管理员', email=admin_email, password_hash=SecurityService.get_password_hash(password), is_admin=True)
            db.add_all([author, admin, EmailRegistrationCode(email=reporter_email, digest=digest(reporter_email, code),
                       sent_at=now, expires_at=now + timedelta(minutes=10), attempts=0)])
            await db.flush()
            image_file = Path('app/static/uploads/forum') / f'{author.id}_{uuid4().hex}.png'
            Image.new('RGB', (4, 4), '#0b5674').save(image_file)
            image_url = '/static/uploads/forum/' + image_file.name
            post = Post(user_id=author.id, title='验收临时帖子 ' + suffix, content='仅用于验证举报闭环。', tag='钓友交流', image_urls=[image_url])
            db.add(post)
            await db.flush()
            post_id = post.id
            await db.commit()
        async with httpx.AsyncClient(base_url=base, timeout=20) as client:
            payload = dict(nickname='验收举报者', email=reporter_email, password=password, verification_code=code)
            for agreement in ({}, {'agreement_accepted': False}):
                assert (await client.post('/api/auth/register', json={**payload, **agreement})).status_code == 422
            result = await client.post('/api/auth/register', json={**payload, 'agreement_accepted': True})
            assert result.status_code == 200, result.text
            assert result.json()['email'] == reporter_email
            async with async_session() as db:
                reporter = await db.scalar(select(User).where(User.email == reporter_email))
                assert reporter.agreement_accepted_at is not None
                assert await db.get(EmailRegistrationCode, reporter_email) is None
            async def token(email):
                response = await client.post('/api/auth/login', json={'email': email, 'password': password})
                assert response.status_code == 200, response.text
                return {'Authorization': 'Bearer ' + response.json()['access_token']}
            reporter_auth, admin_auth = await token(reporter_email), await token(admin_email)
            path = f'/api/forum/posts/{post_id}/reports'
            assert (await client.get(image_url)).status_code == 200
            assert (await client.get('/api/forum/thumbnails/' + image_file.name)).status_code == 200
            author_auth = await token(author_email)
            assert (await client.post(path, json={'reason':'spam'}, headers=author_auth)).status_code == 400
            assert (await client.post(path, json={'reason': 'spam'})).status_code == 401
            report = await client.post(path, json={'reason': 'spam', 'detail': '验收临时举报'}, headers=reporter_auth)
            assert report.status_code == 201, report.text
            assert (await client.post(path, json={'reason': 'spam'}, headers=reporter_auth)).status_code == 409
            assert (await client.get('/api/admin/post-reports', headers=reporter_auth)).status_code == 403
            queue = await client.get('/api/admin/post-reports', headers=admin_auth)
            assert queue.status_code == 200, queue.text
            report_id = report.json()['id']
            assert any(item['id'] == report_id for item in queue.json()['items'])
            review = await client.patch(f'/api/admin/post-reports/{report_id}', headers=admin_auth,
                                        json={'action': 'hide', 'resolution': '验收：测试下架'})
            assert review.status_code == 200, review.text
            assert (await client.get(f'/api/forum/posts/{post_id}')).status_code == 404
            assert (await client.get(f'/api/forum/posts/{post_id}/reading')).status_code == 404
            assert (await client.get(image_url)).status_code == 404
            assert (await client.get('/api/forum/thumbnails/' + image_file.name)).status_code == 404
            search = await client.get('/api/forum/posts/search', params={'keyword': suffix})
            assert search.status_code == 200 and not search.json(), search.text
            print('PASS registration consent, persisted consent, code consumption, login, auth/duplicate report, admin queue, hide and public exclusion')
    finally:
        async with async_session() as db:
            if post_id is not None:
                await db.execute(delete(PostReport).where(PostReport.post_id == post_id))
                await db.execute(delete(Post).where(Post.id == post_id))
            await db.execute(delete(EmailRegistrationCode).where(EmailRegistrationCode.email.in_(emails)))
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        if image_file is not None:
            image_file.unlink(missing_ok=True)


if __name__ == '__main__':
    asyncio.run(main())
