"""Bound request and sensitive business flows in the single API worker."""
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse


class WindowLimiter:
    def __init__(self, capacity=20000):
        self.capacity = capacity
        self.windows = OrderedDict()
        self.lock = Lock()
        self.next_cleanup = 0.0

    def consume(self, rules):
        now = monotonic()
        with self.lock:
            if now >= self.next_cleanup:
                self.windows = OrderedDict((key, value) for key, value in self.windows.items() if value[1] > now)
                self.next_cleanup = now + 60
            pending = []
            for key, maximum, seconds in rules:
                count, expires = self.windows.get(key, (0, now + seconds))
                if expires <= now:
                    count, expires = 0, now + seconds
                if count >= maximum:
                    return max(1, int(expires - now) + 1)
                pending.append((key, (count + 1, expires)))
            new_keys = sum(key not in self.windows for key, _ in pending)
            if len(self.windows) + new_keys > self.capacity:
                return 60
            for key, value in pending:
                self.windows[key] = value
            return 0


limiter = WindowLimiter()


def enforce(rules):
    retry = limiter.consume(rules)
    if retry:
        raise HTTPException(429, "请求过于频繁，请稍后重试", headers={"Retry-After": str(retry)})


def client_key(request):
    # Uvicorn supplies the client address; do not consume arbitrary XFF directly.
    return request.client.host if request and request.client else "unknown"


def identity_key(value):
    return sha256(value.encode()).hexdigest()


def valid_host(value):
    """Reject invalid URI authority syntax before Starlette reconstructs request.url."""
    try:
        host = value.decode('ascii')
        if not host or any(ord(char) <= 32 or ord(char) == 127 or char in '/\\@?#%' for char in host):
            return False
        parsed = urlsplit('http://' + host)
        _ = parsed.port
        return bool(parsed.hostname and parsed.netloc == host and not parsed.path and not parsed.query and not parsed.fragment)
    except (UnicodeError, ValueError):
        return False


def login_limit(request, identifier):
    key = identity_key(identifier)
    enforce([
        (("login-pair", client_key(request), key), 10, 300),
        (("login-identity", key), 60, 600),
    ])


def mail_limit(email):
    key = identity_key(email)
    enforce([
        (("mail-minute",), 10, 60),
        (("mail-day",), 1000, 86400),
        (("mail-address", key), 10, 86400),
    ])


def registration_request_limit(email):
    # Apply the same cooldown to registered and unregistered addresses.
    key = identity_key(email)
    enforce([(("registration-address", key), 1, 60), (("registration-address-day", key), 10, 86400)])


def policy(path, method):
    if path == "/api/auth/login":
        return "login", 30, 60
    if path == "/api/auth/register/code":
        return "email", 10, 60
    if path in {"/api/auth/register", "/api/auth/password"}:
        return "credential", 15, 60
    if path in {"/api/auth/wechat/login", "/api/auth/wechat/callback"}:
        return "oauth", 20, 60
    if path in {"/api/spots/image", "/api/logs/images", "/api/forum/images", "/api/users/me/avatar", "/api/admin/sea/fleet/photo"}:
        return "upload", 30, 60
    if method == "POST" and path in {"/api/spots", "/api/forum/posts", "/api/sea/operator-candidates", "/api/classifications/suggestions"}:
        return "publish", 15, 60
    if method == "POST" and path.startswith("/api/forum/posts/") and path.endswith("/comments"):
        return "comment", 30, 60
    if path.startswith("/api/weather/geocode") or path == "/api/spots/resolve-location":
        return "geocode", 30, 60
    if path.startswith("/api/weather/") and path not in {"/api/weather/map-config", "/api/weather/marine/regions", "/api/weather/marine/spots"}:
        return "weather", 90, 60
    if path in {"/api/sea/map", "/api/forum/posts/search", "/sea/map", "/sea/spots"}:
        return "search", 90, 60
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write", 90, 60
    return "read", 300, 60


def user_limit(request: Request | None, user_id):
    if request is None:
        return
    group, maximum, seconds = policy(request.scope["path"], request.method)
    if group != "read":
        rules = [(("user", user_id, group), maximum, seconds)]
        daily = {"publish": 100, "upload": 120, "comment": 300, "geocode": 300}.get(group)
        if daily:
            rules.append((("user-day", user_id, group), daily, 86400))
        enforce(rules)


class RequestLimitsMiddleware:
    MAX_BODY = 6 * 1024 * 1024

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        hosts = [value for name, value in scope.get('headers', []) if name.lower() == b'host']
        if not scope['path'].startswith('/') or len(hosts) > 1 or (hosts and not valid_host(hosts[0])):
            response = JSONResponse({'detail': '请求地址格式无效'}, status_code=400)
            await response(scope, receive, send)
            return
        if scope['path'].startswith(('/static/', '/media/')):
            headers = scope.get('headers', [])
            ranges = [value for name, value in headers if name.lower() == b'range']
            # Avoid multipart range amplification and malformed multipart responses.
            # Serving the complete representation is permitted by HTTP Range semantics.
            if len(ranges) > 1 or any(b',' in value for value in ranges):
                scope = dict(scope, headers=[(name, value) for name, value in headers
                                             if name.lower() not in {b'range', b'if-range'}])
        if not scope["path"].startswith(("/api/", "/media/", "/sea")):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        group, maximum, seconds = policy(scope["path"], request.method)
        ip = client_key(request)
        rules = [
            (("ip-global", ip), 500, 60),
            (("ip", ip, group), maximum, seconds),
        ]
        if group == "geocode":
            rules += [(("geocode-ip-day", ip), 300, 86400), (("geocode-day",), 5000, 86400)]
        retry = limiter.consume(rules)
        if retry:
            response = JSONResponse({"detail": "请求过于频繁，请稍后重试"}, status_code=429,
                                    headers={"Retry-After": str(retry), "Cache-Control": "no-store"})
            await response(scope, receive, send)
            return
        length = request.headers.get("content-length")
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() == "application/x-www-form-urlencoded":
            # The application uses JSON for structured inputs and multipart for file forms.
            response = JSONResponse({"detail": "请使用 JSON 或 multipart/form-data"}, status_code=415)
            await response(scope, receive, send)
            return
        if length is not None:
            try:
                size = int(length)
            except ValueError:
                size = -1
            if size < 0 or size > self.MAX_BODY:
                response = JSONResponse({"detail": "请求体大小无效或超过上限"}, status_code=413 if size > self.MAX_BODY else 400)
                await response(scope, receive, send)
                return
        total = 0

        async def bounded_receive():
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > self.MAX_BODY:
                    raise HTTPException(413, "请求体超过上限")
            return message

        await self.app(scope, bounded_receive, send)
