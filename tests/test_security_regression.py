import asyncio
import io
import logging
import unittest
import os
import secrets
from pydantic import ValidationError
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from PIL import Image
from app.api.auth import OAuthAccessLogFilter
from app.core.request_limits import RequestLimitsMiddleware, WindowLimiter, valid_host
from app.schemas import UserRegister
from app.services.spot_media import process_image, render
from app.services import post_images


class ConfigurationTests(unittest.TestCase):
    def test_required_settings_and_private_docs(self):
        from app.core.config import Settings
        url = 'postgresql+asyncpg://localhost/fixture'
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None, DATABASE_URL=url)
            with self.assertRaises(ValidationError):
                Settings(_env_file=None, JWT_SECRET_KEY=secrets.token_hex(32))
            for value in ('', ' ' * 40, secrets.token_hex(8)):
                with self.assertRaises(ValidationError):
                    Settings(_env_file=None, DATABASE_URL=url, JWT_SECRET_KEY=value)
            config = Settings(_env_file=None, DATABASE_URL=url, JWT_SECRET_KEY=secrets.token_hex(32))
            self.assertFalse(config.ENABLE_API_DOCS)

    def test_api_documentation_routes(self):
        from app.main import app
        from app.core.config import settings
        routes = {route.path for route in app.routes}
        for path in ('/docs', '/redoc', '/openapi.json', '/docs/oauth2-redirect'):
            self.assertEqual(path in routes, settings.ENABLE_API_DOCS)

    def test_reserved_names_from_configuration(self):
        from app.core.config import settings
        from app.core.nickname_validator import is_reserved_nickname
        with patch.object(settings, 'RESERVED_NICKNAMES', ['ExampleStaff']):
            self.assertTrue(is_reserved_nickname(' examplestaff '))
            self.assertFalse(is_reserved_nickname('other'))


class LimiterTests(unittest.TestCase):
    def test_host_authority_syntax(self):
        for host in (b'example.test', b'example.test:18121', b'[::1]:8000', b'127.0.0.1'):
            self.assertTrue(valid_host(host))
        for host in (b'example.test/path', b'example.test@other.test', b'example.test#fragment', b'example.test?query', b'example.test:bad', b'example.test\\path', b'example.test\r\n'):
            self.assertFalse(valid_host(host))
    def test_atomic_limit_and_expiry(self):
        window = WindowLimiter(capacity=10)
        with patch('app.core.request_limits.monotonic', return_value=10):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: window.consume([('one', 3, 60)]), range(12)))
            self.assertEqual(results.count(0), 3)
            self.assertEqual(sum(value > 0 for value in results), 9)
        with patch('app.core.request_limits.monotonic', return_value=71):
            self.assertEqual(window.consume([('one', 3, 60)]), 0)

    def test_rejected_group_does_not_charge_other_rules(self):
        window = WindowLimiter(capacity=3)
        self.assertEqual(window.consume([('first', 1, 60)]), 0)
        self.assertGreater(window.consume([('second', 1, 60), ('first', 1, 60)]), 0)
        self.assertEqual(window.consume([('second', 1, 60)]), 0)


class PasswordTests(unittest.TestCase):
    def test_bcrypt_byte_boundary(self):
        allowed = 'A9' + '钓' * 23 + 'q'
        self.assertEqual(len(allowed.encode()), 72)
        self.assertEqual(UserRegister.validate_password_complexity(allowed), allowed)
        with self.assertRaises(ValueError):
            UserRegister.validate_password_complexity(allowed + 'x')

    def test_oauth_access_log_removes_query_only(self):
        record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '', (), None)
        for path in ('/api/auth/wechat/callback', '/api/auth/wechat/callback/'):
            record.args = ('client', 'GET', path+'?code=test&state=test', '1.1', 302)
            self.assertTrue(OAuthAccessLogFilter().filter(record))
            self.assertEqual(record.args[2], path)


class OAuthCookieTests(unittest.IsolatedAsyncioTestCase):
    async def test_static_multiple_ranges_fall_back_to_full_response(self):
        downstream = AsyncMock()
        middleware = RequestLimitsMiddleware(downstream)
        for ranges in ([b'bytes=0-2,5-7'], [b'bytes=0-2', b'bytes=5-7'], [b'bytes=0-2']):
            headers = [(b'host', b'example.test'), (b'if-range', b'"synthetic"')]
            headers += [(b'range', value) for value in ranges]
            scope = {'type': 'http', 'path': '/static/example.png', 'headers': headers}
            await middleware(scope, AsyncMock(), AsyncMock())
            forwarded = downstream.await_args.args[0]['headers']
            if ranges == [b'bytes=0-2']:
                self.assertEqual(forwarded, headers)
            else:
                self.assertEqual(forwarded, [(b'host', b'example.test')])
            self.assertEqual(scope['headers'], headers)

    async def test_malformed_host_and_path_rejected_before_routing(self):
        downstream = AsyncMock()
        middleware = RequestLimitsMiddleware(downstream)
        for path, hosts in [('/api/auth/me', [b'example.test/path']), ('@other.test', [b'example.test']), ('/api/auth/me', [b'example.test', b'other.test'])]:
            send = AsyncMock()
            await middleware({'type':'http','path':path,'headers':[(b'host',host) for host in hosts]}, AsyncMock(), send)
            self.assertEqual(send.await_args_list[0].args[0]['status'], 400)
        downstream.assert_not_awaited()

    async def test_urlencoded_media_type_whitespace_rejected(self):
        import httpx
        from app.main import app
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://example.test') as client:
            for content_type in ('application/x-www-form-urlencoded', 'APPLICATION/X-WWW-FORM-URLENCODED ; charset=UTF-8'):
                response = await client.post('/api/auth/login', content=b'email=synthetic', headers={'Content-Type': content_type})
                self.assertEqual(response.status_code, 415)

    async def test_oauth_state_cookie_secure_over_https(self):
        import httpx
        from app.main import app
        from app.core.config import settings
        with patch.object(settings, 'WECHAT_APP_ID', 'synthetic'), patch.object(settings, 'WECHAT_APP_SECRET', 'synthetic'), patch.object(settings, 'WECHAT_REDIRECT_URI', 'https://example.test/callback'):
            for scheme, secure in [('https', True), ('http', False)]:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=scheme+'://example.test',follow_redirects=False) as client:
                    result = await client.get('/api/auth/wechat/login')
                    self.assertEqual(result.status_code, 307)
                    cookie = result.headers['set-cookie'].lower()
                    self.assertEqual('; secure' in cookie, secure)
                    self.assertIn('httponly', cookie)
                    self.assertIn('samesite=lax', cookie)


class ImageTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def image(fmt, exif=False):
        stream = io.BytesIO()
        img = Image.new('RGB', (20, 30), 'blue')
        kwargs = {}
        if exif:
            tags = Image.Exif()
            tags[0x010E] = 'synthetic metadata'
            kwargs['exif'] = tags
        img.save(stream, format=fmt, **kwargs)
        return stream.getvalue()

    async def test_normal_formats_and_metadata(self):
        for fmt, mime in [('JPEG', 'image/jpeg'), ('PNG', 'image/png'), ('WEBP', 'image/webp')]:
            with self.subTest(format=fmt):
                cleaned = await process_image(self.image(fmt, exif=fmt == 'JPEG'), mime)
                with Image.open(io.BytesIO(cleaned)) as img:
                    self.assertEqual(img.format, fmt)
                    self.assertEqual(img.size, (20, 30))
                    self.assertFalse(img.getexif())

    async def test_invalid_type_oversize_and_mismatched_content(self):
        for raw, mime, max_bytes in [(b'not an image', 'image/jpeg', 1024),
                                     (self.image('PNG'), 'image/jpeg', 1024),
                                     (b'x' * 1025, 'image/png', 1024),
                                     (b'<svg/>', 'image/svg+xml', 1024)]:
            with self.subTest(mime=mime):
                with self.assertRaises(HTTPException):
                    await process_image(raw, mime, max_bytes)

    def test_animated_png_rejected(self):
        stream = io.BytesIO()
        Image.new('RGB', (10, 10), 'blue').save(stream, format='PNG', save_all=True,
                                               append_images=[Image.new('RGB', (10, 10), 'red')])
        with self.assertRaises(HTTPException):
            render(stream.getvalue(), 'PNG', 'PNG')

    async def test_hidden_or_unassociated_image_is_blocked(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace
        url = '/static/uploads/forum/1_' + 'a' * 32 + '.png'
        session = SimpleNamespace(execute=AsyncMock(return_value=MagicMock()))
        with TemporaryDirectory() as folder, patch.object(post_images, 'UPLOAD_DIR', Path(folder)):
            session.execute.return_value.all.return_value = []
            self.assertTrue(await post_images.hidden_post_image(session, url))
            marker = Path(folder) / '.pending' / (Path(url).name + '.json')
            marker.parent.mkdir(); marker.touch()
            self.assertFalse(await post_images.hidden_post_image(session, url))
            session.execute.return_value.all.return_value = [(True, [url])]
            self.assertTrue(await post_images.hidden_post_image(session, url))
            session.execute.return_value.all.return_value = [(False, [url])]
            self.assertFalse(await post_images.hidden_post_image(session, url))
